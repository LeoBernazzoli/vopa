#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE_FILE="$ROOT_DIR/deploy/dotsocr/docker-compose.yml"

if ! command -v docker >/dev/null 2>&1; then
  echo "docker not found"
  exit 1
fi

if docker compose version >/dev/null 2>&1; then
  COMPOSE=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE=(docker-compose)
else
  echo "docker compose not found (tried 'docker compose' and 'docker-compose')"
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "docker daemon is not running or not reachable"
  exit 1
fi

echo "[dotsocr] starting service with compose file: $COMPOSE_FILE"
"${COMPOSE[@]}" -f "$COMPOSE_FILE" up -d

echo "[dotsocr] waiting for API..."
for i in {1..60}; do
  if curl -fsS "http://localhost:18000/v1/models" >/dev/null 2>&1; then
    echo "[dotsocr] ready at http://localhost:18000"
    "${COMPOSE[@]}" -f "$COMPOSE_FILE" ps
    exit 0
  fi
  sleep 3
done

echo "[dotsocr] started but health endpoint did not become ready in time"
echo "Check status:"
"${COMPOSE[@]}" -f "$COMPOSE_FILE" ps || true
echo "Check logs: docker logs dotsocr-vllm"
exit 1
