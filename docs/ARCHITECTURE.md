# 架构与设计

## 一句话

一个 Python 标准库 HTTP 进程，读取若干 `SKILL.md` 文件夹，把同一份只读目录同时
暴露为网页、REST API 和 MCP 服务器；Dockerfile 只负责把它装进一个非 root、
只读根文件系统也能跑的 slim 镜像。

```text
                 ┌──────────────────── browser ────────────────────┐
                 │           /            /assets/*                │
                 ▼                                                  │
  ┌───────────────────────  skilldock (one process)  ──────────────┐
  │                                                               │
  │  catalog.py        SKILL.md loader, search, zip, safe paths   │
  │     │                                                         │
  │  markdown.py       escape-first Markdown → HTML               │
  │     │                                                         │
  │  app.py            ThreadingHTTPServer routes                 │
  │   ├── GET /, /assets/*            static web console          │
  │   ├── GET /api/*                  JSON + ZIP downloads        │
  │   └── POST /mcp ──► mcp.py        JSON-RPC (stateless)        │
  │                                                               │
  │  cli.py            serve/list/search/show/install/export/     │
  │                    validate/healthcheck/mcp-stdio             │
  └───────────────────────────────────────────────────────────────┘
        ▲ reads (startup, read-only)             ▲ downloads over HTTP
  skilldock/skills/*.md                    python -m skilldock install
  /data/skills (extra-skills, ro)          /api/skills/{name}/download
```

## 模块

| 文件 | 职责 |
|---|---|
| `skilldock/catalog.py` | frontmatter 子集解析、技能校验与加载、搜索评分、分类统计、ZIP 打包、安全文件访问。 |
| `skilldock/markdown.py` | 先转义再解析的 Markdown → HTML，支持标题、列表、代码块、表格、引用、链接白名单。 |
| `skilldock/mcp.py` | 无状态 MCP JSON-RPC：initialize/ping/tools/resources/资源模板；4 个只读工具。 |
| `skilldock/app.py` | `ThreadingHTTPServer`：静态资源、REST 路由、CORS、CSP、错误映射、请求体上限、MCP POST。 |
| `skilldock/cli.py` | `argparse` 子命令；HTTP 客户端；安全解压与安装；stdio↔HTTP MCP 桥。 |
| `skilldock/web/` | 无框架、无外链的静态前端：`index.html`、`styles.css`、`app.js`、`logo.svg`。 |
| `skilldock/skills/` | 12 个内置通用技能与 5 份参考文件。 |
| `tests/` | 标准库 `unittest`：目录、Markdown、HTTP、MCP、CLI、部署资产。 |
| `docs/` | API、部署、写技能、架构、验证记录、截图。 |

## 数据模型

`Skill` 是只读 dataclass：`name`、`title`、`description`、`category`、`tags`、
`version`、`license`、`icon`、`order`、正文 `body`、原始 `raw`、配套 `files`、
`frontmatter`、`source`。

- 启动时扫描目录，一次载入内存；之后只读，因此无需锁。
- 搜索：空格分词（AND）；在 name/title/description/tags/category/body 中做大小写
  不敏感的包含匹配；按命中字段加权排序。中文按子串，无需分词依赖。
- API 的 `summary()` 不含正文与 HTML；只有 `GET /api/skills/{name}` 才渲染返回。
- 旧版本的 `Catalog` 对象不会被修改；额外的目录顺序固定，同名后者覆盖前者并记录 warning。

## 为什么是标准库

- **可审计**：总共约 2,000 行 Python（含注释），没有框架、模板或第三方依赖。
- **镜像小、构建快**：`docker build` 只复制文件，没有 `pip install` 或编译步骤。
- **离线可用**：前端没有 CDN、字体或外部请求；模型/API Key 都不需要。
- **测试稳定**：测试不需要网络；MCP 的 HTTP 与 stdio 两条路径都可离线验证。

代价：Markdown 渲染器只覆盖常用语法；没有 WebSocket；HTTP 服务器是单进程多线程，
不适合作为大规模公网服务。对 SkillDock 的定位（个人/小团队的内网技能站）这些是
有意的取舍。

## HTTP 行为

- `ThreadingHTTPServer` + `BaseHTTPRequestHandler`，`protocol_version = HTTP/1.1`，
  每个响应都写正确的 `Content-Length`。浏览器复用连接。
- 所有静态资源通过白名单映射到 `web/` 中的固定文件名，不存在路径穿越面。
- API 的错误统一为 JSON；未知路由 404；写 API 405。
- `GET /mcp` / `DELETE /mcp` 返回 405 + `Allow: POST`；只有 POST 接受 JSON-RPC。
- HTML 响应带 CSP：
  `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; ...`。
  前端 JS 是外部静态文件，没有内联脚本；动态文本在写入 DOM 前经过 `esc()`。
- 服务端渲染的 Markdown 先整体转义 `< > &`，再应用受控的行内语法；链接只允许
  `http://`、`https://`、`mailto:`，并带 `rel="noopener noreferrer"`。

## MCP 设计

- **无状态**：不需要 `Mcp-Session-Id`、不保存 SSE 流。每个 POST 是一组独立 JSON-RPC
  请求/通知，处理完即返回。这样重启/扩缩容无状态问题，也方便用 curl 调试。
- **协议协商**：支持 `2025-06-18` / `2025-03-26` / `2024-11-05`；客户端请求其中之一
  就回同一个，未知则回最新 `2025-06-18`。
- **只读能力**：`tools.listChanged=false`、`resources.subscribe=false`。
- **工具结果**：除了供模型读的 `content[0].text`（Markdown 列表或完整 SKILL.md），
  还提供 `structuredContent` 给需要程序化处理的客户端。没有声明 `outputSchema`。
- **错误语义**：工具级问题用 `result.isError=true`；协议层问题用 JSON-RPC `error`。
- **资源**：`skilldock://skills/{name}` 和 `skilldock://skills/{name}/files/{path}`；
  二进制用 `blob`。
- **stdio 桥**：`python -m skilldock mcp-stdio` 作为客户端本机进程逐行转发到 HTTP；
  通知（202 空响应）不输出；网络错误编码为 JSON-RPC error 并保留请求 `id`。

更细的请求/响应形状见 [API.md](API.md)。

## 安全模型

| 面 | 措施 |
|---|---|
| 文件读取 | 技能名只能来自已加载的目录项；配套文件拒绝 `..`、绝对路径、`:`、`\\`、空段、符号链接；`Path.resolve()` 再确认在技能根目录内。 |
| 符号链接 | 扫描时不跟随目录/文件符号链接，也不会打进 ZIP。 |
| ZIP 下载 | 只打包已加载技能中的普通文件；确定性时间戳与权限。 |
| 客户端安装 | 校验每个 ZIP 条目的路径、大小与符号链接；限制 500 个文件 / 20 MB 解压；先解到同目录临时目录再替换。 |
| XSS | Markdown 先转义；只允许安全链接协议；服务端返回的 HTML 再写入 dialog；前端其它动态文本用 `esc()`。CSP 限制脚本只能同源。 |
| DoS 基础 | MCP 请求体 ≤ 2 MB；`SKILL.md` ≤ 512 KB；技能文件清单只在启动时计算。未内置限流。 |
| 容器 | 非 root UID/GID 10001、只读根文件系统、`/tmp` tmpfs、drop ALL capabilities、`no-new-privileges`、默认仅绑定宿主机 localhost。 |
| 写入 | 没有写入/上传/执行 API；自定义技能只能通过挂载目录增加并重启载入。 |
| 技能内容 | 只分发，不执行。Agent 会读技能文本，所以应只挂载你信任的技能。 |

无认证是设计选择：默认只监听 localhost 的只读目录。若要暴露到不可信网络，请在
反向代理层加 TLS 与认证。

## 测试策略

- `unittest`，无第三方测试框架；每个测试类在独立临时端口启动真实服务器（线程内），
  因此 API/MCP 测试走真实 socket，而不是 mock 路由。
- 覆盖：12 个内置技能全部加载与渲染、frontmatter 边界、搜索与筛选、ZIP 一致性、
  路径穿越/符号链接、REST 状态码与头、MCP JSON-RPC（initialize、tools、resources、
  batch、错误码）、CLI 安装/安全解压/stdio 桥、Dockerfile 与 Compose 的静态约束、
  前端无外部依赖与版本一致性。
- 浏览器验收由 Playwright Core（本机 Chrome，headless）驱动真实页面：卡片、搜索、
  分类、弹窗、复制、Tabs、空状态、移动端无横向溢出等，详见 [VERIFICATION.md](VERIFICATION.md)。

## 已知限制与可能的下一步

- v1.0 无认证/限流/TLS（交给反向代理）；适合本地或内网。
- 技能目录只在启动时加载；没有上传 API 或热重载。
- Markdown 渲染器有意保持小而安全：不支持脚注、HTML、嵌套列表缩进等复杂语法；
  不支持代码高亮。
- 没有使用数据库或缓存：每次启动重新扫描；目录很小所以足够。
- 可能的 v1.1：`/api/skills/{name}` 分页/ETag、目录热重载、可选的 Bearer Token、
  多语言界面、技能使用统计（不收集个人数据）。
