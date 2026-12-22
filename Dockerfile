# syntax=docker/dockerfile:1
# One image for migrate / api / worker / ui / seed; docker-compose picks the command.
# No secrets are baked in: configuration (EXECUTION_MODE, ANTHROPIC_API_KEY, ...) comes from the
# environment at run time, so going live never needs a rebuild.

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
# Demo mode replays the labelled sample cases (FIXTURES_DIR); seeding uploads them.
COPY fixtures ./fixtures
COPY scripts ./scripts
COPY ui ./ui
COPY .streamlit ./.streamlit
# Editable on purpose: `synthetic` and `eval` locate fixtures/ relative to the source tree
# (/app/src/priorauth/... -> /app/fixtures), which a site-packages install would break.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --group ui

RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/data \
    && chown app:app /app/data
USER app

ENV PATH="/app/.venv/bin:$PATH" \
    APP_ENV=ci \
    STORAGE_DIR=/app/data \
    FIXTURES_DIR=/app/fixtures/cases \
    LLM_CACHE_DIR=/app/data/llm-cache

EXPOSE 8000 8501
CMD ["uvicorn", "priorauth.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
