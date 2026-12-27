# syntax=docker/dockerfile:1
#
# SkillDock runtime image. No package-install step, no build toolchain, no database:
# the app is pure Python standard library plus static web assets.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    SKILLDOCK_HOST=0.0.0.0 \
    SKILLDOCK_PORT=8787 \
    SKILLDOCK_EXTRA_SKILLS_DIR=/data/skills

LABEL org.opencontainers.image.title="SkillDock" \
      org.opencontainers.image.description="Docker-ready home for portable Agent Skills: web console, REST API and MCP." \
      org.opencontainers.image.version="1.0.0" \
      org.opencontainers.image.licenses="MIT"

WORKDIR /app

# Run as an unprivileged user with a fixed UID/GID for predictable bind mounts.
RUN groupadd --system --gid 10001 skilldock \
    && useradd --system --uid 10001 --gid 10001 --no-create-home \
       --home-dir /nonexistent --shell /usr/sbin/nologin skilldock \
    && mkdir -p /data/skills \
    && chown -R 10001:10001 /data/skills

COPY --chown=10001:10001 skilldock ./skilldock
COPY --chown=10001:10001 LICENSE README.md ./

USER 10001:10001
EXPOSE 8787
VOLUME ["/data/skills"]

HEALTHCHECK --interval=30s --timeout=4s --start-period=5s --retries=3 \
  CMD ["python", "-m", "skilldock", "healthcheck"]

ENTRYPOINT ["python", "-m", "skilldock"]
CMD ["serve"]
