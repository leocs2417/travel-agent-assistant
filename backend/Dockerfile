FROM ghcr.io/astral-sh/uv:0.13.10 AS uv
FROM node:22-bookworm-slim AS test-node
FROM python:3.12-slim AS base

WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

RUN groupadd --gid 10001 travel \
    && useradd --uid 10001 --gid travel --no-create-home travel \
    && install -d -o travel -g travel -m 0700 /app/runtime
FROM base AS development
ENV UV_PROJECT_ENVIRONMENT=/opt/travel-venv \
    UV_CACHE_DIR=/tmp/travel-uv-cache \
    UV_LINK_MODE=copy \
    PATH="/opt/travel-venv/bin:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin"
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project \
    && chown -R travel:travel /opt/travel-venv /tmp/travel-uv-cache
USER travel
EXPOSE 8000

FROM development AS test
USER root
COPY --from=test-node /usr/local/bin/node /usr/local/bin/node
COPY --from=test-node /usr/local/lib/node_modules/corepack /usr/local/lib/node_modules/corepack
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright \
    NEXT_TELEMETRY_DISABLED=1 \
    COREPACK_HOME=/opt/corepack \
    CI=1
WORKDIR /test/frontend
COPY --from=test_frontend package.json pnpm-lock.yaml ./
COPY pyproject.toml uv.lock /test/backend/
RUN ln -s ../lib/node_modules/corepack/dist/corepack.js /usr/local/bin/corepack \
    && corepack enable \
    && pnpm install --frozen-lockfile \
    && pnpm exec playwright install --with-deps chromium \
    && chown -R travel:travel /test /opt/corepack
COPY scripts/run_docker_tests.sh /usr/local/bin/travel-tests
USER travel
ENV UV_OFFLINE=1
ENTRYPOINT ["sh", "/usr/local/bin/travel-tests"]
CMD ["all"]

FROM base AS production
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY app ./app
COPY scripts ./scripts

USER travel
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-proxy-headers"]
