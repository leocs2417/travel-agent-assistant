FROM ghcr.io/astral-sh/uv:0.13.10 AS uv
FROM python:3.12-slim

WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project \
    && groupadd --gid 10001 travel \
    && useradd --uid 10001 --gid travel --no-create-home travel \
    && install -d -o travel -g travel -m 0700 /app/runtime
COPY app ./app
COPY scripts ./scripts

USER travel
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-proxy-headers"]
