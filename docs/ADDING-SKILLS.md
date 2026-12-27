# 写一个自己的 Skill

SkillDock 使用的是开放的 **Agent Skills** 文件夹约定：一个目录，里面有必需的
`SKILL.md`，可以带 `references/`、`templates/`、`scripts/` 等配套文件。
同一份技能可以被 Claude Code、Codex、Cursor、Gemini CLI、Copilot 等 Agent 读取，
也可以由 SkillDock 通过 MCP / REST 提供。

## 最小示例

```text
extra-skills/
└── release-checklist/
    ├── SKILL.md
    └── references/
        └── rollback.md
```

`extra-skills/release-checklist/SKILL.md`：

```markdown
---
name: release-checklist
description: 发布前检查清单：按变更类型检查测试、灰度、回滚与通知是否就绪。用于用户准备上线、发布版本或做发布评审时。
license: MIT
metadata:
  title: 发布检查清单
  category: 工程效率
  tags: 发布, 上线, 回滚, 检查清单
  version: "1.0.0"
  icon: "🚦"
  order: "50"
---

# 发布检查清单

## 何时使用
…

## 工作流程
1. …

## 输出格式
…
```

## frontmatter 规则

必须从 `---` 开始，并以单独一行的 `---` 结束。SkillDock 使用内置的 YAML 子集解析器
（不依赖 PyYAML），支持普通标量、引号字符串、行内列表、块列表、嵌套映射、`|` / `>`
多行块。请使用 UTF-8 编码。

| 字段 | 必需 | 规则 |
|---|---|---|
| `name` | 是 | 小写字母、数字和单连字符：`^[a-z0-9]+(?:-[a-z0-9]+)*$`，最长 64。必须与父文件夹同名。 |
| `description` | 是 | 说明**做什么**以及**什么时候用**，最长 1024 字符。Agent 靠它决定是否加载技能，写清触发词。 |
| `license` | 建议 | 例如 `MIT`；缺省为「未声明」。 |
| `metadata` | 可选 | 字符串键值的嵌套映射，可包含 `title`、`category`、`tags`、`version`、`icon`、`order`。 |

SkillDock 的展示约定（都放在 `metadata` 里）：

| 键 | 默认 | 用途 |
|---|---|---|
| `title` | `name` | 卡片和弹窗显示的中文/易读标题。 |
| `category` | `未分类` | 分类筛选。 |
| `tags` | 空 | 逗号分隔字符串或行内列表；筛选和搜索用。 |
| `version` | `1.0.0` | 版本。 |
| `icon` | `◆` | 一个 emoji/符号，卡片图标。 |
| `order` | `999` | 排序数字（小在前）。 |

顶层也可以直接写 `tags` / `category` / `title`；`metadata` 优先。

## 正文结构建议

SkillDock 内置的 12 个技能遵循同一套可交付结构，可以直接参考：

1. **何时使用 / 不适用**：写清触发条件与边界，防止误触发。
2. **输入检查**：必须知道什么；缺信息时如何标注（不要编）。
3. **工作流程**：编号步骤，每步有可观察的动作与完成条件。
4. **输出格式**：给 Markdown 模板或 JSON Schema。模板用 ```` ```markdown ```` 围起来。
5. **质量规则 / 禁止项**：最容易被模型忽略的约束，逐条写出。
6. **交付前自检**：可勾选清单。
7. 可选 `references/*.md`：细节、检查表、示例。SKILL.md 只留主线，需要时让 Agent 读配套文件。

写描述时用“做什么 + 什么时候用 + 用户可能说的原话”。例如：

> 把会议转写整理成决议、带负责人和截止时间的行动项与跟进邮件。用于用户说“整理会议纪要”“提取 action items”，或粘贴会议记录时。

## 加载与覆盖

- 内置技能在 `skilldock/skills/`（`source: "bundled"`）。
- 额外目录由 `SKILLDOCK_EXTRA_SKILLS_DIR`（compose 里映射到 `./extra-skills`）指定，
  在内置之后加载；同名技能以后加载的为准（`source: "custom"`）。
- 符号链接目录、隐藏（`.`/`_` 开头）目录会被跳过；符号链接文件不会出现在列表或下载里。
- 无效技能（缺少 `name`/`description`、名字不合法、目录名不匹配、正文为空、
  `SKILL.md` 超过 512 KB、非 UTF-8 等）会被跳过并在启动时打印 warning，不影响其他技能。
- 额外目录不存在只会产生 warning，不会让服务退出。

## 校验

在仓库根目录、Python 3.10+：

```bash
# 校验内置技能（应 PASS，0 warnings）
python -m skilldock validate

# 同时校验你的 extra-skills 目录
python -m skilldock validate --extra-skills-dir extra-skills
```

如果使用 Docker 且宿主机没有 Python，可以临时用容器执行：

```bash
docker compose run --rm --no-deps --entrypoint python skilldock -m skilldock validate
```

## 安装到 Agent 的目录

不想走 MCP 时，可以用内置 CLI 把技能文件夹复制到各个 Agent 的约定位置：

```bash
# 从运行中的 SkillDock 安装全部技能
python -m skilldock install --all --agent claude --url http://127.0.0.1:8787

# 或只装一个
python -m skilldock install meeting-notes --agent cursor --url http://127.0.0.1:8787
```

| `--agent` | 默认用户目录 | 说明 |
|---|---|---|
| `universal`（默认） | `~/.agents/skills` | 跨 Agent 共享约定（Codex 仓库、Gemini CLI、Copilot 等多处会扫描） |
| `claude` | `~/.claude/skills` | Claude Code 个人技能目录 |
| `codex` | `~/.codex/skills` | Codex 个人技能目录 |
| `cursor` | `~/.cursor/skills` | Cursor 用户级技能目录 |
| `gemini` | `~/.gemini/skills` | Gemini CLI 用户级技能目录 |

`--project` 改成当前目录下的项目级目录；`--dir PATH` 覆盖一切；
`--force` 替换已存在的同名技能。安装前会校验 ZIP 内的路径、大小与符号链接，拒绝
zip-slip；通过后在目标目录里原子替换文件夹。

其它 Agent 的目录约定可能不同（如 Copilot 项目级 `.github/skills`、Codex 仓库级
`.codex/skills` 或 `.agents/skills`）。你可以直接用 `--dir` 指过去，或查看对应 Agent
的最新文档。项目级安装示例：`python -m skilldock install --all --project --agent universal --url …`。

## 发布前检查

- [ ] 文件夹名 == `name`，小写连字符，≤ 64 字符。
- [ ] `description` 同时写清“做什么”和“什么时候用”，包含用户可能说的触发词。
- [ ] 至少有一节「输出格式」和「自检」。
- [ ] 不写编造数据的指令；要求事实来自用户或可核实来源，缺失时标「待确认」。
- [ ] 不包含密码、Token、个人隐私或未授权素材。
- [ ] 若带脚本，确认脚本自身安全，并在技能里写清运行前提；SkillDock 不会执行它。
- [ ] `python -m skilldock validate` 通过。
- [ ] 用 MCP/网页分别打开确认渲染正常、配套文件可读。

如果要把第三方技能放进目录，先做一次静态安全审阅：技能是写给 Agent 的指令，
可能包含提示注入、隐藏 Unicode 或危险命令。SkillDock 负责“只分发、不执行”，
但你的 Agent 会读到内容；必要时先人工审核或使用技能扫描工具。
