# VOPA public backend image
# The portfolio slice stays backend-first: one runtime, no parallel demo container.

FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libmagic-dev \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY pyproject.toml README.md ./
COPY backend ./backend
COPY src ./src

RUN pip install --upgrade pip && pip install .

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
    libmagic1 \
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

RUN mkdir -p /app/data/uploads /app/data/processed && chown -R vopa:vopa /app/data

USER vopa

EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl --fail http://localhost:8001/health || exit 1

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8001"]
