FROM ghcr.io/astral-sh/uv:0.12.1 AS uv
FROM python:3.13-slim AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
COPY core/pyproject.toml core/pyproject.toml
COPY apps/cli/pyproject.toml apps/cli/pyproject.toml
RUN uv sync --locked --no-dev --no-install-workspace --group observability
COPY core core
RUN uv sync --locked --no-dev --no-editable --group observability

FROM python:3.13-slim AS runtime
WORKDIR /app
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 AGENT_STATE_PATH=/var/lib/agent-orbit/state.sqlite3
COPY --from=build /app/.venv /app/.venv
COPY apps/api/fastapi apps/api/fastapi
RUN mkdir -p /var/lib/agent-orbit && chown 10001:10001 /var/lib/agent-orbit && chmod 0700 /var/lib/agent-orbit
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "apps.api.fastapi.main:app", "--host", "0.0.0.0", "--port", "8000"]
