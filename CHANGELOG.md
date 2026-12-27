# Changelog

All notable changes to SkillDock are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [1.0.0] — 2026-12-27

First public release.

### Added

- **Docker deployment** — one-command `docker compose up -d --build`; slim
  `python:3.12-slim` image with no pip install, non-root UID/GID 10001,
  read-only root filesystem, dropped capabilities, `no-new-privileges`,
  loopback-only published port, and a container `HEALTHCHECK`.
- **12 original universal Agent Skills** in Chinese, covering communication,
  analysis, product/reporting and working methods: meeting notes, business
  email, customer replies, translation/polish, research synthesis, decision
  memos, data analysis, PRD writing, presentation outlines, weekly reports,
  prompt polish and contract risk review. Five supporting reference files.
- **Web console** — dependency-free static UI with hero, searchable/filterable
  skill library, rendered Markdown detail dialog, copy install command, raw
  Markdown copy, downloads, per-agent install selector, connection snippets
  for MCP / Claude Code / Codex / Cursor / CLI / REST, and mobile layout.
- **REST API** — read-only JSON endpoints for health, catalog, search,
  categories, skill detail, supporting files, single-skill ZIP and full bundle
  ZIP (`/api/health`, `/api/skills`, `/api/skills/{name}`, …).
- **MCP server** — stateless Streamable HTTP endpoint at `POST /mcp` with
  protocol negotiation (`2025-06-18`, `2025-03-26`, `2024-11-05`) and four
  read-only tools: `search_skills`, `list_skills`, `get_skill`,
  `read_skill_file`; plus `resources/list`, `resources/templates/list` and
  `resources/read` for `skilldock://skills/{name}`.
- **CLI** — `serve`, `list`, `search`, `show`, `install` (claude / codex /
  cursor / gemini / universal targets, `--project`, `--dir`, `--force`),
  `export`, `validate`, `healthcheck`, and `mcp-stdio` for stdio-only MCP
  clients. Safe ZIP extraction and install path validation.
- **Custom skills** — drop `SKILL.md` folders into `extra-skills/` (mounted
  read-only at `/data/skills`); same-name skills override bundled ones; bad
  skills are skipped with warnings instead of crashing the service.
- **Docs** — Chinese README plus API, Docker deployment, adding skills,
  architecture and verification notes; screenshots from the real UI.
- **Tests** — standard-library `unittest` suite covering catalog, Markdown
  safety, HTTP API, MCP JSON-RPC, CLI/installation, and deployment asset
  guardrails; browser E2E via Playwright Core against real Chrome.

### Security

- Escape-first Markdown renderer with safe link scheme allow-list.
- Skill file access blocks path traversal, absolute paths and symlinks.
- ZIP downloads are built only from validated loaded skills.
- Client install rejects zip-slip, symlinks, oversized archives and bad names.
- Default compose publishes only on `127.0.0.1`; no write/execute API.

### Known limitations

- No built-in authentication, TLS or rate limiting (use a reverse proxy).
- Skills are loaded at startup; no hot reload or upload API in v1.0.
- Single-process server intended for personal / small-team use.
