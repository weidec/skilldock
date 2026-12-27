# 验证记录

记录时间：2026-12-27 ～ 2026-12-28（Asia/Shanghai）。

## 环境

| 项目 | 版本 / 说明 |
|---|---|
| 操作系统 | Windows 11 专业工作站版（10.0.26300） |
| Python | 3.12.14（标准库 `unittest`） |
| Node.js | v24.22.3（仅用于浏览器验收脚本） |
| Playwright Core | 1.66.1（驱动本机 Chrome） |
| Chrome | 162.0.8222.0，headless |
| Hadolint | 2.12.0（Windows x86_64 单文件） |
| Docker Compose CLI | v5.8.1（独立二进制，仅用于 `config` 解析） |
| Docker daemon | **本机不可用**：没有 `docker` 命令、Docker Desktop、WSL 发行版，且 BIOS 虚拟化未启用 |

## 1. Python 单元 / 集成测试

```powershell
# 在仓库根目录
$env:PYTHONIOENCODING = "utf-8"
python -m unittest discover -s tests -v
```

结果：

```text
Ran 76 tests in 13.413s

OK (skipped=2)
```

**74 passed, 2 skipped, 0 failed**。跳过的 2 个是符号链接测试：当前 Windows 账号没有创建
symlink 的权限，测试在尝试创建链接时主动 `skipTest`。生产代码中拒绝符号链接的逻辑仍由
其他路径安全测试覆盖。

覆盖范围：

- `tests/test_catalog.py`：frontmatter 子集解析、12 个内置技能加载、4 个分类计数、
  5 份参考文件、中英文/正文搜索、AND 多词、分类/标签筛选、ZIP 确定性、ZIP 清单、
  路径穿越（`..`、绝对路径、盘符、反斜杠）、缺失技能、额外目录覆盖、无效技能降级为
  warning、符号链接跳过（skipped）。
- `tests/test_markdown.py`：标题/列表/表格/代码/引用/分隔线、HTML 注入转义、
  `javascript:` 链接不可点击、安全链接只转义一次、多行块、波浪线围栏嵌套、12 个技能
  全量渲染、列表续号。
- `tests/test_http.py`：首页与内联安全头（CSP 等）、静态资源、HEAD 无响应体、健康检查、
  列表结构、搜索/分类、技能详情、参考文件、单技能 ZIP、全量 ZIP、404 JSON、
  穿越拒绝、只读 405、OPTIONS 预检、MCP GET/DELETE 405。
- `tests/test_mcp.py`：初始化与协议版本协商、通知 202、ping、tools/list、四个工具
  （list/search/get/read）、参数错误、未知工具、resources/list、资源模板、
  resources/read（技能正文与参考文件）、未知资源、未知方法、批量请求、
  非法 JSON → 400 `-32700`、Content-Type 宽松处理。
- `tests/test_cli.py`：`validate`、`list`、`search`、`show`、`healthcheck`、`export`、
  `install`（单技能/`--all`/跳过/`--force`/`--project`/非法名字）、不可达服务器的
  友好错误、stdio MCP 桥（含通知不输出、连接错误 JSON-RPC）、目标目录解析、
  安全解压拒绝 zip-slip/绝对路径/符号链接（zip 条目）。
- `tests/test_deployment_assets.py`：Dockerfile 约定（slim、非 root、EXPOSE、
  HEALTHCHECK、ENTRYPOINT/CMD、无安装步骤）、Compose 安全默认值（localhost 端口、
  read-only、cap_drop、no-new-privileges、只读挂载、tmpfs、healthcheck、无 latest）、
  `.dockerignore`、`pyproject.toml` 元数据、前端无外部依赖、版本/许可一致、
  无凭证/超大文件。

## 2. 真实浏览器 E2E

脚本：[`tests/e2e/browser_smoke.mjs`](../tests/e2e/browser_smoke.mjs)。
运行方式（本机用已有 Playwright Core 路径与 Chrome）：

```powershell
$env:SKILLDOCK_URL = "http://127.0.0.1:8788"       # 本次测试端口；8787 被另一个本地应用占用
$env:PLAYWRIGHT_CORE = "<path-to-playwright-core>"
$env:CHROME_PATH = "C:\Program Files\Google\Chrome\Application\chrome.exe"
$env:SKILLDOCK_SCREENSHOTS = "docs\screenshots"
node tests\e2e\browser_smoke.mjs
```

最终结果：

```text
SUMMARY total=36 passed=36 failed=0 errors=0
```

**36 项检查全部通过，0 个 console error、0 个 page error、0 个失败请求。** 覆盖：

- 首屏标题/主视觉、12 张卡片、计数、5 个分类筛选、6 个接入 Tab、页脚版本；
- 点击卡片打开真实 `<dialog>`，标题/HTML 渲染/模板代码块/配套文件列表/安装命令；
- 切换安装目标更新命令、复制安装命令到剪贴板、Toast、复制原始 Markdown（CRLF 归一化）；
- 关闭弹窗恢复滚动与焦点；
- 搜索（`合同 风险 审阅` → 仅 contract-review，`1 / 12`）、空状态、清除筛选恢复 12 张、
  分类筛选 4 张沟通表达；
- `/` 快捷键聚焦搜索、Tab 方向键切换；
- MCP Tab JSON 解析为合法配置且 URL 正确、Claude Code Tab 命令正确、复制按钮读回剪贴板；
- 390×844 @2x 移动端：无横向溢出、首屏按钮/描述不超出视口（right=374）、
  terminal 占满 358 px 栅格、弹窗在视口内（370×824）、弹窗内无横向溢出；
- 桌面 1440×960 截图与完整长截图（`docs/screenshots/`，共 12 张）。

截图由真实页面生成（`docs/screenshots/01-hero.png` … `11-mobile-dialog-template.png`）。

## 3. 部署资产检查

### Compose 配置解析（实际执行）

```powershell
# 本次交付环境使用独立下载的 Compose CLI v5.8.1 单文件二进制（不随仓库分发）
docker-compose.exe -f docker-compose.yml config
# 安装了 Docker Desktop / Docker Engine 的机器上等价于：
docker compose -f docker-compose.yml config
```

结果：**exit 0**。解析出的关键配置：

- 端口 `127.0.0.1:8787 → 8787`（`host_ip: 127.0.0.1`）
- `read_only: true`、`tmpfs: /tmp:size=8m`
- `cap_drop: [ALL]`、`security_opt: ["no-new-privileges:true"]`
- `./extra-skills → /data/skills`（`read_only: true`）
- `image: skilldock:1.0.0`、`restart: unless-stopped`
- `healthcheck.test: ["CMD","python","-m","skilldock","healthcheck"]`
- 环境变量 `SKILLDOCK_HOST=0.0.0.0`、`SKILLDOCK_PORT=8787`、
  `SKILLDOCK_EXTRA_SKILLS_DIR=/data/skills`

### Dockerfile 静态检查（实际执行）

```powershell
# 本次使用 Hadolint 2.12.0 的独立 Windows 单文件二进制（不随仓库分发）
hadolint.exe Dockerfile
# 或使用你本机安装的 hadolint：
hadolint Dockerfile
```

结果：**exit 0，无告警**（Hadolint 2.12.0）。另有 `tests/test_deployment_assets.py`
对 Dockerfile/Compose 关键约束做回归断言。

### 没有完成的验证

**本机没有 Docker daemon，因此没有实际执行 `docker build`、`docker run` 或
`docker compose up`。** 以下事项需在带 Docker 的机器上首次启动时确认：

- 镜像能否成功拉取 `python:3.12-slim` 并构建；
- 容器内 `HEALTHCHECK` 变为 `healthy`；
- 只读根文件系统 / tmpfs / 权限 / 端口映射在目标 Docker 版本上的实际行为。

应用层行为（同一 `python -m skilldock serve` 入口、同一环境变量）已通过本地 Python
进程 + 真实 HTTP + 真实浏览器完整验证；Compose 与 Dockerfile 也经过独立工具解析。
但这不能替代一次真实的容器构建与启动。

在装有 Docker 的机器上验收：

```bash
docker compose up -d --build
docker compose ps                       # 期望 healthy
curl http://127.0.0.1:8787/api/health   # 期望 skills: 12, warnings: 0
curl http://127.0.0.1:8787/api/skills/meeting-notes
```

## 4. 其他冒烟

- `python -m skilldock validate` → `PASS — 12 skills validated, 0 warnings.`
- `python -m pip wheel . --no-deps` 构建成功（`skilldock-1.0.0-py3-none-any.whl`，102 KB）；
  检查 wheel 包含 12 个 `SKILL.md`、5 份参考文件、4 个 web 资源和 `skilldock` console script；
  安装到临时目录后 `python -m skilldock validate` 仍通过。验证完已删除 `build/` 与
  `skilldock.egg-info/` 构建产物。
- `python -m skilldock serve --port 8788` 实际启动服务；通过 `urllib` 与 curl 验证
  `/api/health`、`/api/skills`、`/api/skills/meeting-notes`、ZIP 下载、
  MCP `initialize` / `tools/list` / `tools/call` / `resources/list` / `resources/read`。
- `claude mcp add …` 等连接片段为静态生成文本；本次没有真实 Claude Code / Codex /
  Cursor 客户端可验证其注册流程，MCP 协议本身用自建 HTTP 客户端与 stdio 桥测试覆盖。
- 没有调用真实第三方模型（SkillDock 不需要模型 Key；技能只被分发，不被执行）。

## 5. 复现命令

```bash
# Python tests
python -m unittest discover -s tests -v

# 起一个本地非 Docker 预览
python -m skilldock serve

# 浏览器 E2E（需 Node + playwright-core + Chrome/Chromium）
node tests/e2e/browser_smoke.mjs
```
