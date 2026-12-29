# Single image for PaaS hosting (Render): the backend also serves the built frontend.
# Build context is the repository root.
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Shared limits read with `?raw` by the agent form (the source sits three levels up from /web/src/...).
COPY contracts/context-limits.json /contracts/context-limits.json
# Empty VITE_API_URL: the app calls the same origin it is served from.
ENV VITE_API_URL=""
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    AGENTIC_STATIC_DIR=/app/static

WORKDIR /app
# The backend depends on the MCP server package by path (../mcp-server) to serve /mcp.
COPY mcp-server/pyproject.toml /mcp-server/
COPY mcp-server/agentic_mcp /mcp-server/agentic_mcp
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/alembic.ini ./
COPY backend/alembic ./alembic
COPY backend/app ./app
# The MCP operation catalog read by app/core/agent_actions.py (parents[3] of /app/app/core/agent_actions.py).
COPY contracts/agent-actions.json /contracts/agent-actions.json
# Shared context limits read by app/core/context_limits.py (same depth as the catalog above).
COPY contracts/context-limits.json /contracts/context-limits.json
RUN uv sync --frozen --no-dev
COPY --from=web /web/dist ./static

RUN useradd --system --uid 10001 agentic
USER agentic

# Render injects PORT. Single worker on purpose: runner connections live in process memory.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
