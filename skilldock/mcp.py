"""A stateless Model Context Protocol endpoint over Streamable HTTP.

Implements the JSON-RPC surface that matters for reading skills:
initialize, ping, tools, resources and resource templates. No session state
is kept, which makes the server trivial to scale and to restart.
"""

from __future__ import annotations

import base64
import json
import mimetypes
from typing import Any
from urllib.parse import unquote

from . import __version__
from .catalog import Catalog, SkillError

SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
LATEST_PROTOCOL = SUPPORTED_PROTOCOLS[0]
SERVER_NAME = "skilldock"
RESOURCE_PREFIX = "skilldock://skills/"

INSTRUCTIONS = (
    "SkillDock hosts reusable Agent Skills. When a user's task matches a skill "
    "description, call search_skills or list_skills first, then call get_skill "
    "with the chosen skill's name and follow its instructions. Use "
    "read_skill_file for supporting checklists and templates. Skills are "
    "instructions, not executable code: apply them with the tools you already "
    "have and never invent facts they ask you to verify."
)

TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_skills",
        "title": "Search skills",
        "description": (
            "Search the SkillDock catalog by keywords (English or Chinese). "
            "Returns matching skills with their name, title, description and "
            "category. Use this when you want a reusable workflow for a task."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Keywords such as '会议纪要' or 'contract review'."},
                "category": {"type": "string", "description": "Optional exact category name."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "list_skills",
        "title": "List skills",
        "description": "List every skill in the SkillDock catalog, optionally filtered by category.",
        "inputSchema": {
            "type": "object",
            "properties": {"category": {"type": "string", "description": "Optional exact category name."}},
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "get_skill",
        "title": "Read a skill",
        "description": (
            "Return the complete SKILL.md instructions for one skill, plus the "
            "list of supporting files. Follow the returned instructions."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "Skill name, e.g. 'meeting-notes'."}},
            "required": ["name"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "read_skill_file",
        "title": "Read a supporting skill file",
        "description": "Read one supporting file referenced by a skill (for example references/checklist.md).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Skill name."},
                "path": {"type": "string", "description": "Path relative to the skill folder."},
            },
            "required": ["name", "path"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
]


class RpcError(Exception):
    def __init__(self, code: int, message: str, data: Any | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data

    def to_dict(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.data is not None:
            error["data"] = self.data
        return error


def _text_content(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": False}


def _tool_error(message: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _skill_line(skill: Any, index: int | None = None) -> str:
    prefix = f"{index}. " if index is not None else "- "
    tags = " / ".join(skill.tags)
    tail = f" · 标签: {tags}" if tags else ""
    return (
        f"{prefix}**{skill.title}** (`{skill.name}`) · {skill.category}{tail}\n"
        f"   {skill.description}"
    )


class McpHandler:
    def __init__(self, catalog: Catalog):
        self.catalog = catalog

    # ----- JSON-RPC envelope ---------------------------------------------
    def handle(self, payload: Any) -> Any | None:
        """Handle a parsed JSON-RPC payload; return the response or None."""
        if isinstance(payload, list):
            responses = []
            for item in payload:
                try:
                    response = self._handle_one(item)
                except Exception:
                    response = {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32603, "message": "Internal error"},
                    }
                if response is not None:
                    responses.append(response)
            return responses or None
        return self._handle_one(payload)

    def _handle_one(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict):
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
        request_id = message.get("id")
        is_notification = "id" not in message
        method = message.get("method")
        if not isinstance(method, str) or not method:
            if is_notification:
                return None
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32600, "message": "Invalid Request: missing method"},
            }
        params = message.get("params") or {}
        if not isinstance(params, dict):
            if is_notification:
                return None
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32602, "message": "params must be an object"},
            }
        if is_notification:
            # initialized, cancelled, progress, roots/list_changed, ...
            return None
        try:
            result = self._dispatch(method, params)
        except RpcError as exc:
            return {"jsonrpc": "2.0", "id": request_id, "error": exc.to_dict()}
        except Exception as exc:  # pragma: no cover - defensive
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32603, "message": f"Internal error: {type(exc).__name__}"},
            }
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _dispatch(self, method: str, params: dict[str, Any]) -> Any:
        if method == "initialize":
            requested = params.get("protocolVersion")
            protocol = requested if requested in SUPPORTED_PROTOCOLS else LATEST_PROTOCOL
            return {
                "protocolVersion": protocol,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                },
                "serverInfo": {
                    "name": SERVER_NAME,
                    "title": "SkillDock",
                    "version": __version__,
                },
                "instructions": INSTRUCTIONS,
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            return self._call_tool(params)
        if method == "resources/list":
            return {"resources": self._resources()}
        if method == "resources/templates/list":
            return {
                "resourceTemplates": [
                    {
                        "uriTemplate": RESOURCE_PREFIX + "{name}",
                        "name": "Skill instructions",
                        "description": "The complete SKILL.md for a skill.",
                        "mimeType": "text/markdown",
                    },
                    {
                        "uriTemplate": RESOURCE_PREFIX + "{name}/files/{path}",
                        "name": "Supporting skill file",
                        "description": "A reference, template or checklist shipped with a skill.",
                    },
                ]
            }
        if method == "resources/read":
            return self._read_resource(params)
        if method == "prompts/list":
            return {"prompts": []}
        if method in ("logging/setLevel", "completion/complete"):
            return {}
        raise RpcError(-32601, f"Method not found: {method}")

    # ----- tools ---------------------------------------------------------
    def _call_tool(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return _tool_error("arguments must be an object")
        if name == "list_skills":
            category = str(arguments.get("category") or "").strip()
            skills = self.catalog.search(category=category)
            heading = f"SkillDock — {len(skills)} 个技能" + (f"（分类：{category}）" if category else "")
            text = heading + "\n\n" + "\n".join(_skill_line(s) for s in skills)
            return {
                **_text_content(text),
                "structuredContent": {
                    "total": len(skills),
                    "skills": [s.summary() for s in skills],
                },
            }
        if name == "search_skills":
            query = arguments.get("query")
            if not isinstance(query, str) or not query.strip():
                return _tool_error("query must be a non-empty string")
            try:
                limit = int(arguments.get("limit", 10))
            except (TypeError, ValueError):
                limit = 10
            limit = max(1, min(50, limit))
            category = str(arguments.get("category") or "").strip()
            matches = self.catalog.search(query, category)
            shown = matches[:limit]
            if shown:
                text = (
                    f"找到 {len(matches)} 个与「{query.strip()}」相关的技能"
                    + (f"（展示前 {len(shown)} 个）" if len(matches) > len(shown) else "")
                    + "：\n\n"
                    + "\n".join(_skill_line(s, idx + 1) for idx, s in enumerate(shown))
                    + "\n\n用 get_skill 读取选定技能的完整说明。"
                )
            else:
                text = f"没有找到与「{query.strip()}」相关的技能。可以调用 list_skills 查看全部技能。"
            return {
                **_text_content(text),
                "structuredContent": {
                    "total": len(matches),
                    "returned": len(shown),
                    "skills": [s.summary() for s in shown],
                },
            }
        if name == "get_skill":
            skill_name = arguments.get("name")
            if not isinstance(skill_name, str) or not skill_name:
                return _tool_error("name must be a non-empty string")
            skill = self.catalog.get(skill_name)
            if skill is None:
                return _tool_error(f"Skill not found: {skill_name}. Call list_skills to see available names.")
            return {
                **_text_content(skill.raw),
                "structuredContent": {
                    "name": skill.name,
                    "title": skill.title,
                    "description": skill.description,
                    "category": skill.category,
                    "tags": skill.tags,
                    "files": [f["path"] for f in skill.files],
                },
            }
        if name == "read_skill_file":
            skill_name = arguments.get("name")
            rel = arguments.get("path")
            if not isinstance(skill_name, str) or not isinstance(rel, str):
                return _tool_error("name and path are required strings")
            try:
                path = self.catalog.file_path(skill_name, rel)
            except SkillError as exc:
                return _tool_error(str(exc))
            data = path.read_bytes()
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                return _tool_error(f"{rel} is binary; fetch it from the HTTP API instead")
            return _text_content(text)
        return _tool_error(f"Unknown tool: {name}. Available tools: {', '.join(t['name'] for t in TOOLS)}")

    # ----- resources -----------------------------------------------------
    def _resources(self) -> list[dict[str, Any]]:
        return [
            {
                "uri": RESOURCE_PREFIX + skill.name,
                "name": f"{skill.name}: SKILL.md",
                "title": skill.title,
                "description": skill.description,
                "mimeType": "text/markdown",
            }
            for skill in self.catalog.all()
        ]

    def _read_resource(self, params: dict[str, Any]) -> dict[str, Any]:
        uri = params.get("uri")
        if not isinstance(uri, str) or not uri.startswith(RESOURCE_PREFIX):
            raise RpcError(-32602, f"Unsupported resource URI: {uri}")
        rest = uri[len(RESOURCE_PREFIX) :]
        if not rest:
            raise RpcError(-32602, "Resource URI is missing a skill name")
        if "/files/" in rest:
            name_part, _, rel_part = rest.partition("/files/")
            name = unquote(name_part)
            rel = unquote(rel_part)
            try:
                path = self.catalog.file_path(name, rel)
            except SkillError as exc:
                raise RpcError(-32002, str(exc)) from exc
            data = path.read_bytes()
            mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            try:
                return {"contents": [{"uri": uri, "mimeType": mime, "text": data.decode("utf-8")}]}
            except UnicodeDecodeError:
                return {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": mime,
                            "blob": base64.b64encode(data).decode("ascii"),
                        }
                    ]
                }
        name = unquote(rest)
        skill = self.catalog.get(name)
        if skill is None:
            raise RpcError(-32002, f"Resource not found: {uri}")
        return {"contents": [{"uri": uri, "mimeType": "text/markdown", "text": skill.raw}]}


def error_response(message: str, code: int = -32700, request_id: Any = None) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def dumps(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
