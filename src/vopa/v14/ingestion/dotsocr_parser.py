"""Document parser using dots.ocr VLM for layout detection + OCR.

Implements DocumentParserProtocol. Supports multiple backends:
- "replicate": Replicate API (dev/testing)
- "vllm": Remote vLLM server (production)
- "mock": For testing with pre-generated fixture JSON
"""

import logging
import os
import time
from pathlib import Path

import httpx

from vopa.v14.models.enums import ZoneType

logger = logging.getLogger(__name__)

# dots.ocr category -> ZoneType mapping
CATEGORY_ZONE_MAP = {
    "Text": ZoneType.MAIN_CONTENT,
    "List-item": ZoneType.MAIN_CONTENT,
    "Section-header": ZoneType.HEADING,
    "Title": ZoneType.HEADING,
    "Footnote": ZoneType.FOOTNOTE,
    "Caption": ZoneType.CAPTION,
    "Page-header": ZoneType.SKIP,
    "Page-footer": ZoneType.SKIP,
    "Table": ZoneType.TABLE,
    "Formula": ZoneType.FORMULA,
    "Picture": ZoneType.SKIP,
    "Other": ZoneType.MAIN_CONTENT,
    "Unknown": ZoneType.MAIN_CONTENT,
}


class DotsOCRParser:
    """Document parser using dots.ocr VLM for layout detection + OCR.

    Backends:
    - "replicate": Replicate API (dev/testing)
    - "vllm": Remote vLLM server (production)
    - "mock": For testing with pre-generated fixture JSON
    """

    def __init__(self, backend="replicate", **kwargs):
        self.backend = backend
        if backend == "mock":
            self._mock_data = kwargs.get("mock_data")
        self._backend_config = kwargs

    def parse(self, filepath: str, page_range: tuple[int, int] | None = None) -> dict:
        """Parse document. Returns DocumentParserProtocol-compatible dict.

        Each section has keys: content, heading, page, level, tables, _zone
        """
        if self.backend == "mock":
            pages_data = self._mock_data
        else:
            pages_data = self._call_backend(filepath, page_range)

        return self._process_pages(pages_data, filepath)

    def _call_backend(self, filepath, page_range):
        """Call the actual dots.ocr backend. Raises if backend not available."""
        if self.backend in {"replicate", "vllm", "http"}:
            return self._call_http_backend(filepath, page_range)

        raise NotImplementedError(
            f"Unsupported backend '{self.backend}'. Use one of: mock, replicate, vllm, http."
        )

    def _call_http_backend(self, filepath, page_range):
        """Call an external dots.ocr service exposing POST /parse.

        Contract:
        - Request (multipart/form-data):
          - file: uploaded document
          - backend: replicate|vllm|http
          - page_start/page_end (optional, 1-indexed inclusive)
        - Response JSON:
          - list[page] OR {"pages": list[page]} OR {"result": {"pages": list[page]}}
        """
        api_url = (
            self._backend_config.get("api_url")
            or os.getenv("DOTSOCR_API_URL")
            or "http://localhost:18000"
        )
        timeout = float(self._backend_config.get("timeout") or os.getenv("DOTSOCR_TIMEOUT", "300"))
        max_retries = int(
            self._backend_config.get("max_retries") or os.getenv("DOTSOCR_MAX_RETRIES", "2")
        )
        retry_backoff_seconds = float(
            self._backend_config.get("retry_backoff_seconds")
            or os.getenv("DOTSOCR_RETRY_BACKOFF_SECONDS", "1.0")
        )
        endpoint = api_url.rstrip("/")
        if not endpoint.endswith("/parse"):
            endpoint = f"{endpoint}/parse"

        data = {"backend": self.backend}
        if page_range:
            data["page_start"] = str(page_range[0])
            data["page_end"] = str(page_range[1])

        token = self._backend_config.get("api_token") or os.getenv("DOTSOCR_API_TOKEN")
        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        file_path = Path(filepath)
        if not file_path.exists():
            raise FileNotFoundError(filepath)

        last_error = None
        total_attempts = max_retries + 1
        for attempt in range(total_attempts):
            try:
                with open(file_path, "rb") as f:
                    files = {"file": (file_path.name, f, "application/octet-stream")}
                    response = httpx.post(
                        endpoint,
                        data=data,
                        files=files,
                        headers=headers,
                        timeout=timeout,
                    )
                response.raise_for_status()
                payload = response.json()
                pages_data = self._extract_pages_payload(payload)
                if not isinstance(pages_data, list):
                    payload_type = type(payload).__name__
                    payload_keys = sorted(payload.keys()) if isinstance(payload, dict) else []
                    raise ValueError(
                        "dots.ocr response missing valid pages list "
                        f"(type={payload_type}, keys={payload_keys})"
                    )
                return pages_data
            except httpx.HTTPStatusError as exc:
                last_error = exc
                status_code = exc.response.status_code if exc.response else None
                can_retry = status_code in {408, 409, 425, 429, 500, 502, 503, 504}
                if attempt < max_retries and can_retry:
                    sleep_seconds = retry_backoff_seconds * (2**attempt)
                    logger.warning(
                        "dots.ocr HTTP %s on attempt %d/%d, retrying in %.1fs",
                        status_code,
                        attempt + 1,
                        total_attempts,
                        sleep_seconds,
                    )
                    time.sleep(sleep_seconds)
                    continue
                raise RuntimeError(
                    f"dots.ocr HTTP error {status_code} at {endpoint}: "
                    f"{exc.response.text[:200] if exc.response is not None else str(exc)}"
                ) from exc
            except httpx.RequestError as exc:
                last_error = exc
                if attempt < max_retries:
                    sleep_seconds = retry_backoff_seconds * (2**attempt)
                    logger.warning(
                        "dots.ocr request error on attempt %d/%d, retrying in %.1fs: %s",
                        attempt + 1,
                        total_attempts,
                        sleep_seconds,
                        exc,
                    )
                    time.sleep(sleep_seconds)
                    continue
                raise RuntimeError(f"dots.ocr request failed at {endpoint}: {exc}") from exc

        raise RuntimeError(f"dots.ocr call failed at {endpoint}: {last_error}")

    @staticmethod
    def _extract_pages_payload(payload):
        """Extract pages list from common response shapes."""
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            if isinstance(payload.get("pages"), list):
                return payload["pages"]
            result = payload.get("result")
            if isinstance(result, dict) and isinstance(result.get("pages"), list):
                return result["pages"]
            data = payload.get("data")
            if isinstance(data, dict) and isinstance(data.get("pages"), list):
                return data["pages"]
        return None

    def _process_pages(self, pages_data: list[dict], filepath: str) -> dict:
        """Process dots.ocr output into DocumentParserProtocol format."""
        sections = []
        raw_text_parts = []
        current_heading = ""
        current_content_cells = []

        for page in pages_data:
            page_no = page.get("page_no", 0) + 1  # 1-indexed
            cells = page.get("cells", [])

            for cell in cells:
                category = cell.get("category", "Unknown")
                text = cell.get("text", "").strip()
                zone = CATEGORY_ZONE_MAP.get(category, ZoneType.MAIN_CONTENT)

                if not text:
                    continue

                if zone == ZoneType.SKIP:
                    continue

                if zone == ZoneType.HEADING:
                    # Flush current content cells as a section
                    if current_content_cells:
                        content = "\n".join(current_content_cells)
                        sections.append(
                            {
                                "content": content,
                                "heading": current_heading,
                                "page": page_no,
                                "level": 1,
                                "tables": [],
                                "_zone": ZoneType.MAIN_CONTENT.value,
                            }
                        )
                        raw_text_parts.append(content)
                        current_content_cells = []
                    current_heading = text
                    continue

                if zone == ZoneType.MAIN_CONTENT:
                    current_content_cells.append(text)
                elif zone == ZoneType.TABLE:
                    # Tables get their own section
                    if current_content_cells:
                        content = "\n".join(current_content_cells)
                        sections.append(
                            {
                                "content": content,
                                "heading": current_heading,
                                "page": page_no,
                                "level": 1,
                                "tables": [],
                                "_zone": ZoneType.MAIN_CONTENT.value,
                            }
                        )
                        raw_text_parts.append(content)
                        current_content_cells = []
                    sections.append(
                        {
                            "content": text,
                            "heading": current_heading,
                            "page": page_no,
                            "level": 1,
                            "tables": [text],
                            "_zone": ZoneType.TABLE.value,
                        }
                    )
                elif zone in (ZoneType.FOOTNOTE, ZoneType.CAPTION, ZoneType.FORMULA):
                    # These get their own small sections with zone metadata
                    sections.append(
                        {
                            "content": text,
                            "heading": current_heading,
                            "page": page_no,
                            "level": 1,
                            "tables": [],
                            "_zone": zone.value,
                        }
                    )

        # Flush remaining content
        if current_content_cells:
            content = "\n".join(current_content_cells)
            sections.append(
                {
                    "content": content,
                    "heading": current_heading,
                    "page": len(pages_data),
                    "level": 1,
                    "tables": [],
                    "_zone": ZoneType.MAIN_CONTENT.value,
                }
            )
            raw_text_parts.append(content)

        raw_text = "\n\n".join(raw_text_parts)
        title = ""
        # Find title from first Title cell
        for page in pages_data:
            for cell in page.get("cells", []):
                if cell.get("category") == "Title":
                    title = cell.get("text", "").strip()
                    break
            if title:
                break

        if not title:
            title = filepath.split("/")[-1] if "/" in filepath else filepath

        return {
            "title": title,
            "sections": sections,
            "raw_text": raw_text,
            "page_count": len(pages_data),
        }
