"""Image extraction and vision analysis pipeline for V15.3."""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

import fitz
import httpx
from PIL import Image

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
CANONICAL_VISUAL_TYPES = {
    "diagram",
    "table",
    "chart",
    "photo",
    "ui_screenshot",
    "mixed",
    "other",
}


def extract_pdf_page_text_context(
    file_path: str | Path,
    *,
    max_chars_per_page: int = 2400,
    include_neighbors: bool = True,
) -> dict[int, str]:
    """Extract page-level text context from PDF to ground image interpretation."""
    pdf_path = Path(file_path)
    if pdf_path.suffix.lower() != ".pdf":
        return {}

    page_text: dict[int, str] = {}
    with fitz.open(pdf_path) as doc:
        for idx in range(doc.page_count):
            raw = doc.load_page(idx).get_text("text") or ""
            page_text[idx + 1] = _normalize_context_text(raw, max_chars=max_chars_per_page)

    if not include_neighbors:
        return page_text

    enriched: dict[int, str] = {}
    total = len(page_text)
    for page_no in range(1, total + 1):
        parts: list[str] = []
        if page_text.get(page_no):
            parts.append(page_text[page_no])
        if page_text.get(page_no - 1):
            parts.append(f"[PREVIOUS PAGE] {page_text[page_no - 1][:700]}")
        if page_text.get(page_no + 1):
            parts.append(f"[NEXT PAGE] {page_text[page_no + 1][:700]}")
        enriched[page_no] = _normalize_context_text(" ".join(parts), max_chars=max_chars_per_page)
    return enriched


@dataclass
class ExtractedImageOccurrence:
    page: int
    image_index: int
    xref: int
    bbox: list[float] | None = None
    chapter_id: str | None = None
    section_id: str | None = None
    heading: str | None = None


@dataclass
class CanonicalImageAsset:
    image_id: str
    sha256: str
    phash: str
    width: int
    height: int
    ext: str
    mime_type: str
    content_bytes: bytes
    occurrences: list[ExtractedImageOccurrence] = field(default_factory=list)
    decorative_candidate: bool = False


def _normalize_context_text(text: str, *, max_chars: int) -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    compact = " ".join(lines)
    compact = " ".join(compact.split())
    return compact[:max_chars]


def _compute_dhash_hex(image_bytes: bytes) -> str:
    img = Image.open(BytesIO(image_bytes)).convert("L").resize((9, 8))
    pixels = list(img.getdata())
    bits = []
    for row in range(8):
        row_offset = row * 9
        for col in range(8):
            left = pixels[row_offset + col]
            right = pixels[row_offset + col + 1]
            bits.append(1 if left > right else 0)

    value = 0
    for bit in bits:
        value = (value << 1) | bit
    return f"{value:016x}"


def _hamming_distance_hex(h1: str, h2: str) -> int:
    return (int(h1, 16) ^ int(h2, 16)).bit_count()


def extract_pdf_images_canonical(
    file_path: str | Path,
    *,
    near_duplicate_threshold: int = 3,
) -> tuple[list[CanonicalImageAsset], int]:
    """Extract and deduplicate embedded images from a digital PDF."""
    pdf_path = Path(file_path)
    if pdf_path.suffix.lower() != ".pdf":
        return [], 0

    canonical_assets: list[CanonicalImageAsset] = []
    by_sha: dict[str, CanonicalImageAsset] = {}

    with fitz.open(pdf_path) as doc:
        total_pages = doc.page_count
        for page_idx in range(total_pages):
            page = doc.load_page(page_idx)
            images = page.get_images(full=True)
            for image_index, img in enumerate(images):
                xref = img[0]
                pix = fitz.Pixmap(doc, xref)
                if pix.n > 4:
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                image_bytes = pix.tobytes("png")
                sha256 = hashlib.sha256(image_bytes).hexdigest()
                phash = _compute_dhash_hex(image_bytes)
                occurrence = ExtractedImageOccurrence(
                    page=page_idx + 1,
                    image_index=image_index,
                    xref=xref,
                    bbox=_extract_bbox(page, xref),
                )

                existing = by_sha.get(sha256)
                if existing is not None:
                    existing.occurrences.append(occurrence)
                    continue

                near_duplicate = None
                for candidate in canonical_assets:
                    if _hamming_distance_hex(phash, candidate.phash) <= near_duplicate_threshold:
                        near_duplicate = candidate
                        break

                if near_duplicate is not None:
                    near_duplicate.occurrences.append(occurrence)
                    by_sha[sha256] = near_duplicate
                    continue

                image_id = sha256[:16]
                created = CanonicalImageAsset(
                    image_id=image_id,
                    sha256=sha256,
                    phash=phash,
                    width=pix.width,
                    height=pix.height,
                    ext="png",
                    mime_type="image/png",
                    content_bytes=image_bytes,
                    occurrences=[occurrence],
                )
                canonical_assets.append(created)
                by_sha[sha256] = created

        _mark_decorative_candidates(canonical_assets, total_pages=total_pages)
        return canonical_assets, total_pages


def _extract_bbox(page: fitz.Page, xref: int) -> list[float] | None:
    try:
        rects = page.get_image_rects(xref)
        if not rects:
            return None
        r = rects[0]
        return [round(r.x0, 2), round(r.y0, 2), round(r.x1, 2), round(r.y1, 2)]
    except Exception:
        return None


def _mark_decorative_candidates(
    assets: list[CanonicalImageAsset],
    *,
    total_pages: int,
) -> None:
    if total_pages <= 0:
        return
    for asset in assets:
        page_set = {occ.page for occ in asset.occurrences}
        repeated = len(asset.occurrences) >= 3 and len(page_set) >= max(3, int(total_pages * 0.6))
        asset.decorative_candidate = repeated


async def analyze_image_with_openrouter(
    *,
    api_key: str,
    model: str,
    image_bytes: bytes,
    language: str,
    document_type: str,
    domain: str,
    sub_domain: str,
    page: int,
    chapter_id: str | None,
    section_id: str | None,
    heading: str | None,
    nearby_text_window: str | None,
    max_retries: int = 2,
) -> dict:
    """Analyze one image and return strict JSON-like structure."""
    image_b64 = base64.b64encode(image_bytes).decode("ascii")
    user_text = (
        "Analyze this educational document image.\n"
        "Return ONLY JSON with keys: "
        "description_short, description_detailed, ocr_text, visual_type, "
        "candidate_entities, confidence, warnings.\n\n"
        f"Language: {language}\n"
        f"DocumentType: {document_type}\n"
        f"Domain: {domain}\n"
        f"SubDomain: {sub_domain}\n"
        f"Page: {page}\n"
        f"ChapterID: {chapter_id or ''}\n"
        f"SectionID: {section_id or ''}\n"
        f"Heading: {heading or ''}\n"
        f"NearbyTextWindow: {(nearby_text_window or '')[:2000]}\n\n"
        "Requirements:\n"
        "- Extract OCR text if visible.\n"
        "- Ground the description on NearbyTextWindow when it is provided.\n"
        "- Prefer specific module/menu/function names from NearbyTextWindow over generic wording.\n"
        "- If the image shows UI/menu/form, reference the exact feature if context supports it.\n"
        "- Keep candidate_entities as short atomic names.\n"
        "- confidence must be in [0,1]."
    )
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are an image analyst for knowledge extraction. Output valid JSON only."
                ),
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_text},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{image_b64}"},
                    },
                ],
            },
        ],
        "temperature": 0.1,
        "max_tokens": 1500,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    last_error = ""
    for _ in range(max_retries + 1):
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{OPENROUTER_BASE_URL}/chat/completions",
                headers=headers,
                json=payload,
            )
        if resp.status_code >= 400:
            last_error = f"openrouter_http_{resp.status_code}"
            continue
        try:
            content = resp.json()["choices"][0]["message"]["content"]
        except Exception as exc:
            last_error = f"openrouter_parse_error:{exc}"
            continue

        parsed = _safe_json_parse(content)
        if parsed is not None:
            return _normalize_analysis_output(parsed)
        last_error = "invalid_json_output"

    return {
        "description_short": "",
        "description_detailed": "",
        "ocr_text": "",
        "visual_type": "other",
        "candidate_entities": [],
        "confidence": 0.0,
        "warnings": [last_error or "analysis_failed"],
    }


def _safe_json_parse(text: str) -> dict | None:
    data = text.strip()
    if data.startswith("```"):
        data = data.removeprefix("```json").removeprefix("```").strip()
        if data.endswith("```"):
            data = data[:-3].strip()
    try:
        return json.loads(data)
    except json.JSONDecodeError:
        start = data.find("{")
        end = data.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(data[start : end + 1])
            except json.JSONDecodeError:
                return None
        return None


def _normalize_analysis_output(data: dict) -> dict:
    entities = data.get("candidate_entities", [])
    if not isinstance(entities, list):
        entities = []

    clean_entities: list[str] = []
    seen: set[str] = set()
    for item in entities:
        val = str(item).strip()
        if not val:
            continue
        key = val.lower()
        if key in seen:
            continue
        seen.add(key)
        clean_entities.append(val[:120])

    warnings = data.get("warnings", [])
    if not isinstance(warnings, list):
        warnings = []

    try:
        confidence = float(data.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = max(0.0, min(1.0, confidence))

    return {
        "description_short": str(data.get("description_short", "")).strip(),
        "description_detailed": str(data.get("description_detailed", "")).strip(),
        "ocr_text": str(data.get("ocr_text", "")).strip(),
        "visual_type": _normalize_visual_type(str(data.get("visual_type", "other"))),
        "candidate_entities": clean_entities,
        "confidence": confidence,
        "warnings": [str(w).strip() for w in warnings if str(w).strip()],
    }


def _normalize_visual_type(raw: str) -> str:
    """Map heterogeneous model labels to a strict canonical enum."""
    value = (raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not value:
        return "other"
    if value in CANONICAL_VISUAL_TYPES:
        return value

    # Direct heuristics first.
    if any(
        k in value
        for k in (
            "screenshot",
            "interfaccia",
            "ui_",
            "software_interface",
            "menu",
            "dashboard",
            "widget",
        )
    ):
        return "ui_screenshot"
    if any(
        k in value for k in ("diagram", "diagramma", "workflow", "flowchart", "schema", "process")
    ):
        return "diagram"
    if any(k in value for k in ("chart", "grafico", "plot", "bar", "line", "pie", "istogram")):
        return "chart"
    if any(k in value for k in ("table", "tabella", "spreadsheet", "grid")):
        return "table"
    if any(k in value for k in ("photo", "foto", "fotografia", "immagine_reale", "real_world")):
        return "photo"
    if any(k in value for k in ("mixed", "misto", "composite")):
        return "mixed"

    # Explicitly collapse decorative/branding labels to other.
    if any(k in value for k in ("logo", "icon", "icona", "brand")):
        return "other"

    return "other"
