# 放进你自己的技能

这个目录在容器里以只读方式挂载到 `/data/skills`。把任意符合 Agent Skills 约定的
技能文件夹放在这里：

```text
extra-skills/
└── my-skill/
    ├── SKILL.md
    └── references/        # 可选
```

`SKILL.md` 需要 YAML frontmatter，至少包含 `name` 和 `description`，且文件夹名与
`name` 一致。可以参考仓库内置的 `skilldock/skills/` 目录。

保存后重启容器让新技能生效：

```bash
docker compose restart skilldock
```

同名技能会覆盖内置技能（方便按团队习惯定制）。格式错误的技能会被跳过，并在容器
启动日志里给出 warning，不会影响其他技能。

> 小提示：不要在反引号模板里放大段凭证或客户隐私数据；技能是给 Agent 读的指令，
> 不是密钥保管箱。
