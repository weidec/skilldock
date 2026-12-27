"""HTTP server: JSON API, MCP endpoint and the static web console."""

from __future__ import annotations

import json
import mimetypes
import os
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from . import __version__
from .catalog import Catalog, SkillError
from .mcp import McpHandler, error_response

WEB_DIR = Path(__file__).resolve().parent / "web"
MAX_BODY_BYTES = 2 * 1024 * 1024

STATIC: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/assets/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/assets/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/assets/logo.svg": ("logo.svg", "image/svg+xml"),
    "/favicon.svg": ("logo.svg", "image/svg+xml"),
}

CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
    "script-src 'self'; connect-src 'self'; font-src 'self'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class SkillDockHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class SkillDockHandler(BaseHTTPRequestHandler):
    server_version = "SkillDock/" + __version__
    sys_version = ""
    protocol_version = "HTTP/1.1"
    catalog: Catalog
    mcp: McpHandler
    verbose: bool = False
    started_at: float = 0.0

    # ----- plumbing ------------------------------------------------------
    def handle_one_request(self) -> None:
        # Browsers and HTTP clients routinely drop idle keep-alive sockets.
        # http.server lets that ConnectionError bubble up and print a noisy
        # traceback; a dropped client connection is normal, so just close.
        try:
            super().handle_one_request()
        except ConnectionError:
            self.close_connection = True

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        if self.verbose:
            super().log_message(fmt, *args)

    def _headers(self, status: int, content_type: str, length: int, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        if content_type:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        if extra:
            for key, value in extra.items():
                self.send_header(key, value)
        self.end_headers()

    def _send(
        self,
        status: int,
        body: bytes = b"",
        content_type: str = "",
        extra: dict[str, str] | None = None,
        head_only: bool = False,
    ) -> None:
        self._headers(status, content_type, len(body), extra)
        if not head_only and body:
            try:
                self.wfile.write(body)
            except ConnectionError:
                pass

    def _json(self, payload: Any, status: int = 200, extra: dict[str, str] | None = None) -> None:
        headers = {"Cache-Control": "no-store"}
        if extra:
            headers.update(extra)
        self._send(
            status,
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            "application/json; charset=utf-8",
            headers,
        )

    def _error(self, status: int, code: str, message: str) -> None:
        self._json({"error": code, "message": message}, status=status)

    # ----- HTTP methods --------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        self._safe_dispatch(head_only=False)

    def do_HEAD(self) -> None:  # noqa: N802
        self._safe_dispatch(head_only=True)

    def do_POST(self) -> None:  # noqa: N802
        self._safe_dispatch(head_only=False)

    def do_DELETE(self) -> None:  # noqa: N802
        self._safe_dispatch(head_only=False)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send(
            204,
            b"",
            "",
            {
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "GET, HEAD, POST, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type, Accept, Authorization, MCP-Protocol-Version, Mcp-Session-Id",
                "Access-Control-Max-Age": "86400",
            },
        )

    def _safe_dispatch(self, head_only: bool) -> None:
        try:
            parsed = urlsplit(self.path)
            path = parsed.path or "/"
            query = parse_qs(parsed.query, keep_blank_values=True)
            if self.command in ("GET", "HEAD"):
                self._route_get(path, query, head_only)
            elif self.command == "POST":
                self._route_post(path)
            elif self.command == "DELETE":
                if path.rstrip("/") == "/mcp":
                    self._send(
                        405,
                        json.dumps({"error": "method_not_allowed", "message": "SkillDock is stateless; DELETE /mcp is not supported."}).encode(),
                        "application/json; charset=utf-8",
                        {"Allow": "POST"},
                    )
                else:
                    self._error(405, "method_not_allowed", "Only GET, HEAD and POST are supported.")
            else:
                self._error(405, "method_not_allowed", "Method not allowed.")
        except ApiError as exc:
            try:
                self._error(exc.status, exc.code, exc.message)
            except ConnectionError:
                pass
        except ConnectionError:
            # The client went away (timeout, closed tab). Nothing to report.
            pass
        except Exception:  # pragma: no cover - last-resort guard
            traceback.print_exc()
            try:
                self._error(500, "internal_error", "Unexpected server error.")
            except ConnectionError:
                pass

    # ----- GET routes ----------------------------------------------------
    def _route_get(self, path: str, query: dict[str, list[str]], head_only: bool) -> None:
        if path in STATIC:
            filename, content_type = STATIC[path]
            file_path = WEB_DIR / filename
            if not file_path.is_file():
                raise ApiError(404, "asset_not_found", f"Missing web asset: {filename}")
            body = file_path.read_bytes()
            headers = {"Cache-Control": "no-cache"}
            if content_type.startswith("text/html"):
                headers["Content-Security-Policy"] = CSP
                headers["Cache-Control"] = "no-store"
            self._send(200, body, content_type, headers, head_only=head_only)
            return

        if path == "/api/health":
            self._json(
                {
                    "status": "ok",
                    "service": "skilldock",
                    "version": __version__,
                    "skills": len(self.catalog),
                    "warnings": len(self.catalog.warnings),
                    "uptime_seconds": round(max(0.0, time.time() - self.started_at), 1),
                }
            )
            return

        if path == "/api/meta":
            self._json(
                {
                    "name": "skilldock",
                    "version": __version__,
                    "skill_count": len(self.catalog),
                    "categories": self.catalog.categories(),
                    "mcp_path": "/mcp",
                    "license": "MIT",
                }
            )
            return

        if path in ("/api/skills", "/api/skills/"):
            q = (query.get("q") or [""])[0]
            category = (query.get("category") or [""])[0]
            tag = (query.get("tag") or [""])[0]
            skills = self.catalog.search(q, category, tag)
            self._json(
                {
                    "query": q,
                    "category": category,
                    "tag": tag,
                    "total": len(skills),
                    "skill_count": len(self.catalog),
                    "categories": self.catalog.categories(),
                    "skills": [skill.summary() for skill in skills],
                    "version": __version__,
                }
            )
            return

        if path in ("/api/export", "/api/export.zip"):
            data = self.catalog.zip_all(
                {"generator": f"SkillDock {__version__}", "license": "MIT"}
            )
            self._send(
                200,
                data,
                "application/zip",
                {
                    "Content-Disposition": f'attachment; filename="skilldock-bundle-v{__version__}.zip"',
                    "Cache-Control": "no-store",
                },
                head_only=head_only,
            )
            return

        if path.startswith("/api/skills/"):
            segments = [unquote(part) for part in path[len("/api/skills/") :].split("/") if part != ""]
            if not segments:
                raise ApiError(404, "not_found", "Skill name is missing.")
            name = segments[0]
            skill = self.catalog.get(name)
            if skill is None:
                raise ApiError(404, "skill_not_found", f"No skill named '{name}'.")
            if len(segments) == 1:
                self._json(skill.detail())
                return
            if segments[1:] == ["download"]:
                data = self.catalog.zip_skill(name)
                self._send(
                    200,
                    data,
                    "application/zip",
                    {
                        "Content-Disposition": f'attachment; filename="{name}.zip"',
                        "Cache-Control": "no-store",
                    },
                    head_only=head_only,
                )
                return
            if len(segments) >= 3 and segments[1] == "files":
                rel = "/".join(segments[2:])
                try:
                    file_path = self.catalog.file_path(name, rel)
                except SkillError as exc:
                    raise ApiError(404, "file_not_found", str(exc)) from exc
                data = file_path.read_bytes()
                mime = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
                if mime.startswith("text/") or mime in ("application/json", "application/xml", "image/svg+xml"):
                    mime += "; charset=utf-8"
                self._send(200, data, mime, {"Cache-Control": "no-store"}, head_only=head_only)
                return
            raise ApiError(404, "not_found", "Unknown skill endpoint.")

        if path == "/mcp":
            self._send(
                405,
                json.dumps(
                    {
                        "error": "method_not_allowed",
                        "message": "Use POST /mcp with a JSON-RPC message (Streamable HTTP). SSE streams are not offered.",
                    }
                ).encode("utf-8"),
                "application/json; charset=utf-8",
                {"Allow": "POST"},
                head_only=head_only,
            )
            return

        raise ApiError(404, "not_found", f"Nothing lives at {path}.")

    # ----- POST routes ---------------------------------------------------
    def _route_post(self, path: str) -> None:
        if path.rstrip("/") != "/mcp":
            if path.startswith("/api/"):
                self._error(405, "method_not_allowed", "SkillDock's API is read-only. Add your own skills by mounting a folder.")
            else:
                self._error(404, "not_found", f"Nothing lives at {path}.")
            return
        self._handle_mcp()

    def _handle_mcp(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if length < 0:
            self._json(error_response("Invalid Content-Length", -32600), status=400)
            return
        if length > MAX_BODY_BYTES:
            self._json(error_response("Request body is too large", -32600), status=413)
            return
        raw = self.rfile.read(length) if length else b""
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._json(error_response("Parse error: body must be UTF-8 JSON"), status=400)
            return
        try:
            response = self.mcp.handle(payload)
        except Exception:  # pragma: no cover - defensive
            traceback.print_exc()
            self._json(error_response("Internal error", -32603), status=500)
            return
        if response is None:
            self._send(202, b"", "", {"Cache-Control": "no-store"})
            return
        self._json(response, status=200, extra={"MCP-Protocol-Version": "2025-06-18"})


def create_server(
    catalog: Catalog | None = None,
    host: str = "127.0.0.1",
    port: int = 8787,
    verbose: bool = False,
) -> SkillDockHTTPServer:
    catalog = catalog or Catalog()
    handler = type(
        "BoundSkillDockHandler",
        (SkillDockHandler,),
        {
            "catalog": catalog,
            "mcp": McpHandler(catalog),
            "verbose": verbose,
            "started_at": time.time(),
        },
    )
    server = SkillDockHTTPServer((host, port), handler)  # type: ignore[arg-type]
    server.catalog = catalog  # type: ignore[attr-defined]
    return server
