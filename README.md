# SkillDock

**把通用技能，装进每一个 Agent。**

SkillDock 是一个可以用一条 Docker Compose 命令启动的「通用 Agent Skills 技能站」。
它把 12 个原创、可直接使用的通用技能装进同一个容器，同时提供：

- **网页技能库** —— 搜索、分类浏览、看完整技能说明、一键下载；
- **MCP 服务器** —— 任何支持 MCP 的 Agent 填一个地址就能搜索并读取技能；
- **REST API** —— 只读 JSON / ZIP 接口，方便脚本和其他运行时接入；
- **零依赖 CLI** —— 把技能装进 Claude Code、Codex、Cursor、Gemini CLI 或通用目录；
- **可扩展目录** —— 把你自己的 `SKILL.md` 文件夹挂进 `extra-skills/` 即可。

不需要模型 API Key，不需要数据库，没有第三方 Python/npm 依赖，离线也能跑。MIT 开源。

![SkillDock 首页](docs/screenshots/01-hero.png)

## 为什么是 SkillDock

Agent Skills 正在成为跨 Agent 的通用约定：一个文件夹 + 一个 `SKILL.md`。但实际用起来仍有几件麻烦事：

- 好技能散落在不同仓库，团队里每个人的 Agent 装得不一样；
- Claude Code、Codex、Cursor、Gemini CLI 的本地技能目录各不相同；
- 想让 Agent 按需调用技能，却不想给每个客户端重复拷贝文件；
- 找到一份“通用技能”，打开却发现只是几条空泛的提示词。

SkillDock 的解法很直接：**一份目录，一个容器，三种取用方式**。内置技能不是占位符，每个都有
明确的适用场景、输入检查、工作流程、可复制的输出模板、质量红线与自检清单。

## 一分钟启动

前置条件：Docker Engine 24+ 与 Compose v2（Docker Desktop 自带）。

```bash
git clone https://github.com/weidec/skilldock.git
cd skilldock

docker compose up -d --build
docker compose ps          # 等 STATUS 显示 healthy

# 打开 http://127.0.0.1:8787/
curl http://127.0.0.1:8787/api/health
```

> 已在当前仓库目录里？把第一行换成 `cd skilldock` 即可。
> 默认**只绑定本机回环地址** `127.0.0.1:8787`，不会暴露到局域网。

停止：`docker compose down`。换端口：`SKILLDOCK_HOST_PORT=9000 docker compose up -d`。

更多部署细节（docker run、反向代理、健康检查、排错、升级回滚、资源限制）见
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)。

## 内置 12 个通用技能

| 分类 | 技能 | 你会得到什么 |
|---|---|---|
| 沟通表达 | **会议纪要** · `meeting-notes` | 一句话结论、决议清单、带负责人/截止时间的行动项、风险与待确认、跟进邮件 |
| 沟通表达 | **商务邮件** · `email-drafting` | 请求、跟进催办、婉拒、道歉、升级等场景的主题、正文与发送前检查 |
| 沟通表达 | **客户回复** · `customer-support` | 接住情绪的回复 + 可执行方案 + 内部备注 + 升级建议；不越权承诺 |
| 沟通表达 | **翻译润色** · `translate-polish` | 忠实又自然的译文/润色稿、术语表与关键处理说明 |
| 思考分析 | **调研综述** · `research-synthesis` | 问题定义、来源分级、结论—证据表、分歧/空白、下一步验证 |
| 思考分析 | **决策备忘录** · `decision-memo` | 选项（含维持现状与试点）、权重评估、推荐及前提、止损信号 |
| 思考分析 | **数据分析** · `data-analysis` | 数据体检、指标口径、真实计算、结论摘要、图表建议与局限 |
| 产品与汇报 | **产品需求文档** · `prd-writing` | 问题/目标/非目标、用户故事、可测试验收标准、成功指标、风险 |
| 产品与汇报 | **演示大纲** · `slide-outline` | 受众与行动、叙事主线、每页结论句、证据、讲稿要点、问答准备 |
| 产品与汇报 | **周报月报** · `weekly-report` | 一句话总结、目标进度、关键成果、未完成与偏差、具体支持请求、下周期计划 |
| 效率方法 | **提示词打磨** · `prompt-polish` | 可直接使用的 Prompt、变量表、3 个自测用例、关键改动与失败处理 |
| 效率方法 | **合同风险审阅** · `contract-review` | 立场与范围、一页结论、风险条款清单、具体修改文本；不构成法律意见 |

另外内置 5 份参考文件（会后邮件范例、来源分级、分析检查手册、叙事结构、合同审阅清单），
可通过 MCP 的 `read_skill_file` 或网页的「配套文件」读取。

完整技能说明在 [`skilldock/skills/`](skilldock/skills/)；每个都有独立文件夹。

## 让 Agent 用上它

### 方式一：MCP（推荐，零安装）

SkillDock 在 `http://127.0.0.1:8787/mcp` 提供**无状态 Streamable HTTP** MCP 服务器。
任何支持该传输方式的 MCP 客户端添加下面这个地址即可：

```json
{
  "mcpServers": {
    "skilldock": {
      "url": "http://127.0.0.1:8787/mcp"
    }
  }
}
```

```bash
# Claude Code
claude mcp add --transport http skilldock http://127.0.0.1:8787/mcp

# Codex：~/.codex/config.toml
# [mcp_servers.skilldock]
# url = "http://127.0.0.1:8787/mcp"

# Cursor：保存为项目根目录 .cursor/mcp.json（内容同上方的 mcpServers JSON）
```

Agent 会看到 4 个只读工具：

| 工具 | 作用 |
|---|---|
| `search_skills` | 按中英文关键词/分类搜索，返回匹配技能与触发说明 |
| `list_skills` | 列出全部技能 |
| `get_skill` | 读取完整 `SKILL.md`，Agent 随后按说明执行任务 |
| `read_skill_file` | 读取参考文件（如合同检查清单、分析手册） |

同时提供 MCP Resources：`skilldock://skills/{name}`。

只支持 stdio 的老客户端，可用内置桥接（需本机有 Python 3.10+）：

```bash
python -m skilldock mcp-stdio --url http://127.0.0.1:8787
```

### 方式二：装进 Agent 的技能目录

不用 MCP 也可以把技能直接复制进 Agent 扫描的文件夹。CLI 只依赖 Python 标准库：

```bash
# 在 SkillDock 仓库根目录执行
python -m skilldock install --all --agent claude --url http://127.0.0.1:8787
python -m skilldock install meeting-notes --agent universal
```

| `--agent` | 安装位置（用户级） |
|---|---|
| `universal`（默认） | `~/.agents/skills` |
| `claude` | `~/.claude/skills` |
| `codex` | `~/.codex/skills` |
| `cursor` | `~/.cursor/skills` |
| `gemini` | `~/.gemini/skills` |

`--project` 安装到当前项目的对应目录；`--dir PATH` 可指定任意位置；`--force` 更新已安装技能。
安装完重启/新开 Agent 会话让它重新扫描技能目录。

### 方式三：在网页里直接用

打开 <http://127.0.0.1:8787/>：

1. 搜索（按 `/` 聚焦搜索框）或按分类筛选 12 个技能；
2. 点开卡片查看完整说明、配套文件与安装命令；
3. 复制安装命令、下载单个 ZIP，或下载全部 ZIP 交给任何支持 Agent Skills 的工具。

![技能详情](docs/screenshots/03-skill-detail.png)

## REST API 与 MCP 速览

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查：版本、技能数、warnings、uptime |
| GET | `/api/skills?q=&category=&tag=` | 搜索 / 筛选，返回摘要与分类计数 |
| GET | `/api/skills/{name}` | 完整技能：raw、渲染 HTML、files、frontmatter |
| GET | `/api/skills/{name}/download` | 单技能 ZIP |
| GET | `/api/skills/{name}/files/{path}` | 读取配套参考文件 |
| GET | `/api/export` | 全部技能 ZIP（含 `skilldock-manifest.json`） |
| POST | `/mcp` | MCP JSON-RPC（Streamable HTTP，无状态） |

```bash
curl "http://127.0.0.1:8787/api/skills?q=%E4%BC%9A%E8%AE%AE"   # 搜索“会议”
curl "http://127.0.0.1:8787/api/skills/meeting-notes"
curl -o meeting-notes.zip "http://127.0.0.1:8787/api/skills/meeting-notes/download"
```

完整的请求/响应字段、MCP 工具 schema、错误码见 [docs/API.md](docs/API.md)。

## 添加你自己的技能

把符合 Agent Skills 约定的文件夹放进 `extra-skills/`（容器内只读挂载到 `/data/skills`）：

```text
extra-skills/
└── release-checklist/
    ├── SKILL.md
    └── references/rollback.md
```

```bash
python -m skilldock validate --extra-skills-dir extra-skills
docker compose restart skilldock      # v1.0 启动时加载，不热重载
```

同名技能会覆盖内置技能；格式错误的技能会被跳过并打印 warning，不影响其他技能。
如何写 frontmatter、结构模板与发布前清单见 [docs/ADDING-SKILLS.md](docs/ADDING-SKILLS.md)。

## 配置项

| 变量 | 默认 | 说明 |
|---|---|---|
| `SKILLDOCK_HOST_PORT` | `8787` | 仅 Compose：宿主机端口（始终只绑定 127.0.0.1） |
| `SKILLDOCK_PORT` | `8787` | 容器内监听端口 / healthcheck |
| `SKILLDOCK_EXTRA_SKILLS_DIR` | `/data/skills`（镜像内） | 额外技能目录；同目录可多个（用系统 path 分隔符） |
| `SKILLDOCK_SKILLS_DIR` | 内置技能目录 | 替换主技能目录（可多个） |
| `SKILLDOCK_URL` | `http://127.0.0.1:8787` | 仅 CLI 的默认服务地址 |

## 安全设计

- **只读**：没有写入/上传/执行 API，不存数据库；自定义技能只能通过挂载目录添加。
- **默认不暴露公网**：Compose 只发布 `127.0.0.1:<port>`。CORS 允许跨源读取只读 API，
  所以不要把含内部信息的技能目录暴露到不可信网络；对外请加认证代理。
- **容器纵深防御**：非 root UID/GID `10001:10001`、只读根文件系统、`/tmp` 为 8 MB tmpfs、
  `cap_drop: ALL`、`no-new-privileges`。
- **路径安全**：技能名来自已加载目录；文件读取拒绝 `..`、绝对路径、冒号、反斜杠与符号链接。
- **安全渲染**：Markdown 先转义后解析，链接只允许 `http/https/mailto`；首页有严格 CSP；
  前端动态文本全部转义。
- **安全安装**：CLI 解压 ZIP 时校验路径、大小、条目数、符号链接，先解到临时目录再替换。
- **技能不是代码**：SkillDock 从不执行技能中的命令，只把它们当作给 Agent 的说明分发；
  但 Agent 会读到内容，请只挂载信任的技能。

SkillDock v1.0 没有内置登录/TLS/限流；面向公网部署时请放在带认证的反向代理后面。

## 项目结构

```text
skilldock/
├── docker-compose.yml        # 一键部署与服务安全默认值
├── Dockerfile                # python:3.12-slim，非 root，HEALTHCHECK
├── extra-skills/             # 挂载：放你自己的技能
├── skilldock/
│   ├── app.py                # HTTP 静态资源 / REST / MCP 路由
│   ├── catalog.py            # 技能加载 / 校验 / 搜索 / ZIP / 安全路径
│   ├── markdown.py           # 先转义再解析的 Markdown → HTML
│   ├── mcp.py                # 无状态 JSON-RPC：tools & resources
│   ├── cli.py                # serve/list/search/show/install/export/validate/…
│   ├── skills/               # 12 个内置通用技能 + 5 份参考文件
│   └── web/                  # 无框架、无外链的网页技能库
├── tests/                    # 标准库 unittest（目录/HTTP/MCP/CLI/部署资产）
├── docs/                     # API、部署、添加技能、架构、验证、截图
├── pyproject.toml            # 可选 pip install -e .；无运行依赖
├── CHANGELOG.md · LICENSE
```

设计取舍与模块细节见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 本地开发与测试

不装 Docker 也能跑服务（Python 3.10+，零第三方依赖）：

```bash
python -m skilldock serve              # http://127.0.0.1:8787/
python -m skilldock validate           # 校验内置 12 个技能
python -m unittest discover -s tests -v
```

或安装为命令：`python -m pip install -e .`，然后直接用 `skilldock serve`。

本机验证结果与复现命令见 [docs/VERIFICATION.md](docs/VERIFICATION.md)：

- Python 单元/集成测试 **76 个**（74 通过、2 个符号链接用例因当前 Windows 账号无 symlink 权限跳过）；
- 真实无头 Chrome 的网页 E2E **36 项检查全部通过**（卡片、搜索、分类、弹窗、复制、连接片段、移动端）；
- Compose 配置经独立 Compose CLI 的 `config` 解析通过，Dockerfile 经 Hadolint 检查；
- **未在交付环境实际 `docker build`**：该 Windows 机器没有 Docker daemon，详见验证文档。

## 已知边界

- v1.0 没有内置认证/TLS/限流，适合个人或小团队内网；
- 单进程 `ThreadingHTTPServer`，面向轻量使用；没有热重载、上传 API、ETag 缓存；
- Markdown 渲染器刻意保持小而安全，不支持 HTML、脚注、嵌套列表缩进等复杂语法；
- 不内置大模型调用：技能只是给 Agent 的说明，模型由你的 Agent 提供。

## License

[MIT](LICENSE) © 2026 weidec
