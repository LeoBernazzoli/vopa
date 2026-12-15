# VOPA backend image: the FastAPI app and the ARQ worker share it (see docker-compose.yml).

FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install from uv.lock, so the image runs the dependency versions CI tests.
# Without the lock, pip resolves the newest releases instead, which pulled in
# graphrag-sdk 1.x and with it PyTorch and CUDA libraries the code never uses.
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project

COPY backend ./backend
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONFAULTHANDLER=1 \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH="/app" \
    API_HOST=0.0.0.0 \
    API_PORT=8001

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libharfbuzz0b \
    libharfbuzz-subset0 \
    libgdk-pixbuf-2.0-0 \
    libffi8 \
    shared-mime-info \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /bin/bash vopa

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=vopa:vopa backend ./backend
COPY --chown=vopa:vopa src ./src
COPY --chown=vopa:vopa pyproject.toml README.md ./
COPY --chown=vopa:vopa alembic.ini ./alembic.ini
COPY --chown=vopa:vopa migrations ./migrations
# The ingestion pipeline runs the V15 extractor as a subprocess.
COPY --chown=vopa:vopa scripts/experiments/vopa15/extract.py scripts/experiments/vopa15/render_graph_html.py ./scripts/experiments/vopa15/

RUN mkdir -p /app/data/uploads /app/data/processed /app/artifacts/runs \
    && chown -R vopa:vopa /app/data /app/artifacts /app/scripts

USER vopa

EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl --fail http://localhost:8001/health || exit 1

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8001"]
