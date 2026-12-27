# Docker 部署指南

SkillDock 的部署单元就是一个容器：纯 Python 标准库 + 静态前端，无数据库、无外部服务、
无 pip 安装步骤、不用提供任何模型 API Key。

## 前置条件

- Docker Engine 24+（或其他支持 Compose v2 的运行时，如 Docker Desktop、Podman 的
  compose 兼容层）。
- 不需要在宿主机安装 Python 或 Node。
- 默认占用 `127.0.0.1:8787`；镜像架构跟随 `python:3.12-slim`（amd64 / arm64）。

## 方式 A：Docker Compose（推荐）

```bash
# 在仓库根目录
docker compose up -d --build
docker compose ps          # 等到 STATUS 显示 healthy
curl http://127.0.0.1:8787/api/health
```

打开 <http://127.0.0.1:8787/>。停止并清理容器：

```bash
docker compose down
```

`docker-compose.yml` 已经写好的安全默认值：

| 项目 | 默认 |
|---|---|
| 端口 | 只绑定 `127.0.0.1:${SKILLDOCK_HOST_PORT:-8787}` → 容器 8787 |
| 镜像内用户 | UID/GID `10001:10001`，非 root |
| 根文件系统 | `read_only: true`；只给 `/tmp` 一个 8 MB tmpfs |
| Linux capabilities | `cap_drop: [ALL]`；`no-new-privileges:true` |
| 自定义技能 | `./extra-skills` 只读挂载到 `/data/skills` |
| 重启策略 | `unless-stopped` |
| 健康检查 | 每 30s 调 `python -m skilldock healthcheck` |

换宿主机端口（例如 9000）：

```bash
cp .env.example .env
# 编辑 .env：SKILLDOCK_HOST_PORT=9000
docker compose up -d --build
```

或在当前 shell 临时指定：

```bash
SKILLDOCK_HOST_PORT=9000 docker compose up -d --build   # bash / zsh
$env:SKILLDOCK_HOST_PORT=9000; docker compose up -d --build   # PowerShell
```

> 想让局域网或公网访问，需要同时改 compose 的端口绑定去掉 `127.0.0.1:` 前缀。
> 这会把只读技能目录暴露给能访问该端口的人，建议放在带 TLS 和认证的反向代理后面。

## 方式 B：docker build + docker run

```bash
docker build -t skilldock:1.0.0 .

docker run -d --name skilldock \
  --restart unless-stopped \
  -p 127.0.0.1:8787:8787 \
  --read-only --tmpfs /tmp:size=8m \
  --cap-drop ALL --security-opt no-new-privileges:true \
  -v "$PWD/extra-skills:/data/skills:ro" \
  skilldock:1.0.0

curl http://127.0.0.1:8787/api/health
docker logs -f skilldock
```

PowerShell 里 `-v` 可写 `-v "${PWD}\extra-skills:/data/skills:ro"`。
容器不写任何持久化数据（全程无状态）；唯一需要备份的是你自己的 `extra-skills/` 目录。

## 镜像做了什么

```dockerfile
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    SKILLDOCK_HOST=0.0.0.0 SKILLDOCK_PORT=8787 \
    SKILLDOCK_EXTRA_SKILLS_DIR=/data/skills
WORKDIR /app
RUN groupadd --system --gid 10001 skilldock \
 && useradd --system --uid 10001 --gid 10001 ... skilldock
COPY --chown=10001:10001 skilldock ./skilldock
USER 10001:10001
EXPOSE 8787
HEALTHCHECK ... CMD ["python", "-m", "skilldock", "healthcheck"]
ENTRYPOINT ["python", "-m", "skilldock"]
CMD ["serve"]
```

没有 `pip install`、没有 build 阶段依赖、没有 shell 作为入口。

## 配置项（环境变量）

| 变量 | 默认 | 说明 |
|---|---|---|
| `SKILLDOCK_HOST` | `127.0.0.1`（镜像内 `0.0.0.0`） | 监听地址。容器里必须 `0.0.0.0` 才能被端口映射到。 |
| `SKILLDOCK_PORT` | `8787` | 容器内监听端口；`healthcheck` 也读它。 |
| `SKILLDOCK_SKILLS_DIR` | 内置 `skilldock/skills` | 主技能目录（可多个，用系统 path 分隔符分隔）。设置后替代内置目录。 |
| `SKILLDOCK_EXTRA_SKILLS_DIR` | 空（镜像内 `/data/skills`） | 额外技能目录，加载在内置技能之后；同名同名覆盖。可多个，用 path 分隔符分隔。 |
| `SKILLDOCK_URL` | `http://127.0.0.1:8787` | **仅 CLI** 的默认服务地址。 |
| `SKILLDOCK_HOST_PORT` | `8787` | **仅 compose** 的宿主机端口。 |

查看容器内已加载技能数：`curl /api/health` 的 `skills` 字段，或 `docker logs skilldock`
开头的 `SkillDock 1.0.0 — N skills loaded`。

## 添加自己的技能

```text
extra-skills/
└── my-team-skill/
    ├── SKILL.md
    └── references/checklist.md
```

1. 按 [ADDING-SKILLS.md](ADDING-SKILLS.md) 写 `SKILL.md`。
2. 本地校验：`python -m skilldock validate --extra-skills-dir extra-skills`（可选）。
3. `docker compose restart skilldock`（目录是启动时加载的，v1.0 不热重载）。
4. `curl http://127.0.0.1:8787/api/skills/my-team-skill` 确认。

格式错误不会让服务崩溃：会跳过该技能并在启动日志里打印 warning；`/api/health`
的 `warnings` 会增加。同名技能覆盖内置版本（`source: "custom"`）。

> 只挂载你信任的技能。技能是写给 Agent 的指令，可能影响 Agent 后续行为；
> SkillDock 本身从不执行技能里的代码或命令。

## 更新与回滚

```bash
git pull
docker compose up -d --build      # 重新构建并替换容器
docker compose ps
curl http://127.0.0.1:8787/api/health
```

回滚：检出版本 tag 后重新 `docker compose up -d --build`，或把 `image:` 改为已保留的旧
镜像标签。升级不会修改 `extra-skills/`。

## 反向代理提示

把 SkillDock 放到 Nginx / Caddy / Traefik 后面时：

- 转发 `/`、`/api/`、`/assets/` 和 `/mcp`；加 TLS 与访问控制（Basic Auth / OIDC /
  IP allowlist 任选）。
- `/mcp` 是 POST-only 的 JSON 响应，但建议仍然关闭代理缓冲并放大读超时，以兼容
  不同 MCP 客户端与未来可能的流式响应：

```nginx
location /mcp {
    proxy_pass http://127.0.0.1:8787;
    proxy_buffering off;
    proxy_read_timeout 3600s;
    client_max_body_size 2m;
    proxy_set_header Authorization $http_authorization;
}
```

- `GET /mcp` 故意返回 `405`（不提供 SSE 长连接）；不要用健康检查访问它，用
  `/api/health`。
- 反向代理的认证不会被 SkillDock 校验；任何能到达 `POST /mcp` 的请求都能读取技能。

## 健康检查与排错

```bash
docker compose ps
docker inspect --format '{{.State.Health.Status}}' skilldock
docker logs --tail 100 skilldock
curl http://127.0.0.1:8787/api/health
```

| 现象 | 排查 |
|---|---|
| `port is already allocated` | 换宿主机端口：`SKILLDOCK_HOST_PORT=9000`，或释放 8787。 |
| `unhealthy` | `docker logs skilldock` 看启动错误；确认容器内 `SKILLDOCK_PORT` 与 compose 的 8787 映射一致；`docker exec skilldock python -m skilldock healthcheck`。 |
| 浏览器打不开但 curl 正常 | 检查是否通过代理/VPN 访问 localhost；确认地址是 `http://127.0.0.1:<宿主机端口>/`。 |
| MCP 客户端连不上 | 客户端必须支持 **Streamable HTTP**；旧客户端用 `python -m skilldock mcp-stdio --url http://127.0.0.1:8787` 桥接；容器内 `SKILLDOCK_URL` 不应直接给宿主机 MCP 客户端使用。 |
| 自定义技能没出现 | 确认目录里有 `SKILL.md`、文件夹名与 `name` 相同、`description` 存在；`docker compose restart skilldock`；看启动 warning。 |
| `docker compose config` 报变量错误 | 确认 `.env` 里只有 `SKILLDOCK_HOST_PORT=8787` 这类 KEY=VALUE；不支持空格或引号混用。 |
| Windows 挂载路径为空 | 确认在仓库根目录执行；Docker Desktop 需要该盘符已共享；可用绝对路径绑定。 |

## 验证与限制（v1.0.0）

- 应用层已通过完整单元/集成测试与真实 Chrome 端到端检查（见 [VERIFICATION.md](VERIFICATION.md)）。
- 交付环境没有可用的 Docker daemon，**未在本机实际执行 `docker build`/`docker run`**；
  Compose 配置通过独立 Compose CLI 的 `config` 解析，Dockerfile 通过 Hadolint 静态检查。
  请在具备 Docker 的机器上首次执行 `docker compose up -d --build` 并确认 `healthy`。
- 单容器、单进程（`ThreadingHTTPServer`），适合个人/小团队与内网；不内置 TLS、认证、
  RBAC、限流与持久化写入。对公网暴露前请加反向代理与访问控制。
- 技能目录启动时加载，v1.0 不支持热重载或 API 上传；重启容器即可。
