"""Document parser using Mistral OCR API (`mistral-ocr-2512`)."""

import base64
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)


class MistralOCRParser:
    """Parser that calls Mistral OCR and converts markdown pages to sections."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "mistral-ocr-2512",
        api_url: str = "https://api.mistral.ai/v1/ocr",
        timeout: float = 120.0,
        max_retries: int = 2,
        retry_backoff_seconds: float = 1.0,
    ) -> None:
        self.api_key = api_key or os.getenv("MISTRAL_API_KEY")
        self.model = model
        self.api_url = api_url
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self.last_usage_info: dict[str, Any] = {}

    def parse(
        self,
        filepath: str,
        page_range: Optional[tuple[int, int]] = None,
        pages: Optional[list[int]] = None,
    ) -> dict[str, Any]:
        """Parse a document via Mistral OCR API.

        Args:
            filepath: Path to PDF file.
            page_range: Optional (start, end) 1-indexed inclusive page range.
            pages: Optional list of 1-indexed page numbers to process.
                   Takes precedence over page_range if both provided.
        """
        file_path = Path(filepath)
        if not file_path.exists():
            raise FileNotFoundError(filepath)

        if not self.api_key:
            raise RuntimeError(
                "Mistral OCR requires MISTRAL_API_KEY (missing)."
            )

        encoded = base64.b64encode(file_path.read_bytes()).decode("utf-8")
        payload: dict[str, Any] = {
            "model": self.model,
            "document": {
                "type": "document_url",
                "document_url": f"data:application/pdf;base64,{encoded}",
            },
            "include_image_base64": False,
            "table_format": "markdown",
        }

        # pages param: list of 1-indexed → convert to 0-indexed for API
        if pages:
            payload["pages"] = [max(0, p - 1) for p in pages]
        elif page_range:
            start, end = page_range
            payload["pages"] = list(range(max(0, start - 1), max(0, end)))

        response_payload = self._post_with_retry(payload)
        pages_data = response_payload.get("pages")
        if not isinstance(pages_data, list):
            keys = sorted(response_payload.keys()) if isinstance(response_payload, dict) else []
            raise ValueError(f"Mistral OCR response missing 'pages' list (keys={keys})")

        self.last_usage_info = response_payload.get("usage_info") or {}
        sections: list[dict[str, Any]] = []
        raw_text_parts: list[str] = []

        for idx, page in enumerate(pages_data):
            if not isinstance(page, dict):
                continue
            page_index = page.get("index", idx)
            markdown = (page.get("markdown") or "").strip()
            if not markdown:
                continue
            page_no = int(page_index) + 1
            sections.extend(self._markdown_to_sections(markdown, page_no))
            raw_text_parts.append(markdown)

        title = file_path.stem
        return {
            "title": title,
            "sections": sections,
            "raw_text": "\n\n".join(raw_text_parts),
            "page_count": len(pages_data),
            "usage_info": self.last_usage_info,
        }

    def _post_with_retry(self, payload: dict[str, Any]) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        total_attempts = self.max_retries + 1
        last_error: Optional[Exception] = None

        for attempt in range(total_attempts):
            try:
                response = httpx.post(
                    self.api_url,
                    json=payload,
                    headers=headers,
                    timeout=self.timeout,
                )
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, dict):
                    raise ValueError("Mistral OCR response is not a JSON object")
                return data
            except httpx.HTTPStatusError as exc:
                last_error = exc
                status_code = exc.response.status_code if exc.response else None
                if status_code == 401:
                    raise RuntimeError("Mistral OCR auth failed (401). Check MISTRAL_API_KEY.") from exc
                if status_code == 413:
                    raise RuntimeError("Mistral OCR rejected document size (413).") from exc
                can_retry = status_code in {408, 409, 425, 429, 500, 502, 503, 504}
                if attempt < self.max_retries and can_retry:
                    sleep_seconds = self.retry_backoff_seconds * (2 ** attempt)
                    logger.warning(
                        "Mistral OCR HTTP %s attempt %d/%d retrying in %.1fs",
                        status_code,
                        attempt + 1,
                        total_attempts,
                        sleep_seconds,
                    )
                    time.sleep(sleep_seconds)
                    continue
                text = exc.response.text[:200] if exc.response is not None else str(exc)
                raise RuntimeError(f"Mistral OCR HTTP error {status_code}: {text}") from exc
            except httpx.RequestError as exc:
                last_error = exc
                if attempt < self.max_retries:
                    sleep_seconds = self.retry_backoff_seconds * (2 ** attempt)
                    logger.warning(
                        "Mistral OCR request error attempt %d/%d retrying in %.1fs: %s",
                        attempt + 1,
                        total_attempts,
                        sleep_seconds,
                        exc,
                    )
                    time.sleep(sleep_seconds)
                    continue
                raise RuntimeError(f"Mistral OCR request failed: {exc}") from exc

        raise RuntimeError(f"Mistral OCR failed after retries: {last_error}")

    def _markdown_to_sections(self, markdown: str, page_no: int) -> list[dict[str, Any]]:
        """Convert a markdown page into section objects."""
        sections: list[dict[str, Any]] = []
        current_heading = f"Page {page_no}"
        current_level = 1
        current_lines: list[str] = []

        def flush() -> None:
            content = "\n".join(current_lines).strip()
            if not content:
                return
            sections.append(
                {
                    "content": content,
                    "heading": current_heading,
                    "page": page_no,
                    "level": current_level,
                    "tables": [],
                    "_zone": "main_content",
                }
            )

        for line in markdown.splitlines():
            heading_match = re.match(r"^(#{1,6})\s+(.*)$", line.strip())
            if heading_match:
                flush()
                current_lines = []
                hashes, heading_text = heading_match.groups()
                current_heading = heading_text.strip() or current_heading
                current_level = len(hashes)
                continue
            current_lines.append(line)

        flush()
        if not sections and markdown.strip():
            sections.append(
                {
                    "content": markdown.strip(),
                    "heading": f"Page {page_no}",
                    "page": page_no,
                    "level": 1,
                    "tables": [],
                    "_zone": "main_content",
                }
            )
        return sections
