"""Command line interface for SkillDock.

Subcommands:
  serve        run the HTTP + MCP server (used by the container)
  list/search/show   browse a running server
  install      copy skills from a running server into an agent's skills folder
  export       download the whole bundle as a zip
  validate     check bundled/extra skills before sharing them
  healthcheck  probe /api/health (used by Docker HEALTHCHECK)
  mcp-stdio    bridge an HTTP server to stdio-only MCP clients
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import signal
import stat
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

from . import __version__
from .app import create_server
from .catalog import NAME_RE, Catalog, default_skill_dirs

DEFAULT_URL = os.environ.get("SKILLDOCK_URL", "http://127.0.0.1:8787")

AGENT_DIRS: dict[str, tuple[str, str]] = {
    "universal": (".agents", "skills"),
    "claude": (".claude", "skills"),
    "codex": (".codex", "skills"),
    "cursor": (".cursor", "skills"),
    "gemini": (".gemini", "skills"),
}

AGENT_NOTES = {
    "universal": "Shared convention read by several agents (Codex repos, Gemini CLI, Copilot, ...).",
    "claude": "Claude Code personal skills folder.",
    "codex": "OpenAI Codex personal skills folder.",
    "cursor": "Cursor personal skills folder.",
    "gemini": "Gemini CLI personal skills folder.",
}


class CliError(Exception):
    pass


# ---------------------------------------------------------------------------
# HTTP client helpers
# ---------------------------------------------------------------------------
class Client:
    def __init__(self, url: str, timeout: float = 15.0):
        self.base = url.rstrip("/")
        self.timeout = timeout

    def request_bytes(self, path: str) -> tuple[bytes, str]:
        url = self.base + path
        req = urllib.request.Request(
            url,
            headers={"Accept": "*/*", "User-Agent": f"skilldock-cli/{__version__}"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.read(), resp.headers.get("Content-Type", "")
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                payload = json.loads(exc.read().decode("utf-8"))
                detail = payload.get("message") or payload.get("error") or ""
            except Exception:
                pass
            raise CliError(f"HTTP {exc.code} from {url}" + (f": {detail}" if detail else "")) from exc
        except urllib.error.URLError as exc:
            raise CliError(
                f"Cannot reach SkillDock at {self.base} ({exc.reason}). "
                "Is the container running? Try: docker compose up -d"
            ) from exc

    def get_json(self, path: str):
        data, _ = self.request_bytes(path)
        try:
            return json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CliError(f"Server returned invalid JSON for {path}") from exc

    def get_bytes(self, path: str) -> bytes:
        data, _ = self.request_bytes(path)
        return data


def _clip(text: str, width: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= width else text[: width - 1] + "…"


def _print_skill_table(skills: list[dict]) -> None:
    if not skills:
        print("No skills matched.")
        return
    name_w = max(len("NAME"), *(len(item["name"]) for item in skills))
    cat_w = max(len("CATEGORY"), *(len(item["category"]) for item in skills))
    print(f"{'NAME':<{name_w}}  {'CATEGORY':<{cat_w}}  TITLE — DESCRIPTION")
    for item in skills:
        print(
            f"{item['name']:<{name_w}}  {item['category']:<{cat_w}}  "
            f"{item['title']} — {_clip(item['description'], 64)}"
        )


# ---------------------------------------------------------------------------
# serve / validate / healthcheck
# ---------------------------------------------------------------------------
def _catalog_from_args(args: argparse.Namespace) -> Catalog:
    if getattr(args, "skills_dir", None):
        dirs = [Path(p).expanduser() for p in args.skills_dir]
    else:
        dirs = default_skill_dirs()
    for extra in getattr(args, "extra_skills_dir", None) or []:
        dirs.append(Path(extra).expanduser())
    return Catalog(dirs)


def cmd_serve(args: argparse.Namespace) -> int:
    catalog = _catalog_from_args(args)
    for warning in catalog.warnings:
        print(f"skilldock: warning: {warning}", file=sys.stderr)
    if len(catalog.skills) == 0:
        print("skilldock: warning: no skills loaded — the catalog will be empty", file=sys.stderr)
    try:
        server = create_server(catalog, host=args.host, port=args.port, verbose=args.verbose)
    except OSError as exc:
        print(f"skilldock: cannot listen on {args.host}:{args.port}: {exc}", file=sys.stderr)
        return 1
    shown_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    print(f"SkillDock {__version__} — {len(catalog)} skills loaded", flush=True)
    print(f"  Web console : http://{shown_host}:{args.port}/", flush=True)
    print(f"  MCP endpoint: http://{shown_host}:{args.port}/mcp", flush=True)
    print("  Press Ctrl+C to stop.", flush=True)

    stopping = threading.Event()

    def stop(_signum=None, _frame=None):
        if stopping.is_set():
            return
        stopping.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, stop)
            except (ValueError, OSError):
                pass
    try:
        server.serve_forever(poll_interval=0.25)
    finally:
        server.server_close()
    print("SkillDock stopped.", flush=True)
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    catalog = _catalog_from_args(args)
    for skill in catalog.all():
        print(f"ok  {skill.name:<22} {skill.category:<10} {len(skill.body):>6} chars  {len(skill.files)} file(s)")
    if catalog.warnings:
        print(f"\n{len(catalog.warnings)} warning(s):", file=sys.stderr)
        for warning in catalog.warnings:
            print(f"  - {warning}", file=sys.stderr)
        return 1
    print(f"\nPASS — {len(catalog)} skills validated, 0 warnings.")
    return 0


def cmd_healthcheck(args: argparse.Namespace) -> int:
    url = (args.url or f"http://127.0.0.1:{os.environ.get('SKILLDOCK_PORT', '8787')}").rstrip("/")
    try:
        payload = Client(url, timeout=3.0).get_json("/api/health")
    except CliError as exc:
        print(f"unhealthy: {exc}", file=sys.stderr)
        return 1
    if payload.get("status") != "ok":
        print(f"unhealthy: {payload}", file=sys.stderr)
        return 1
    print(f"ok — SkillDock {payload.get('version')} serving {payload.get('skills')} skills")
    return 0


# ---------------------------------------------------------------------------
# browse
# ---------------------------------------------------------------------------
def cmd_list(args: argparse.Namespace) -> int:
    payload = Client(args.url).get_json("/api/skills")
    skills = payload.get("skills") or []
    if args.json:
        print(json.dumps(skills, ensure_ascii=False, indent=2))
    else:
        _print_skill_table(skills)
        print(f"\n{len(skills)} skill(s) · {args.url}")
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    query = urllib.parse.urlencode({"q": " ".join(args.query)})
    payload = Client(args.url).get_json(f"/api/skills?{query}")
    skills = payload.get("skills") or []
    if args.json:
        print(json.dumps(skills, ensure_ascii=False, indent=2))
    else:
        _print_skill_table(skills)
    return 0 if skills else 1


def cmd_show(args: argparse.Namespace) -> int:
    payload = Client(args.url).get_json(f"/api/skills/{urllib.parse.quote(args.name)}")
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(payload["raw"], end="" if payload["raw"].endswith("\n") else "\n")
        files = payload.get("files") or []
        if files:
            print("\n--- supporting files ---")
            for item in files:
                print(f"  {item['path']} ({item['size']} bytes)")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    data = Client(args.url).get_bytes("/api/export")
    out = Path(args.output or f"skilldock-bundle-v{__version__}.zip").expanduser()
    if out.exists() and not args.force:
        raise CliError(f"{out} already exists (use --force to overwrite)")
    out.write_bytes(data)
    print(f"Saved {len(data)} bytes → {out}")
    return 0


# ---------------------------------------------------------------------------
# install
# ---------------------------------------------------------------------------
def resolve_install_dir(agent: str, explicit_dir: str | None, project: bool) -> Path:
    if explicit_dir:
        return Path(explicit_dir).expanduser().resolve()
    base = Path.cwd() if project else Path.home()
    folder, sub = AGENT_DIRS[agent]
    return (base / folder / sub).resolve()


def _safe_extract(data: bytes, name: str, dest_root: Path) -> Path:
    """Extract a downloaded skill zip into a temp dir inside dest_root."""
    dest_root.mkdir(parents=True, exist_ok=True)
    tempdir = Path(tempfile.mkdtemp(prefix=".skilldock-", dir=str(dest_root)))
    try:
        total = 0
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            if len(infos) > 500:
                raise CliError("Refusing a skill archive with more than 500 entries")
            for info in infos:
                pure = PurePosixPath(info.filename)
                if (
                    pure.is_absolute()
                    or ".." in pure.parts
                    or "\\" in info.filename
                    or ":" in info.filename
                    or pure.parts[0] != name
                ):
                    raise CliError(f"Unsafe archive entry: {info.filename!r}")
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise CliError(f"Refusing symlink in archive: {info.filename!r}")
                total += info.file_size
                if total > 20 * 1024 * 1024:
                    raise CliError("Refusing a skill archive larger than 20 MB uncompressed")
                target = tempdir.joinpath(*pure.parts)
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src:
                    target.write_bytes(src.read())
        extracted = tempdir / name
        if not (extracted / "SKILL.md").is_file():
            raise CliError("Downloaded archive does not contain a valid skill folder")
        return tempdir
    except Exception:
        shutil.rmtree(tempdir, ignore_errors=True)
        raise


def install_one(client: Client, name: str, dest_root: Path, force: bool) -> bool:
    if not NAME_RE.match(name):
        raise CliError(f"Invalid skill name: {name!r}")
    target = dest_root / name
    if target.exists() and not force:
        print(f"skip  {name} (already in {dest_root}; use --force to update)")
        return False
    data = client.get_bytes(f"/api/skills/{name}/download")
    tempdir = _safe_extract(data, name, dest_root)
    try:
        extracted = tempdir / name
        if target.exists():
            shutil.rmtree(target)
        os.replace(extracted, target)
    finally:
        shutil.rmtree(tempdir, ignore_errors=True)
    print(f"ok    {name} → {target}")
    return True


def cmd_install(args: argparse.Namespace) -> int:
    client = Client(args.url)
    names = list(args.names or [])
    if args.all:
        if names:
            raise CliError("Use either skill names or --all, not both.")
        payload = client.get_json("/api/skills")
        names = [item["name"] for item in payload.get("skills") or []]
        if not names:
            raise CliError("The server has no skills to install.")
    if not names:
        raise CliError("Specify one or more skill names, or --all.")
    dest_root = resolve_install_dir(args.agent, args.dir, args.project)
    print(f"Installing into {dest_root}  ({AGENT_NOTES[args.agent]})")
    installed = 0
    for name in names:
        if install_one(client, name, dest_root, args.force):
            installed += 1
    print(f"\nDone. {installed} installed, {len(names) - installed} skipped.")
    print("Start a new agent session (or reopen your agent) so it rescans skills.")
    return 0


# ---------------------------------------------------------------------------
# stdio MCP bridge
# ---------------------------------------------------------------------------
def _bridge_endpoint(url: str) -> str:
    url = url.rstrip("/")
    return url if url.endswith("/mcp") else url + "/mcp"


def cmd_mcp_stdio(args: argparse.Namespace) -> int:
    endpoint = _bridge_endpoint(args.url)
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    for raw in stdin:
        line = raw.strip()
        if not line:
            continue
        body = line
        request_id = None
        try:
            parsed = json.loads(line.decode("utf-8"))
            if isinstance(parsed, dict):
                request_id = parsed.get("id")
        except Exception:
            pass
        req = urllib.request.Request(
            endpoint,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
                "User-Agent": f"skilldock-bridge/{__version__}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=args.timeout) as resp:
                payload = resp.read()
                if resp.status == 202 or not payload.strip():
                    continue
                stdout.write(payload.rstrip(b"\r\n") + b"\n")
                stdout.flush()
        except urllib.error.HTTPError as exc:
            payload = b""
            try:
                payload = exc.read().strip()
            except Exception:
                pass
            if payload:
                stdout.write(payload + b"\n")
            else:
                err = {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32000, "message": f"SkillDock returned HTTP {exc.code}"},
                }
                stdout.write(json.dumps(err).encode("utf-8") + b"\n")
            stdout.flush()
        except urllib.error.URLError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32000, "message": f"Cannot reach SkillDock at {endpoint}: {exc.reason}"},
            }
            stdout.write(json.dumps(err).encode("utf-8") + b"\n")
            stdout.flush()
    return 0


# ---------------------------------------------------------------------------
# argument parser
# ---------------------------------------------------------------------------
def _add_catalog_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--skills-dir",
        action="append",
        help="Directory containing skill folders (repeatable; replaces the default built-in skills directory).",
    )
    parser.add_argument(
        "--extra-skills-dir",
        action="append",
        default=[],
        help="Extra directory of skill folders, loaded after the bundled skills (repeatable).",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skilldock",
        description="SkillDock — one Docker container for portable Agent Skills (web + REST + MCP).",
    )
    parser.add_argument("--version", action="version", version=f"SkillDock {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Run the web + API + MCP server.")
    p_serve.add_argument("--host", default=os.environ.get("SKILLDOCK_HOST", "127.0.0.1"))
    p_serve.add_argument("--port", type=int, default=int(os.environ.get("SKILLDOCK_PORT", "8787")))
    p_serve.add_argument("--verbose", action="store_true", help="Log every request.")
    _add_catalog_args(p_serve)
    p_serve.set_defaults(func=cmd_serve)

    p_validate = sub.add_parser("validate", help="Validate bundled and extra skills.")
    _add_catalog_args(p_validate)
    p_validate.set_defaults(func=cmd_validate)

    p_health = sub.add_parser("healthcheck", help="Probe a running server's /api/health.")
    p_health.add_argument("--url", default=None, help="Server base URL (default: http://127.0.0.1:$SKILLDOCK_PORT).")
    p_health.set_defaults(func=cmd_healthcheck)

    p_list = sub.add_parser("list", help="List skills from a running server.")
    p_list.add_argument("--url", default=DEFAULT_URL)
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_search = sub.add_parser("search", help="Search skills on a running server.")
    p_search.add_argument("query", nargs="+")
    p_search.add_argument("--url", default=DEFAULT_URL)
    p_search.add_argument("--json", action="store_true")
    p_search.set_defaults(func=cmd_search)

    p_show = sub.add_parser("show", help="Print a skill's SKILL.md.")
    p_show.add_argument("name")
    p_show.add_argument("--url", default=DEFAULT_URL)
    p_show.add_argument("--json", action="store_true")
    p_show.set_defaults(func=cmd_show)

    p_export = sub.add_parser("export", help="Download the full skill bundle as a zip.")
    p_export.add_argument("--url", default=DEFAULT_URL)
    p_export.add_argument("--output", "-o", default=None)
    p_export.add_argument("--force", action="store_true")
    p_export.set_defaults(func=cmd_export)

    p_install = sub.add_parser("install", help="Install skills from a running server into an agent's skill folder.")
    p_install.add_argument("names", nargs="*", help="Skill names. Omit with --all.")
    p_install.add_argument("--all", action="store_true", help="Install every skill in the catalog.")
    p_install.add_argument("--agent", choices=sorted(AGENT_DIRS), default="universal", help="Target agent convention (default: universal).")
    p_install.add_argument("--dir", default=None, help="Explicit destination skills directory (overrides --agent).")
    p_install.add_argument("--project", action="store_true", help="Install into the current project instead of the user folder.")
    p_install.add_argument("--force", action="store_true", help="Replace already installed skills.")
    p_install.add_argument("--url", default=DEFAULT_URL)
    p_install.set_defaults(func=cmd_install)

    p_bridge = sub.add_parser("mcp-stdio", help="Bridge stdio MCP clients to a running HTTP server.")
    p_bridge.add_argument("--url", default=DEFAULT_URL)
    p_bridge.add_argument("--timeout", type=float, default=120.0)
    p_bridge.set_defaults(func=cmd_mcp_stdio)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except CliError as exc:
        print(f"skilldock: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
