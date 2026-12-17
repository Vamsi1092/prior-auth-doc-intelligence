# syntax=docker/dockerfile:1
# One image for api / worker / ui; docker-compose picks the command.
# No secrets are baked in: configuration comes from the environment at run time.

FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.17 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv

WORKDIR /app

# Dependencies first, so code changes don't invalidate this layer.
COPY pyproject.toml uv.lock .python-version README.md LICENSE ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --group ui --no-install-project

COPY src ./src
COPY alembic.ini ./
COPY migrations ./migrations
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --group ui --no-editable

RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/data \
    && chown app:app /app/data
USER app

ENV PATH="/app/.venv/bin:$PATH" \
    APP_ENV=ci \
    STORAGE_DIR=/app/data

EXPOSE 8000
CMD ["uvicorn", "priorauth.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
