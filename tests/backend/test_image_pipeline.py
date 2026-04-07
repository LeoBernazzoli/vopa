import fitz
from PIL import Image

from backend.services.image_pipeline import (
    _normalize_analysis_output,
    _normalize_visual_type,
    extract_pdf_images_canonical,
)


def _make_png(path, color):
    img = Image.new("RGB", (32, 32), color=color)
    img.save(path, format="PNG")


def test_extract_pdf_images_canonical_dedups_exact(tmp_path):
    image_path = tmp_path / "logo.png"
    _make_png(image_path, color=(200, 10, 10))

    pdf_path = tmp_path / "doc.pdf"
    doc = fitz.open()
    for _ in range(2):
        page = doc.new_page()
        page.insert_image(fitz.Rect(50, 50, 150, 150), filename=str(image_path))
    doc.save(str(pdf_path))
    doc.close()

    assets, total_pages = extract_pdf_images_canonical(pdf_path)
    assert total_pages == 2
    assert len(assets) == 1
    assert len(assets[0].occurrences) == 2
    assert assets[0].sha256
    assert assets[0].phash


def test_normalize_analysis_output_sanitizes_entities():
    raw = {
        "description_short": "diagramma flusso login",
        "description_detailed": "dettaglio",
        "ocr_text": "Username Password MFA",
        "visual_type": "workflow",
        "candidate_entities": ["Login", "login", "MFA", "", "   "],
        "confidence": "0.8",
        "warnings": "not-a-list",
    }
    out = _normalize_analysis_output(raw)
    assert out["description_short"] == "diagramma flusso login"
    assert out["visual_type"] == "diagram"
    assert out["candidate_entities"] == ["Login", "MFA"]
    assert out["confidence"] == 0.8
    assert out["warnings"] == []


def test_visual_type_normalization_to_canonical_enum():
    assert _normalize_visual_type("interfaccia_software") == "ui_screenshot"
    assert _normalize_visual_type("software_interface_screenshot") == "ui_screenshot"
    assert _normalize_visual_type("diagramma") == "diagram"
    assert _normalize_visual_type("grafico_a_barre") == "chart"
    assert _normalize_visual_type("tabella_dati") == "table"
    assert _normalize_visual_type("foto") == "photo"
    assert _normalize_visual_type("logo") == "other"
