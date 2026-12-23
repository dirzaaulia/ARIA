FROM python:3.14-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

RUN apt-get update && apt-get install -y --no-install-recommends \
    git ripgrep curl ca-certificates nodejs npm \
    && npm install -g opencode-ai pyright typescript-language-server typescript \
    && npm cache clean --force \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system safe.directory '*'

COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock alembic.ini ./
RUN uv sync --frozen --no-dev --no-install-project

COPY alembic ./alembic
COPY src ./src
RUN uv sync --frozen --no-dev \
    && useradd -m -u 1000 aria \
    && mkdir -p /workspaces /home/aria/.cache \
    && chown -R aria:aria /app /workspaces /home/aria

USER aria
EXPOSE 8765
# ARIA_SKIP_MIGRATIONS=1 is used by deploy rollback: an older image cannot
# resolve a newer Alembic revision.
CMD ["sh", "-c", "if [ \"${ARIA_SKIP_MIGRATIONS:-0}\" != 1 ]; then alembic upgrade head || exit 1; fi; exec uvicorn aria.presentation.main:app --host 0.0.0.0 --port 8765"]
