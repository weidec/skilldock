# SkillDock API 参考

SkillDock 的 HTTP 层只有两个面：**只读 REST API** 和 **MCP（Model Context Protocol）**。
默认地址 `http://127.0.0.1:8787`。所有响应都是 UTF-8；API 请求不需要登录或密钥。

> 安全边界：SkillDock 故意不提供写入、上传、执行接口。想增加技能，请把文件夹放进
> `extra-skills/`（容器内 `/data/skills`）后重启容器。默认端口只绑定 `127.0.0.1`。

## 通用约定

- JSON 响应带 `Content-Type: application/json; charset=utf-8`，且 `Cache-Control: no-store`。
- 错误响应统一为：`{"error": "machine_code", "message": "human readable"}`。
- 常见状态码：`200` 成功；`400` 请求体格式错误（MCP）；`404` 技能/文件/路由不存在；
  `405` 只读接口收到写方法；`413` MCP 请求体超过 2 MB；`500` 未预期错误。
- `/api/*`、`/mcp` 与 `OPTIONS` 预检返回宽松的 CORS 响应，方便本地页面或工具直接读取。
- 所有响应带 `X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、
  `Referrer-Policy: no-referrer`。首页 HTML 另有严格 CSP。

## REST API

### `GET /api/health`

存活与就绪探针（Docker `HEALTHCHECK` 也调用它）。

```json
{
  "status": "ok",
  "service": "skilldock",
  "version": "1.0.0",
  "skills": 12,
  "warnings": 0,
  "uptime_seconds": 42.1
}
```

### `GET /api/meta`

轻量元信息：`name`、`version`、`skill_count`、`categories`、`mcp_path`、`license`。

### `GET /api/skills`

列出与搜索技能。查询参数（都可选）：

| 参数 | 说明 |
|---|---|
| `q` | 关键词；空格分隔的多个词是 AND。匹配名称、标题、描述、标签、分类和正文（不区分英文大小写；中文按子串匹配）。 |
| `category` | 精确分类名，例如 `沟通表达`。 |
| `tag` | 精确标签，例如 `CSV`（大小写不敏感）。 |

响应：

```json
{
  "query": "会议",
  "category": "",
  "tag": "",
  "total": 2,
  "skill_count": 12,
  "categories": [
    { "name": "沟通表达", "count": 4 },
    { "name": "思考分析", "count": 3 },
    { "name": "产品与汇报", "count": 3 },
    { "name": "效率方法", "count": 2 }
  ],
  "skills": [
    {
      "name": "meeting-notes",
      "title": "会议纪要",
      "description": "把杂乱的会议记录、语音转写或零散要点……",
      "category": "沟通表达",
      "tags": ["会议", "纪要", "行动项", "跟进邮件"],
      "version": "1.0.0",
      "license": "MIT",
      "icon": "🗒️",
      "file_count": 1,
      "char_count": 2072,
      "source": "bundled"
    }
  ],
  "version": "1.0.0"
}
```

- `total` 是匹配当前查询的数量；`skill_count` 是目录中技能总数（用于显示“3 / 12”）。
- 有 `q` 时按相关度排序（名称/标题命中权重更高），无 `q` 时按内置 `order` 排序。
- `source` 为 `bundled` 或 `custom`（`extra-skills/` 覆盖内置时为 `custom`）。

### `GET /api/skills/{name}`

单个技能完整信息。返回上面 `skills[]` 的全部字段，外加：

| 字段 | 说明 |
|---|---|
| `raw` | 原始 `SKILL.md`（含 frontmatter）。 |
| `html` | 服务端渲染并转义后的安全 HTML（用于网页）。 |
| `files` | 配套文件列表 `[{"path": "references/xxx.md", "size": 2080}]`，不含 `SKILL.md`。 |
| `frontmatter` | 解析后的 frontmatter 对象（`metadata` 为嵌套对象）。 |

不存在时返回 `404 {"error":"skill_not_found", ...}`。

### `GET /api/skills/{name}/download`

下载单个技能的 ZIP。`Content-Disposition: attachment; filename="{name}.zip"`。
ZIP 顶层是 `<name>/` 文件夹，包含 `SKILL.md` 与所有配套文件；时间戳固定，便于校验。

### `GET /api/skills/{name}/files/{path}`

读取技能配套文件（`references/...`）。只允许技能文件夹内的普通文件：
绝对路径、`..`、反斜杠、冒号、符号链接都会被拒绝并返回 `404`。
不只读文本：按文件扩展名推断 MIME，`text/*` 返回 UTF-8 字符集。

### `GET /api/export`（别名 `/api/export.zip`）

下载整个目录的 ZIP，文件名 `skilldock-bundle-v1.0.0.zip`：

```text
skilldock-manifest.json
meeting-notes/SKILL.md
meeting-notes/references/follow-up-email-example.md
...
```

清单格式：

```json
{
  "name": "skilldock-bundle",
  "format": "agent-skills",
  "generator": "SkillDock 1.0.0",
  "license": "MIT",
  "skills": [
    {
      "name": "meeting-notes",
      "title": "会议纪要",
      "description": "…",
      "category": "沟通表达",
      "tags": ["会议", "纪要", "行动项", "跟进邮件"],
      "version": "1.0.0"
    }
  ]
}
```

### 其他方法与路径

- `HEAD` 对任意 GET 路由可用（无响应体）。
- `POST /api/*`、`DELETE /api/*` → `405 method_not_allowed`。这是只读目录，不是写入 API。
- 未知路由 → `404 not_found` JSON。
- `OPTIONS` → `204`，`Access-Control-Allow-Origin: *`，允许
  `GET, HEAD, POST, OPTIONS`。

### curl 示例

```bash
BASE=http://127.0.0.1:8787

curl "$BASE/api/health"
curl "$BASE/api/skills?q=%E4%BC%9A%E8%AE%AE"        # 搜索“会议”
curl "$BASE/api/skills/meeting-notes"
curl -o meeting-notes.zip "$BASE/api/skills/meeting-notes/download"
curl "$BASE/api/skills/meeting-notes/files/references/follow-up-email-example.md"
curl -o skilldock-bundle.zip "$BASE/api/export"
```

## MCP Endpoint

- 地址：`POST /mcp`
- 传输：**Streamable HTTP**，无状态，不需要 `Mcp-Session-Id`。
- 支持协议版本：`2025-06-18`、`2025-03-26`、`2024-11-05`。
  服务器按 `initialize` 请求的 `protocolVersion` 回应；不认识的版本回退到 `2025-06-18`。
- 请求头：`Content-Type: application/json`；建议带
  `Accept: application/json, text/event-stream`（本服务器始终回普通 JSON）。
- 通知（没有 `id` 的 JSON-RPC 消息）→ `202 Accepted` 空响应体。
- 错误 JSON → `200` 带 JSON-RPC `error`；解析失败 → `400` + `-32700`。
- `GET /mcp` → `405`（不提供 SSE 长连接）；`DELETE /mcp` → `405`（无会话可删）。
- 请求体上限 2 MB。支持 JSON-RPC 批量数组。

### initialize

请求：

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "initialize",
  "params": {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": { "name": "curl", "version": "1.0" }
  }
}
```

响应 `result`（节选）：

```json
{
  "protocolVersion": "2025-06-18",
  "capabilities": {
    "tools": { "listChanged": false },
    "resources": { "subscribe": false, "listChanged": false }
  },
  "serverInfo": { "name": "skilldock", "title": "SkillDock", "version": "1.0.0" },
  "instructions": "SkillDock hosts reusable Agent Skills. When a user's task matches a skill description, call search_skills or list_skills first, then call get_skill …"
}
```

初始化后客户端发 `notifications/initialized`（无 `id`），服务器返回 `202`。
`ping` 返回 `{}`。

### Tools

`tools/list` 返回 4 个只读工具（`annotations: {readOnlyHint: true, openWorldHint: false}`）：

| 工具 | 参数（JSON Schema `inputSchema`） | 返回 |
|---|---|---|
| `search_skills` | `query`（必填，string）、`category`（可选）、`limit`（1–50，默认 10） | 文本列表 + `structuredContent: {total, returned, skills[]}` |
| `list_skills` | `category`（可选） | 文本列表 + `structuredContent: {total, skills[]}` |
| `get_skill` | `name`（必填） | `content[0].text` 为完整 `SKILL.md`；`structuredContent` 含 `name/title/description/category/tags/files` |
| `read_skill_file` | `name`、`path`（都必填） | 文本文件内容 |

调用格式：

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",
  "params": {
    "name": "get_skill",
    "arguments": { "name": "meeting-notes" }
  }
}
```

工具执行失败（找不到技能、路径不安全、参数缺失、未知工具）会返回
`result: {content:[{type:"text", text:"..."}], isError: true}`，而不是 JSON-RPC 协议错误。
未实现的方法返回 `-32601`；非法请求返回 `-32600`；内部错误 `-32603`。

`get_skill` 成功响应的形状：

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "result": {
    "content": [{ "type": "text", "text": "---\nname: meeting-notes\n…" }],
    "structuredContent": {
      "name": "meeting-notes",
      "title": "会议纪要",
      "description": "…",
      "category": "沟通表达",
      "tags": ["会议", "纪要", "行动项", "跟进邮件"],
      "files": ["references/follow-up-email-example.md"]
    },
    "isError": false
  }
}
```

### Resources

- `resources/list`：每个技能一条 `skilldock://skills/{name}`，`mimeType: text/markdown`，
  带 `name`、`title`、`description`。
- `resources/templates/list`：
  - `skilldock://skills/{name}` — 完整 `SKILL.md`
  - `skilldock://skills/{name}/files/{path}` — 配套文件
- `resources/read` 的 `params.uri` 接受以上两种 URI；读取文本文件返回
  `contents: [{uri, mimeType, text}]`，二进制文件返回 `blob`（base64）。
- 不存在的资源：JSON-RPC error `-32002`。

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "resources/read",
  "params": { "uri": "skilldock://skills/contract-review" }
}
```

### 一分钟用 curl 调 MCP

```bash
curl -s http://127.0.0.1:8787/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

（Stateless 服务器不要求先 `initialize` 才能列表，方便调试；标准客户端仍应先 initialize。）

### stdio 桥接

只支持 stdio 的 MCP 客户端可以用内置桥接（需要本机有克隆下来的仓库与 Python 3.10+）：

```bash
python -m skilldock mcp-stdio --url http://127.0.0.1:8787
```

它逐行读 stdin 的 JSON-RPC 消息、POST 到 `/mcp`、把响应逐行写到 stdout；
通知不输出。连接失败时以 JSON-RPC error `-32000` 回应原请求的 `id`，不会污染 stdout。
