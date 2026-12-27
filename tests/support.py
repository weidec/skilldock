"""Shared helpers for the SkillDock test-suite."""

from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from skilldock.app import create_server  # noqa: E402
from skilldock.catalog import Catalog  # noqa: E402

SKILLS_DIR = ROOT / "skilldock" / "skills"

EXPECTED_SKILLS = {
    "meeting-notes",
    "email-drafting",
    "customer-support",
    "translate-polish",
    "research-synthesis",
    "decision-memo",
    "data-analysis",
    "prd-writing",
    "slide-outline",
    "weekly-report",
    "prompt-polish",
    "contract-review",
}


class LiveServer:
    """Run the real HTTP server on an ephemeral localhost port."""

    def __enter__(self) -> "LiveServer":
        self.catalog = Catalog([SKILLS_DIR])
        self.server = create_server(self.catalog, host="127.0.0.1", port=0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.port}"
        return self

    def __exit__(self, *_exc) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def fetch(
        self,
        path: str,
        method: str = "GET",
        body=None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        data = None
        if body is not None:
            if isinstance(body, (bytes, bytearray)):
                data = bytes(body)
            elif isinstance(body, str):
                data = body.encode("utf-8")
            else:
                data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request_headers = {"Accept": "*/*", "User-Agent": "skilldock-tests"}
        if data is not None:
            request_headers.setdefault("Content-Type", "application/json")
        if headers:
            request_headers.update(headers)
        req = urllib.request.Request(
            self.base + path, data=data, headers=request_headers, method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def json(self, path: str) -> dict:
        status, _headers, body = self.fetch(path)
        assert status == 200, (status, body[:300])
        return json.loads(body.decode("utf-8"))

    def mcp(self, payload, headers: dict[str, str] | None = None):
        hdrs = {"Accept": "application/json, text/event-stream"}
        if headers:
            hdrs.update(headers)
        return self.fetch("/mcp", method="POST", body=payload, headers=hdrs)


def rpc(method: str, params: dict | None = None, request_id: int | None = 1) -> dict:
    message = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        message["params"] = params
    if request_id is not None:
        message["id"] = request_id
    return message
