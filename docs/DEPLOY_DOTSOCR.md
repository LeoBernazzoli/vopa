# Deploy dots.ocr

This repository now supports deploying a dots.ocr service and consuming it from the v14 pipeline.

## 1) Deploy vLLM dots.ocr service (GPU)

Prerequisites:

- NVIDIA GPU host
- Docker daemon running
- `docker compose` (preferred) or `docker-compose`
- (optional) `HUGGING_FACE_HUB_TOKEN` exported if model download requires auth
- enough disk for large model image/layers

Run:

```bash
./scripts/deploy_dotsocr.sh
```

This starts:

- `deploy/dotsocr/docker-compose.yml`
- service endpoint at `http://localhost:18000`

Health check:

```bash
curl http://localhost:18000/v1/models
```

Container status:

```bash
docker compose -f deploy/dotsocr/docker-compose.yml ps
```

The compose profile includes a container healthcheck on `/v1/models`.

## 2) Use from VOPA CLI

### dotsocr parser via deployed service

```bash
PYTHONPATH=src python -m vopa.v14.cli ingest <file.pdf> \
  --parser dotsocr \
  --ocr-backend vllm
```

### Optional API URL override

By default, parser calls `http://localhost:18000/parse`.

Set custom endpoint:

```bash
export DOTSOCR_API_URL="http://<host>:<port>"
```

If your parse endpoint requires auth:

```bash
export DOTSOCR_API_TOKEN="<token>"
```

Optional runtime controls:

```bash
export DOTSOCR_TIMEOUT=300
export DOTSOCR_MAX_RETRIES=2
export DOTSOCR_RETRY_BACKOFF_SECONDS=1.0
```

## 3) dotsocr parser backend contract

For `backend in {replicate, vllm, http}`, `DotsOCRParser` calls:

- `POST {DOTSOCR_API_URL}/parse` with multipart form:
  - `file`
  - `backend`
  - `page_start`/`page_end` (optional)

Accepted response formats:

- `[{...page...}, ...]`
- `{"pages": [...]}`
- `{"result": {"pages": [...]}}`
- `{"data": {"pages": [...]}}`

Retry policy:
- retries on transient failures (`408`, `429`, `5xx`, network request errors)
- non-transient failures return explicit error message with endpoint/status

## 4) Environment matrix (recommended)

| Environment | Parser | OCR backend | Goal |
| --- | --- | --- | --- |
| Local dev (no GPU) | `pymupdf` | `mock` | fast tests, no OCR dependency |
| Local dev (API OCR) | `dotsocr` | `http`/`replicate` | integration validation |
| GPU server (self-hosted) | `dotsocr` | `vllm` | production-grade OCR path |

## Notes

- `--ocr-backend local` remains for adaptive parser (MLX path).
- dots.ocr parser backends are: `mock`, `replicate`, `vllm`, `http`.
