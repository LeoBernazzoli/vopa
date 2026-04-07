"""Adaptive PDF parser — PyMuPDF first, OCR fallback for scanned pages.

Strategy:
1. PyMuPDF extracts text per page
2. Pages with < min_text_threshold chars are classified as scanned
3. Scanned pages are processed via dots.ocr (local MLX or remote)
4. If OCR is unavailable, graceful degradation (warning, no crash)

Supports mixed PDFs: digital pages via PyMuPDF, scanned pages via OCR.
"""

import logging
import os
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

logger = logging.getLogger(__name__)


@dataclass
class PageInfo:
    """Per-page parsing metadata."""

    page_num: int = 0
    method: str = "pymupdf"  # "pymupdf", "ocr", or "scanned_unresolved"
    chars_extracted: int = 0


@dataclass
class ParseReport:
    """Report of adaptive parsing results."""

    total_pages: int = 0
    text_pages: int = 0
    scanned_pages: int = 0
    ocr_pages_attempted: int = 0
    ocr_pages_succeeded: int = 0
    ocr_pages_failed: int = 0
    ocr_cost_estimate: float = 0.0
    ocr_usage_info: dict[str, Any] = field(default_factory=dict)
    ocr_available: bool = False
    ocr_backend_used: str = ""
    time_seconds: float = 0.0
    per_page: list[PageInfo] = field(default_factory=list)


class AdaptiveParser:
    """Adaptive PDF parser: PyMuPDF + OCR fallback.

    Args:
        min_text_threshold: Minimum chars for a page to be considered text (not scanned).
        ocr_backend: OCR backend to use ("local" for MLX, "mock" for testing).
    """

    def __init__(
        self,
        min_text_threshold: int = 50,
        ocr_backend: str = "local",
    ) -> None:
        self.min_text_threshold = min_text_threshold
        self.ocr_backend = ocr_backend
        self._report: Optional[ParseReport] = None
        self._last_ocr_usage_info: dict[str, Any] = {}

    @property
    def report(self) -> Optional[ParseReport]:
        """Access the last parsing report."""
        return self._report

    def parse(
        self,
        filepath: str,
        page_range: Optional[tuple[int, int]] = None,
    ) -> dict[str, Any]:
        """Parse a PDF document adaptively.

        Args:
            filepath: Path to PDF file.
            page_range: Optional (start, end) 1-indexed page range.

        Returns:
            DocumentParserProtocol-compatible dict with sections, raw_text, etc.
        """
        t0 = time.time()

        # Non-PDF inputs: delegate to Docling parser so the "pymupdf/adaptive"
        # alias remains safe for mixed uploads (txt/md/docx/...).
        ext = os.path.splitext(filepath)[1].lower()
        if ext and ext != ".pdf":
            from vopa.v14.ingestion.docling_parser import DoclingParser

            logger.info(
                "AdaptiveParser received non-PDF %s, delegating to DoclingParser",
                ext,
            )
            return DoclingParser().parse(filepath)

        # Step 1: Extract text per page via PyMuPDF
        page_texts = self._extract_pymupdf(filepath, page_range)

        # Step 2: Classify pages
        text_pages, scanned_pages = self._classify_pages(page_texts)

        # Step 3: OCR scanned pages
        ocr_available = False
        ocr_backend_used = ""
        ocr_success_pages: set[int] = set()
        if scanned_pages:
            self._last_ocr_usage_info = {}
            ocr_texts = self._ocr_pages(filepath, scanned_pages)
            if ocr_texts:
                ocr_available = True
                ocr_backend_used = self.ocr_backend
                ocr_success_pages = set(ocr_texts.keys())
                # Merge OCR results into page_texts
                for page_num, text in ocr_texts.items():
                    page_texts[page_num] = text

        # Step 4: Build sections
        sections = self._build_sections(page_texts)
        raw_text = "\n\n".join(
            page_texts[p] for p in sorted(page_texts.keys())
            if page_texts[p].strip()
        )

        # Build report
        elapsed = time.time() - t0
        per_page = []
        for page_num in sorted(page_texts.keys()):
            if page_num in ocr_success_pages:
                method = "ocr"
            elif page_num in scanned_pages:
                method = "scanned_unresolved"
            else:
                method = "pymupdf"
            per_page.append(PageInfo(
                page_num=page_num,
                method=method,
                chars_extracted=len(page_texts[page_num]),
            ))

        self._report = ParseReport(
            total_pages=len(page_texts),
            text_pages=len(text_pages),
            scanned_pages=len(scanned_pages),
            ocr_pages_attempted=len(scanned_pages),
            ocr_pages_succeeded=len(ocr_success_pages),
            ocr_pages_failed=max(0, len(scanned_pages) - len(ocr_success_pages)),
            ocr_cost_estimate=round(len(ocr_success_pages) * 0.002, 6),
            ocr_usage_info=dict(self._last_ocr_usage_info),
            ocr_available=ocr_available,
            ocr_backend_used=ocr_backend_used,
            time_seconds=elapsed,
            per_page=per_page,
        )

        # PDF safety fallback: if PyMuPDF/OCR produced no text, try DoclingParser.
        # Skip this in mock OCR mode to keep deterministic test behavior.
        if not raw_text.strip() and self.ocr_backend != "mock":
            from vopa.v14.ingestion.docling_parser import DoclingParser

            logger.warning(
                "AdaptiveParser extracted empty text for %s, falling back to DoclingParser",
                filepath,
            )
            fallback = DoclingParser().parse(filepath)
            if isinstance(fallback, dict):
                fallback.setdefault("parse_report", asdict(self._report))
            if (fallback.get("raw_text") or "").strip():
                return fallback

        title = os.path.splitext(os.path.basename(filepath))[0]

        return {
            "title": title,
            "sections": sections,
            "raw_text": raw_text,
            "page_count": len(page_texts),
            "parse_report": asdict(self._report),
        }

    def _extract_pymupdf(
        self, filepath: str, page_range: Optional[tuple[int, int]] = None
    ) -> dict[int, str]:
        """Extract text per page via PyMuPDF (fitz).

        Returns dict page_number (1-indexed) → text.
        """
        try:
            import fitz  # PyMuPDF
        except ImportError:
            logger.warning("PyMuPDF (fitz) not installed, returning empty")
            return {}

        result: dict[int, str] = {}
        try:
            doc = fitz.open(filepath)
            total = len(doc)

            start = (page_range[0] - 1) if page_range else 0
            end = page_range[1] if page_range else total

            for i in range(start, min(end, total)):
                page = doc[i]
                text = self._extract_page_text(page)
                result[i + 1] = text  # 1-indexed

            doc.close()
        except Exception as e:
            logger.warning(f"PyMuPDF failed for {filepath}: {e}")

        return result

    def _extract_page_text(self, page: Any) -> str:
        """Extract page text with fallback strategies.

        Primary: `get_text("text", sort=True)`.
        Fallback: if text is very short, try block-level extraction and keep
        the richer result.
        """
        text_primary = ""
        try:
            text_primary = page.get_text("text", sort=True) or ""
        except Exception:
            try:
                text_primary = page.get_text() or ""
            except Exception:
                text_primary = ""

        # If primary extraction is healthy, keep it.
        if len(text_primary.strip()) >= self.min_text_threshold:
            return text_primary

        # Fallback: aggregate text blocks (often better on complex layouts).
        text_blocks = ""
        try:
            blocks = page.get_text("blocks", sort=True) or []
            parts: list[str] = []
            for block in blocks:
                # PyMuPDF block tuple: (x0, y0, x1, y1, text, block_no, block_type, ...)
                if isinstance(block, (list, tuple)) and len(block) >= 5:
                    btext = str(block[4] or "").strip()
                    if btext:
                        parts.append(btext)
            if parts:
                text_blocks = "\n".join(parts)
        except Exception:
            text_blocks = ""

        if len(text_blocks.strip()) > len(text_primary.strip()):
            return text_blocks
        return text_primary

    def _classify_pages(
        self, page_texts: dict[int, str]
    ) -> tuple[list[int], list[int]]:
        """Classify pages as text or scanned.

        Returns (text_pages, scanned_pages) as lists of page numbers.
        """
        text_pages: list[int] = []
        scanned_pages: list[int] = []

        for page_num, text in page_texts.items():
            if len(text.strip()) < self.min_text_threshold:
                scanned_pages.append(page_num)
            else:
                text_pages.append(page_num)

        if scanned_pages:
            logger.info(
                f"Classified {len(text_pages)} text pages, "
                f"{len(scanned_pages)} scanned pages"
            )

        return text_pages, scanned_pages

    def _ocr_pages(
        self, filepath: str, pages: list[int]
    ) -> dict[int, str]:
        """OCR scanned pages. Returns page_number → text.

        Tries local MLX backend first. If unavailable, logs warning and
        returns empty dict (graceful degradation).
        """
        if self.ocr_backend == "mock":
            # For testing: return empty strings
            return {p: "" for p in pages}

        if self.ocr_backend == "local":
            result = self._ocr_mlx(filepath, pages)
            if result is not None:
                return result
            # local backend not available: try configured remote fallbacks.
            fallback = self._ocr_remote_fallback(filepath, pages)
            if fallback:
                return fallback
            logger.warning(
                "Local OCR backend unavailable (mlx/model missing). "
                f"{len(pages)} scanned pages unresolved."
            )
            return {}

        if self.ocr_backend in {"replicate", "vllm", "http"}:
            return self._ocr_via_dotsocr(filepath, pages)
        if self.ocr_backend == "mistral":
            return self._ocr_mistral(filepath, pages)

        # Graceful degradation
        logger.warning(
            f"OCR not available (backend={self.ocr_backend}). "
            f"{len(pages)} scanned pages will have empty text."
        )
        return {}

    def _ocr_remote_fallback(self, filepath: str, pages: list[int]) -> dict[int, str]:
        """Try remote OCR fallback when local OCR is unavailable.

        Order:
        1) Mistral OCR if `MISTRAL_API_KEY` exists
        2) dots.ocr HTTP backend if `DOTSOCR_API_URL` exists
        """
        mistral_key = os.getenv("MISTRAL_API_KEY", "").strip()
        if mistral_key:
            try:
                logger.info("Falling back to Mistral OCR for %d scanned pages", len(pages))
                return self._ocr_mistral(filepath, pages)
            except Exception as e:
                logger.warning("Mistral OCR fallback failed: %s", e)

        dotsocr_url = os.getenv("DOTSOCR_API_URL", "").strip()
        if dotsocr_url:
            try:
                # Use HTTP backend explicitly for fallback path.
                original_backend = self.ocr_backend
                self.ocr_backend = "http"
                logger.info("Falling back to dots.ocr HTTP for %d scanned pages", len(pages))
                return self._ocr_via_dotsocr(filepath, pages)
            except Exception as e:
                logger.warning("dots.ocr fallback failed: %s", e)
            finally:
                self.ocr_backend = original_backend

        return {}

    def _ocr_via_dotsocr(
        self, filepath: str, pages: list[int]
    ) -> dict[int, str]:
        """OCR scanned pages via dots.ocr service backend.

        Returns page_number -> extracted text.
        """
        from vopa.v14.ingestion.dotsocr_parser import DotsOCRParser

        parser = DotsOCRParser(
            backend=self.ocr_backend,
            api_url=os.getenv("DOTSOCR_API_URL"),
            api_token=os.getenv("DOTSOCR_API_TOKEN"),
            timeout=float(os.getenv("DOTSOCR_TIMEOUT", "300")),
        )

        results: dict[int, str] = {}
        for page_num in pages:
            try:
                parsed = parser.parse(filepath, page_range=(page_num, page_num))
                text = (parsed.get("raw_text") or "").strip()
                if not text:
                    text = "\n".join(
                        s.get("content", "").strip()
                        for s in parsed.get("sections", [])
                        if s.get("content", "").strip()
                    )
                # Consider successful OCR call as a resolved page, even if text is empty.
                results[page_num] = text
            except Exception as e:
                logger.warning("OCR failed for page %s via %s: %s", page_num, self.ocr_backend, e)
        return results

    def _ocr_mistral(
        self, filepath: str, pages: list[int]
    ) -> dict[int, str]:
        """OCR scanned pages via Mistral OCR API backend.

        Makes a single API call for all scanned pages (efficient: one upload).
        """
        from vopa.v14.ingestion.mistral_ocr_parser import MistralOCRParser

        api_key = os.getenv("MISTRAL_API_KEY")
        if not api_key:
            logger.warning("MISTRAL_API_KEY missing; mistral OCR backend unavailable.")
            return {}

        parser = MistralOCRParser(api_key=api_key)
        results: dict[int, str] = {}

        try:
            # Single API call with all scanned pages (1-indexed)
            parsed = parser.parse(filepath, pages=pages)
            usage_info = parsed.get("usage_info") or {}
            self._last_ocr_usage_info = {
                "pages_processed": int(usage_info.get("pages_processed", 0) or 0),
                "doc_size_bytes": int(usage_info.get("doc_size_bytes", 0) or 0),
            }

            # Map sections back to page numbers
            for section in parsed.get("sections", []):
                page_num = section.get("page", 0)
                content = section.get("content", "").strip()
                if page_num and content:
                    if page_num in results:
                        results[page_num] += "\n" + content
                    else:
                        results[page_num] = content

            # Ensure all requested pages have an entry (even if empty)
            for p in pages:
                if p not in results:
                    results[p] = ""

        except Exception as e:
            logger.warning("Mistral OCR failed for %d pages: %s", len(pages), e)
            self._last_ocr_usage_info = {"pages_processed": 0, "doc_size_bytes": 0}

        return results

    def _ocr_mlx(
        self, filepath: str, pages: list[int]
    ) -> Optional[dict[int, str]]:
        """OCR via MLX (Apple Silicon) with dots.ocr 4-bit quantized model.

        Returns None if MLX is not available.
        """
        try:
            import mlx  # noqa: F401
        except ImportError:
            logger.info("MLX not installed, OCR via MLX unavailable")
            return None

        # MLX-based OCR would go here — requires dots.ocr weights
        # For now, return None to trigger graceful degradation
        logger.info("MLX available but dots.ocr model not loaded")
        return None

    def _build_sections(
        self, page_texts: dict[int, str]
    ) -> list[dict[str, Any]]:
        """Build sections from page texts."""
        sections: list[dict[str, Any]] = []

        for page_num in sorted(page_texts.keys()):
            text = page_texts[page_num].strip()
            if not text:
                continue

            sections.append({
                "content": text,
                "heading": f"Page {page_num}",
                "page": page_num,
            })

        return sections
