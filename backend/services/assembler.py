"""Export Assembler — deterministic rendering of materials to multiple formats.

Zero LLM calls. Pure rendering from Markdown content stored in material_modules.

Supported formats:
  - SCORM 1.2 / 2004 → zip with imsmanifest.xml + HTML5 pages
  - PDF → Markdown → HTML → PDF via weasyprint
  - PPTX → Markdown → PowerPoint via python-pptx
  - DOCX → Markdown → Word via python-docx
  - HTML5 → standalone HTML with embedded CSS

Process:
  1. Read all material_modules ordered by order_index
  2. Convert Markdown → HTML (shared step)
  3. Apply layout preset styling
  4. Render to target format
  5. Upload to MinIO (vopa-exports bucket)
  6. Create/update Export record in DB
  7. Return presigned download URL
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import re
import tempfile
import uuid
import zipfile
from datetime import UTC, datetime
from html import unescape
from xml.etree.ElementTree import Element, SubElement, tostring

import markdown
from miniopy_async import Minio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.models.export import Export
from backend.models.material import Material, MaterialModule
from backend.services.editor_projection_merge import overlay_ops_require_projection_render
from backend.services.editorial_package_adapter import (
    ModuleEditorialFallback,
    build_transient_editorial_package,
)
from backend.services.material_canonical_store import get_material_canonical_state
from backend.services.visual_asset_resolver import (
    InMemoryVisualAssetResolver,
    resolve_visual_asset_refs,
)

logger = logging.getLogger(__name__)

PUBLIC_RUNTIME_DEFAULT_EXPORT_FORMAT = "pdf"
PUBLIC_RUNTIME_EXPORT_FORMATS = (
    "pdf",
    "pptx",
    "docx",
    "html5",
    "scorm12",
    "scorm2004",
)


# ---------------------------------------------------------------------------
# Layout presets
# ---------------------------------------------------------------------------

LAYOUT_PRESETS: dict[str, dict] = {
    "editorial": {
        "name": "editorial",
        "fonts": {
            "body": "Inter, system-ui, sans-serif",
            "editorial": "Newsreader, Georgia, serif",
            "monospace": "JetBrains Mono, monospace",
        },
        "colors": {
            "canvas_base": "#F5F5F3",
            "canvas_panel": "#FFFFFF",
            "canvas_border": "#EAE9E5",
            "ink_900": "#111111",
            "ink_600": "#666666",
            "ink_400": "#A1A1A1",
            "ink_200": "#E5E5E5",
        },
        "spacing": {
            "content_max_width": "640px",
            "page_margin": "2.5cm",
        },
    },
    "modern": {
        "name": "modern",
        "fonts": {
            "body": "Inter, system-ui, sans-serif",
            "editorial": "Inter, system-ui, sans-serif",
            "monospace": "JetBrains Mono, monospace",
        },
        "colors": {
            "canvas_base": "#F5F5F3",
            "canvas_panel": "#FFFFFF",
            "canvas_border": "#EAE9E5",
            "ink_900": "#111111",
            "ink_600": "#666666",
            "ink_400": "#A1A1A1",
            "ink_200": "#E5E5E5",
        },
        "spacing": {
            "content_max_width": "720px",
            "page_margin": "2cm",
        },
    },
    "minimal": {
        "name": "minimal",
        "fonts": {
            "body": "Inter, system-ui, sans-serif",
            "editorial": "system-ui, sans-serif",
            "monospace": "monospace",
        },
        "colors": {
            "canvas_base": "#F5F5F3",
            "canvas_panel": "#FFFFFF",
            "canvas_border": "#EAE9E5",
            "ink_900": "#111111",
            "ink_600": "#666666",
            "ink_400": "#A1A1A1",
            "ink_200": "#E5E5E5",
        },
        "spacing": {
            "content_max_width": "600px",
            "page_margin": "2cm",
        },
    },
}


def _get_preset(name: str) -> dict:
    return LAYOUT_PRESETS.get(name, LAYOUT_PRESETS["editorial"])


def get_public_default_export_format() -> str:
    return PUBLIC_RUNTIME_DEFAULT_EXPORT_FORMAT


def get_public_export_formats() -> tuple[str, ...]:
    return PUBLIC_RUNTIME_EXPORT_FORMATS


GOOGLE_FONTS_LINK = '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=Newsreader:ital,opsz,wght@0,6..72,300;0,6..72,400;1,6..72,300;1,6..72,400;1,6..72,500&family=JetBrains+Mono:wght@400&display=swap">'


# ---------------------------------------------------------------------------
# Markdown → HTML conversion
# ---------------------------------------------------------------------------


def _md_to_html(content_md: str) -> str:
    """Convert Markdown to HTML with common extensions."""
    return markdown.markdown(
        content_md,
        extensions=["extra", "codehilite", "toc", "tables", "sane_lists"],
    )


def _build_css(preset: dict, brand: dict | None = None) -> str:
    """Build CSS matching the platform's MarkdownContent component design.

    Replicates the Peak Premium design system used in the frontend:
    - Inter for body text, Newsreader for editorial accents
    - Compact heading sizes (16px/15px/14px), semibold weight
    - Thin 2px left border blockquotes in ink-900
    - Clean decimal/disc lists with outside positioning
    - Subtle inline code with background + border

    If brand settings include accent_color, it's used for blockquote borders
    and module title decorations.
    """
    fonts = preset["fonts"]
    colors = dict(preset["colors"])  # copy so we don't mutate the preset
    spacing = preset["spacing"]

    # Apply brand accent color if provided
    brand = brand or {}
    accent = brand.get("accent_color")
    if accent:
        colors["accent"] = accent
    else:
        colors["accent"] = colors["ink_900"]

    return f"""
    @page {{
        size: A4;
        margin: {spacing["page_margin"]};
    }}

    * {{ box-sizing: border-box; }}

    body {{
        font-family: {fonts["body"]};
        color: {colors["ink_900"]};
        background: {colors["canvas_panel"]};
        line-height: 1.6;
        font-size: 15px;
        max-width: {spacing["content_max_width"]};
        margin: 0 auto;
        padding: 2rem;
        -webkit-font-smoothing: antialiased;
        letter-spacing: -0.01em;
    }}

    /* -- Headings: compact, semibold, matching MarkdownContent -- */
    h1, h2, h3, h4, h5 {{
        font-family: {fonts["body"]};
        color: {colors["ink_900"]};
        font-weight: 600;
        line-height: 1.3;
    }}
    h1 {{ font-size: 20px; margin: 24px 0 12px; }}
    h2 {{ font-size: 16px; margin: 16px 0 8px; }}
    h3 {{ font-size: 15px; margin: 12px 0 6px; }}
    h4 {{ font-size: 14px; margin: 8px 0 4px; }}

    /* -- Paragraphs: tight spacing -- */
    p {{ margin: 6px 0; }}

    /* -- Bold: semibold ink-900 -- */
    strong {{ font-weight: 600; color: {colors["ink_900"]}; }}

    /* -- Blockquotes: thin 2px left border, accent -- */
    blockquote {{
        border-left: 2px solid {colors["accent"]};
        padding-left: 16px;
        margin: 12px 0;
        color: {colors["ink_600"]};
        font-style: italic;
    }}
    blockquote p {{ margin: 4px 0; }}

    /* -- Lists: decimal/disc, outside positioning -- */
    ol {{ list-style-type: decimal; list-style-position: outside; padding-left: 20px; margin: 8px 0; }}
    ul {{ list-style-type: disc; list-style-position: outside; padding-left: 20px; margin: 8px 0; }}
    li {{ margin: 4px 0; }}
    li > ul, li > ol {{ margin: 2px 0; }}

    /* -- Inline code: subtle bg + border -- */
    code {{
        font-family: {fonts["monospace"]};
        font-size: 13px;
        background: {colors["canvas_base"]};
        border: 1px solid {colors["canvas_border"]};
        border-radius: 4px;
        padding: 2px 6px;
    }}
    pre {{
        background: {colors["canvas_base"]};
        border: 1px solid {colors["canvas_border"]};
        border-radius: 6px;
        padding: 12px 16px;
        overflow-x: auto;
        margin: 8px 0;
    }}
    pre code {{ background: none; border: none; padding: 0; border-radius: 0; }}

    /* -- Tables -- */
    table {{
        border-collapse: collapse;
        width: 100%;
        margin: 12px 0;
        font-size: 14px;
    }}
    th, td {{
        border: 1px solid {colors["canvas_border"]};
        padding: 8px 12px;
        text-align: left;
    }}
    th {{ background: {colors["canvas_base"]}; font-weight: 600; }}

    /* -- Horizontal rules -- */
    hr {{
        border: none;
        border-top: 1px solid {colors["canvas_border"]};
        margin: 20px 0;
    }}

    /* -- Module headers -- */
    .module-section {{
        page-break-before: always;
        padding-top: 16px;
    }}
    .module-section:first-child {{ page-break-before: avoid; }}
    .module-title {{
        font-family: {fonts["editorial"]};
        font-size: 24px;
        font-weight: 400;
        color: {colors["ink_900"]};
        margin: 0 0 4px;
        line-height: 1.3;
    }}
    .module-subtitle {{
        font-size: 13px;
        color: {colors["ink_400"]};
        margin: 0 0 20px;
        letter-spacing: 0.02em;
        text-transform: uppercase;
    }}
    .module-divider {{
        border: none;
        border-top: 2px solid {colors["accent"]};
        margin: 0 0 24px;
        max-width: 60px;
    }}

    /* -- Cover page -- */
    .cover-page {{
        text-align: center;
        padding: 80px 40px 60px;
        page-break-after: always;
    }}
    .cover-page .cover-title {{
        font-family: {fonts["editorial"]};
        font-size: 32px;
        font-weight: 400;
        color: {colors["ink_900"]};
        margin: 0 0 12px;
        line-height: 1.2;
    }}
    .cover-page .cover-subtitle {{
        font-family: {fonts["body"]};
        color: {colors["ink_600"]};
        font-size: 16px;
        margin: 0 0 40px;
        line-height: 1.5;
    }}
    .cover-page .cover-meta {{
        font-size: 12px;
        color: {colors["ink_400"]};
        letter-spacing: 0.05em;
        text-transform: uppercase;
    }}
    .cover-page .cover-accent-bar {{
        display: inline-block;
        width: 40px;
        height: 3px;
        background: {colors["accent"]};
        margin: 0 auto 24px;
    }}

    /* -- Footer -- */
    .page-footer {{
        text-align: center;
        font-size: 11px;
        color: {colors["ink_400"]};
        padding-top: 24px;
        margin-top: 40px;
        border-top: 1px solid {colors["canvas_border"]};
    }}
    """


# ---------------------------------------------------------------------------
# Full HTML document builder
# ---------------------------------------------------------------------------


def _build_full_html(
    material: Material,
    modules: list[MaterialModule],
    preset: dict,
    include_cover: bool = True,
) -> str:
    """Build a complete HTML document from material modules."""
    brand = material.brand_settings or {}
    css = _build_css(preset, brand)
    parts: list[str] = []

    if include_cover:
        logo_html = ""
        if brand.get("logo_url"):
            logo_html = f'<img src="{_escape(brand["logo_url"])}" alt="Logo" style="max-height: 60px; max-width: 200px; margin-bottom: 24px;">'
        org_html = ""
        if brand.get("org_name"):
            org_html = f'<div class="cover-meta" style="margin-bottom: 24px;">{_escape(brand["org_name"])}</div>'

        parts.append(f"""
        <div class="cover-page">
            {logo_html}
            {org_html}
            <div class="cover-accent-bar"></div>
            <div class="cover-title">{_escape(material.title or "Untitled Material")}</div>
            <div class="cover-subtitle">{_escape(material.description or "")}</div>
            <div class="cover-meta">
                {_escape(material.material_type or "course").upper()} &bull; {len(modules)} moduli
            </div>
        </div>
        """)

    for module in modules:
        if module.content_json:
            from backend.services.document_converter import document_json_to_html

            content_html = document_json_to_html(module.content_json)
        elif module.content_html:
            content_html = module.content_html
        else:
            content_html = _md_to_html(module.content_md or "")
        quiz_html = _build_quiz_static_html(module.assessment, preset)
        parts.append(f"""
        <div class="module-section" id="module-{module.order_index}">
            <p class="module-subtitle">Modulo {module.order_index + 1}</p>
            <h1 class="module-title">{_escape(module.title)}</h1>
            <hr class="module-divider">
            {content_html}
            {quiz_html}
        </div>
        """)

    # Footer with brand org_name and footer_text
    footer_parts: list[str] = []
    if brand.get("org_name"):
        footer_parts.append(_escape(brand["org_name"]))
    if brand.get("footer_text"):
        footer_parts.append(_escape(brand["footer_text"]))
    footer_html = ""
    if footer_parts:
        footer_html = f'<div class="page-footer">{" &mdash; ".join(footer_parts)}</div>'

    body = "\n".join(parts)

    return f"""<!DOCTYPE html>
<html lang="it">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{_escape(material.title or "VOPA Export")}</title>
    {GOOGLE_FONTS_LINK}
    <style>{css}</style>
</head>
<body>
{body}
{footer_html}
</body>
</html>"""


def _escape(text: str) -> str:
    """Basic HTML escaping."""
    return (
        text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )


# ---------------------------------------------------------------------------
# Format-specific renderers
# ---------------------------------------------------------------------------


def _render_pdf(html: str) -> bytes:
    """Render HTML to PDF using weasyprint."""
    from weasyprint import HTML

    return HTML(string=html).write_pdf()


def _render_pptx(material: Material, modules: list[MaterialModule], preset: dict) -> bytes:
    """Render modules to PowerPoint."""
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    # Title slide
    slide_layout = prs.slide_layouts[0]  # Title Slide
    slide = prs.slides.add_slide(slide_layout)
    slide.shapes.title.text = material.title or "Untitled"
    slide.placeholders[1].text = material.description or ""

    # Content slides per module
    content_layout = prs.slide_layouts[1]  # Title and Content
    for module in modules:
        slide = prs.slides.add_slide(content_layout)
        slide.shapes.title.text = f"Modulo {module.order_index + 1}: {module.title}"

        # Parse Markdown into slide-friendly content
        body = slide.placeholders[1]
        tf = body.text_frame
        tf.clear()

        content = module.content_md or ""
        # Extract sections and bullet points
        lines = content.split("\n")
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("# ") or stripped.startswith("## "):
                # Section header → new slide
                if tf.paragraphs and tf.paragraphs[0].text:
                    slide = prs.slides.add_slide(content_layout)
                    heading = stripped.lstrip("#").strip()
                    slide.shapes.title.text = heading
                    body = slide.placeholders[1]
                    tf = body.text_frame
                    tf.clear()
                continue
            if stripped.startswith("### "):
                p = tf.add_paragraph()
                p.text = stripped.lstrip("#").strip()
                p.font.bold = True
                p.font.size = Pt(18)
                continue
            if stripped.startswith("- ") or stripped.startswith("* "):
                p = tf.add_paragraph()
                p.text = stripped[2:]
                p.level = 0
                p.font.size = Pt(14)
                continue
            if re.match(r"^\d+\.\s", stripped):
                p = tf.add_paragraph()
                p.text = re.sub(r"^\d+\.\s", "", stripped)
                p.level = 0
                p.font.size = Pt(14)
                continue
            if stripped.startswith("> "):
                p = tf.add_paragraph()
                p.text = stripped[2:]
                p.font.italic = True
                p.font.size = Pt(14)
                continue
            # Regular text — add as paragraph
            p = tf.add_paragraph()
            # Strip markdown bold/italic markers for display
            clean = re.sub(r"\*\*(.*?)\*\*", r"\1", stripped)
            clean = re.sub(r"\*(.*?)\*", r"\1", clean)
            p.text = clean
            p.font.size = Pt(14)

        # Speaker notes
        speaker_notes = module.speaker_notes_md or module.notes_md
        if speaker_notes:
            slide.notes_slide.notes_text_frame.text = speaker_notes

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _render_docx(material: Material, modules: list[MaterialModule], preset: dict) -> bytes:
    """Render modules to Word document."""
    from docx import Document
    from docx.shared import Pt

    doc = Document()

    # Title
    doc.add_heading(material.title or "Untitled", level=0)
    if material.description:
        doc.add_paragraph(material.description, style="Subtitle")

    for module in modules:
        doc.add_page_break()
        doc.add_heading(f"Modulo {module.order_index + 1}: {module.title}", level=1)

        content = module.content_md or ""
        lines = content.split("\n")
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if not line:
                i += 1
                continue

            # Headings
            if line.startswith("### "):
                doc.add_heading(line[4:], level=3)
            elif line.startswith("## "):
                doc.add_heading(line[3:], level=2)
            elif line.startswith("# "):
                doc.add_heading(line[2:], level=2)
            # Blockquote
            elif line.startswith("> "):
                p = doc.add_paragraph(line[2:])
                p.style = "Intense Quote"
            # Unordered list
            elif line.startswith("- ") or line.startswith("* "):
                doc.add_paragraph(line[2:], style="List Bullet")
            # Ordered list
            elif re.match(r"^\d+\.\s", line):
                text = re.sub(r"^\d+\.\s", "", line)
                doc.add_paragraph(text, style="List Number")
            # Code block
            elif line.startswith("```"):
                code_lines: list[str] = []
                i += 1
                while i < len(lines) and not lines[i].strip().startswith("```"):
                    code_lines.append(lines[i])
                    i += 1
                p = doc.add_paragraph("\n".join(code_lines))
                for run in p.runs:
                    run.font.name = "Courier New"
                    run.font.size = Pt(9)
            # Regular paragraph
            else:
                # Strip markdown formatting
                clean = re.sub(r"\*\*(.*?)\*\*", r"\1", line)
                clean = re.sub(r"\*(.*?)\*", r"\1", clean)
                doc.add_paragraph(clean)
            i += 1

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# SCORM package builders
# ---------------------------------------------------------------------------


def _build_scorm_manifest(
    material: Material,
    modules: list[MaterialModule],
    scorm_version: str,
) -> str:
    """Build imsmanifest.xml for SCORM 1.2 or 2004."""
    material_id = str(material.id)[:8]

    if scorm_version == "2004":
        schema = "ADL SCORM"
        schema_version = "2004 4th Edition"
        namespace = "http://www.imsglobal.org/xsd/imscp_v1p1"
        adlcp_ns = "http://www.adlnet.org/xsd/adlcp_v1p3"
    else:
        schema = "ADL SCORM"
        schema_version = "1.2"
        namespace = "http://www.imsproject.org/xsd/imscp_rootv1p1p2"
        adlcp_ns = "http://www.adlnet.org/xsd/adlcp_rootv1p2"

    manifest = Element(
        "manifest",
        {
            "identifier": f"vopa-{material_id}",
            "version": "1.0",
            "xmlns": namespace,
            "xmlns:adlcp": adlcp_ns,
        },
    )

    # Metadata
    metadata = SubElement(manifest, "metadata")
    SubElement(metadata, "schema").text = schema
    SubElement(metadata, "schemaversion").text = schema_version

    # Organizations
    organizations = SubElement(manifest, "organizations", {"default": "vopa-org"})
    org = SubElement(organizations, "organization", {"identifier": "vopa-org"})
    SubElement(org, "title").text = material.title or "VOPA Course"

    for module in modules:
        item_id = f"module_{module.order_index}"
        item = SubElement(
            org,
            "item",
            {
                "identifier": item_id,
                "identifierref": f"res_{item_id}",
            },
        )
        SubElement(item, "title").text = module.title

    # Resources
    resources = SubElement(manifest, "resources")
    for module in modules:
        item_id = f"module_{module.order_index}"
        filename = f"module_{module.order_index}.html"
        resource = SubElement(
            resources,
            "resource",
            {
                "identifier": f"res_{item_id}",
                "type": "webcontent",
                "adlcp:scormtype": "sco" if scorm_version == "1.2" else "sco",
                "href": filename,
            },
        )
        SubElement(resource, "file", {"href": filename})

    xml_declaration = '<?xml version="1.0" encoding="UTF-8"?>\n'
    return xml_declaration + tostring(manifest, encoding="unicode")


def _build_quiz_html(assessment: dict | None, preset: dict) -> str:
    """Build interactive quiz HTML from structured assessment data."""
    if not assessment or not assessment.get("questions"):
        return ""

    colors = preset["colors"]
    questions = assessment["questions"]
    parts: list[str] = []

    parts.append(f"""
    <div class="quiz-section" style="margin-top: 32px; padding-top: 24px; border-top: 1px solid {colors["canvas_border"]};">
        <h2 style="font-size: 18px; font-weight: 600; color: {colors["ink_900"]}; margin: 0 0 16px;">
            Verifica delle competenze
        </h2>
    """)

    for i, q in enumerate(questions):
        q_type = q.get("type", "")
        q_text = _escape(q.get("text", ""))
        q_id = f"q{i}"

        parts.append(f"""
        <div class="quiz-question" data-index="{i}" data-type="{q_type}"
             style="background: {colors["canvas_base"]}; border: 1px solid {colors["canvas_border"]};
                    border-radius: 8px; padding: 16px; margin-bottom: 12px;">
            <p style="font-weight: 600; color: {colors["ink_900"]}; margin: 0 0 12px; font-size: 14px;">
                {i + 1}. {q_text}
            </p>
        """)

        if q_type == "multiple_choice":
            correct = q.get("correct", 0)
            parts.append(f'<input type="hidden" class="q-correct" value="{correct}">')
            for j, option in enumerate(q.get("options", [])):
                parts.append(f"""
                <label style="display: flex; align-items: flex-start; gap: 8px; padding: 8px;
                              border-radius: 6px; cursor: pointer; margin-bottom: 4px;"
                       class="quiz-option" data-value="{j}">
                    <input type="radio" name="{q_id}" value="{j}"
                           style="margin-top: 2px; accent-color: {colors["ink_900"]};">
                    <span style="font-size: 14px; color: {colors["ink_600"]};">{_escape(option)}</span>
                </label>
                """)

        elif q_type == "true_false":
            correct = str(q.get("correct", True)).lower()
            parts.append(f'<input type="hidden" class="q-correct" value="{correct}">')
            for val, label in [("true", "Vero"), ("false", "Falso")]:
                parts.append(f"""
                <label style="display: flex; align-items: center; gap: 8px; padding: 8px;
                              border-radius: 6px; cursor: pointer; margin-bottom: 4px;"
                       class="quiz-option" data-value="{val}">
                    <input type="radio" name="{q_id}" value="{val}"
                           style="accent-color: {colors["ink_900"]};">
                    <span style="font-size: 14px; color: {colors["ink_600"]};">{label}</span>
                </label>
                """)

        elif q_type == "open_ended":
            parts.append(f"""
            <textarea name="{q_id}" rows="3"
                      style="width: 100%; font-size: 14px; padding: 8px 12px; border: 1px solid {colors["canvas_border"]};
                             border-radius: 6px; resize: vertical; font-family: inherit; color: {colors["ink_900"]};
                             background: {colors["canvas_panel"]};"
                      placeholder="Scrivi la tua risposta..."></textarea>
            """)

        # Feedback area (hidden until submit)
        explanation = _escape(q.get("explanation", ""))
        parts.append(f"""
            <div class="q-feedback" style="display: none; margin-top: 8px; padding: 8px 12px;
                        border-radius: 6px; font-size: 13px;">
                {('<p style="margin: 4px 0;">' + explanation + "</p>") if explanation else ""}
            </div>
        </div>
        """)

    parts.append(f"""
        <button onclick="submitQuiz()" id="quiz-submit"
                style="display: inline-flex; align-items: center; gap: 6px; padding: 10px 20px;
                       border-radius: 8px; border: none; background: {colors["ink_900"]};
                       color: {colors["canvas_panel"]}; font-size: 14px; font-weight: 600;
                       cursor: pointer; font-family: inherit;">
            Verifica risposte
        </button>
        <div id="quiz-result" style="display: none; margin-top: 16px; padding: 16px;
                    border-radius: 8px; font-size: 15px; font-weight: 600;"></div>
    </div>
    """)

    return "\n".join(parts)


def _build_quiz_static_html(assessment: dict | None, preset: dict) -> str:
    """Build non-interactive quiz HTML for PDF/HTML5 export (no JS)."""
    if not assessment or not assessment.get("questions"):
        return ""

    colors = preset["colors"]
    questions = assessment["questions"]
    parts: list[str] = []

    parts.append(f"""
    <div style="margin-top: 32px; padding-top: 24px; border-top: 1px solid {colors["canvas_border"]};">
        <h2 style="font-size: 18px; font-weight: 600; color: {colors["ink_900"]}; margin: 0 0 16px;">
            Verifica delle competenze
        </h2>
    """)

    for i, q in enumerate(questions):
        q_type = q.get("type", "")
        q_text = _escape(q.get("text", ""))

        parts.append(f"""
        <div style="background: {colors["canvas_base"]}; border: 1px solid {colors["canvas_border"]};
                    border-radius: 8px; padding: 16px; margin-bottom: 12px;">
            <p style="font-weight: 600; color: {colors["ink_900"]}; margin: 0 0 10px; font-size: 14px;">
                {i + 1}. {q_text}
            </p>
        """)

        if q_type == "multiple_choice":
            for j, option in enumerate(q.get("options", [])):
                parts.append(f"""
                <div style="display: flex; align-items: flex-start; gap: 8px; padding: 4px 8px;">
                    <span style="font-size: 14px; color: {colors["ink_400"]}; min-width: 16px;">
                        {chr(65 + j)}.
                    </span>
                    <span style="font-size: 14px; color: {colors["ink_600"]};">{_escape(option)}</span>
                </div>
                """)
        elif q_type == "true_false":
            parts.append(f"""
            <div style="display: flex; gap: 24px; padding: 4px 8px;">
                <span style="font-size: 14px; color: {colors["ink_600"]};">&#9744; Vero</span>
                <span style="font-size: 14px; color: {colors["ink_600"]};">&#9744; Falso</span>
            </div>
            """)
        elif q_type == "open_ended":
            parts.append(f"""
            <div style="border: 1px solid {colors["canvas_border"]}; border-radius: 6px;
                        min-height: 60px; padding: 8px; margin-top: 4px;">
                <p style="font-size: 12px; color: {colors["ink_400"]}; margin: 0; font-style: italic;">
                    Spazio per la risposta
                </p>
            </div>
            """)

        parts.append("</div>")

    parts.append("</div>")
    return "\n".join(parts)


def _build_scorm_quiz_js(scorm_version: str) -> str:
    """Build the quiz submission JS with SCORM interaction tracking."""
    if scorm_version == "2004":
        return """
        <script>
        function submitQuiz() {
            var questions = document.querySelectorAll('.quiz-question');
            var total = 0, correct = 0;
            questions.forEach(function(q, i) {
                var type = q.getAttribute('data-type');
                if (type === 'open_ended') return;
                total++;
                var correctEl = q.querySelector('.q-correct');
                var correctVal = correctEl ? correctEl.value : '';
                var selected = q.querySelector('input[type=radio]:checked');
                var answer = selected ? selected.value : '';
                var isCorrect = answer === correctVal;
                if (isCorrect) correct++;
                // Show feedback
                var fb = q.querySelector('.q-feedback');
                if (fb) {
                    fb.style.display = 'block';
                    fb.style.background = isCorrect ? '#ecfdf5' : '#fef2f2';
                    fb.style.color = isCorrect ? '#065f46' : '#991b1b';
                    var prefix = isCorrect ? '<strong style="margin-right:4px">&#10003; Corretto</strong>' : '<strong style="margin-right:4px">&#10007; Non corretto</strong>';
                    fb.innerHTML = prefix + (fb.innerHTML.trim() ? '<br>' + fb.innerHTML : '');
                }
                // SCORM 2004 interactions
                if (typeof API_1484_11 !== 'undefined' && API_1484_11) {
                    API_1484_11.SetValue('cmi.interactions.' + i + '.id', 'q_' + i);
                    API_1484_11.SetValue('cmi.interactions.' + i + '.type', type === 'true_false' ? 'true-false' : 'choice');
                    API_1484_11.SetValue('cmi.interactions.' + i + '.learner_response', answer);
                    API_1484_11.SetValue('cmi.interactions.' + i + '.correct_responses.0.pattern', correctVal);
                    API_1484_11.SetValue('cmi.interactions.' + i + '.result', isCorrect ? 'correct' : 'incorrect');
                }
            });
            var score = total > 0 ? Math.round((correct / total) * 100) : 100;
            var passed = score >= 70;
            // Show result
            var result = document.getElementById('quiz-result');
            result.style.display = 'block';
            result.style.background = passed ? '#ecfdf5' : '#fef2f2';
            result.style.color = passed ? '#065f46' : '#991b1b';
            result.textContent = 'Punteggio: ' + score + '% (' + correct + '/' + total + ') \u2014 ' + (passed ? 'Superato' : 'Non superato');
            // Disable submit button and all radio inputs
            document.getElementById('quiz-submit').disabled = true;
            document.getElementById('quiz-submit').style.opacity = '0.5';
            document.querySelectorAll('.quiz-question input[type=radio]').forEach(function(r) { r.disabled = true; });
            // Scroll to result
            result.scrollIntoView({behavior: 'smooth', block: 'center'});
            // SCORM 2004 score
            if (typeof API_1484_11 !== 'undefined' && API_1484_11) {
                API_1484_11.SetValue('cmi.score.raw', String(score));
                API_1484_11.SetValue('cmi.score.max', '100');
                API_1484_11.SetValue('cmi.score.min', '0');
                API_1484_11.SetValue('cmi.completion_status', 'completed');
                API_1484_11.SetValue('cmi.success_status', passed ? 'passed' : 'failed');
                API_1484_11.Commit('');
            }
        }
        </script>
        """
    else:
        return """
        <script>
        function submitQuiz() {
            var questions = document.querySelectorAll('.quiz-question');
            var total = 0, correct = 0;
            questions.forEach(function(q, i) {
                var type = q.getAttribute('data-type');
                if (type === 'open_ended') return;
                total++;
                var correctEl = q.querySelector('.q-correct');
                var correctVal = correctEl ? correctEl.value : '';
                var selected = q.querySelector('input[type=radio]:checked');
                var answer = selected ? selected.value : '';
                var isCorrect = answer === correctVal;
                if (isCorrect) correct++;
                // Show feedback
                var fb = q.querySelector('.q-feedback');
                if (fb) {
                    fb.style.display = 'block';
                    fb.style.background = isCorrect ? '#ecfdf5' : '#fef2f2';
                    fb.style.color = isCorrect ? '#065f46' : '#991b1b';
                    var prefix = isCorrect ? '<strong style=\"margin-right:4px\">&#10003; Corretto</strong>' : '<strong style=\"margin-right:4px\">&#10007; Non corretto</strong>';
                    fb.innerHTML = prefix + (fb.innerHTML.trim() ? '<br>' + fb.innerHTML : '');
                }
                // SCORM 1.2 interactions
                if (typeof API !== 'undefined' && API) {
                    API.LMSSetValue('cmi.interactions.' + i + '.id', 'q_' + i);
                    API.LMSSetValue('cmi.interactions.' + i + '.type', type === 'true_false' ? 'true-false' : 'choice');
                    API.LMSSetValue('cmi.interactions.' + i + '.student_response', answer);
                    API.LMSSetValue('cmi.interactions.' + i + '.correct_responses.0.pattern', correctVal);
                    API.LMSSetValue('cmi.interactions.' + i + '.result', isCorrect ? 'correct' : 'wrong');
                }
            });
            var score = total > 0 ? Math.round((correct / total) * 100) : 100;
            var passed = score >= 70;
            // Show result
            var result = document.getElementById('quiz-result');
            result.style.display = 'block';
            result.style.background = passed ? '#ecfdf5' : '#fef2f2';
            result.style.color = passed ? '#065f46' : '#991b1b';
            result.textContent = 'Punteggio: ' + score + '% (' + correct + '/' + total + ') \u2014 ' + (passed ? 'Superato' : 'Non superato');
            // Disable submit button and all radio inputs
            document.getElementById('quiz-submit').disabled = true;
            document.getElementById('quiz-submit').style.opacity = '0.5';
            document.querySelectorAll('.quiz-question input[type=radio]').forEach(function(r) { r.disabled = true; });
            // Scroll to result
            result.scrollIntoView({behavior: 'smooth', block: 'center'});
            // SCORM 1.2 score
            if (typeof API !== 'undefined' && API) {
                API.LMSSetValue('cmi.core.score.raw', String(score));
                API.LMSSetValue('cmi.core.score.max', '100');
                API.LMSSetValue('cmi.core.score.min', '0');
                API.LMSSetValue('cmi.core.lesson_status', passed ? 'passed' : 'failed');
                API.LMSCommit('');
            }
        }
        </script>
        """


def _build_scorm_html_page(
    module: MaterialModule,
    preset: dict,
    scorm_version: str,
) -> str:
    """Build a single SCORM HTML page for a module with SCO API integration."""
    css = _build_css(preset)
    if module.content_json:
        from backend.services.document_converter import document_json_to_html

        content_html = document_json_to_html(module.content_json)
    elif module.content_html:
        content_html = module.content_html
    else:
        content_html = _md_to_html(module.content_md or "")
    quiz_html = _build_quiz_html(module.assessment, preset)
    has_quiz = bool(module.assessment and module.assessment.get("questions"))

    # SCORM API finder — only auto-complete if there's no quiz
    if scorm_version == "2004":
        api_script = """
        <script>
        var API_1484_11 = null;
        function findAPI(win) {
            try { if (win.API_1484_11) return win.API_1484_11; } catch(e) {}
            if (win.parent && win.parent !== win) return findAPI(win.parent);
            if (win.opener) return findAPI(win.opener);
            return null;
        }
        API_1484_11 = findAPI(window);
        if (API_1484_11) { API_1484_11.Initialize(""); }
        """
        if has_quiz:
            api_script += """
            if (API_1484_11) {
                API_1484_11.SetValue("cmi.completion_status", "incomplete");
                API_1484_11.Commit("");
            }
            """
        else:
            api_script += """
            if (API_1484_11) {
                API_1484_11.SetValue("cmi.completion_status", "completed");
                API_1484_11.SetValue("cmi.success_status", "passed");
                API_1484_11.Commit("");
            }
            """
        api_script += """
        window.onbeforeunload = function() {
            if (API_1484_11) API_1484_11.Terminate("");
        };
        </script>
        """
    else:
        api_script = """
        <script>
        var API = null;
        function findAPI(win) {
            try { if (win.API) return win.API; } catch(e) {}
            if (win.parent && win.parent !== win) return findAPI(win.parent);
            if (win.opener) return findAPI(win.opener);
            return null;
        }
        API = findAPI(window);
        if (API) { API.LMSInitialize(""); }
        """
        if has_quiz:
            api_script += """
            if (API) {
                API.LMSSetValue("cmi.core.lesson_status", "incomplete");
                API.LMSCommit("");
            }
            """
        else:
            api_script += """
            if (API) {
                API.LMSSetValue("cmi.core.lesson_status", "completed");
                API.LMSCommit("");
            }
            """
        api_script += """
        window.onbeforeunload = function() {
            if (API) API.LMSFinish("");
        };
        </script>
        """

    quiz_js = _build_scorm_quiz_js(scorm_version) if has_quiz else ""

    return f"""<!DOCTYPE html>
<html lang="it">
<head>
    <meta charset="UTF-8">
    <title>{_escape(module.title)}</title>
    {GOOGLE_FONTS_LINK}
    <style>{css}</style>
    {api_script}
</head>
<body>
    <p class="module-subtitle">Modulo {module.order_index + 1}</p>
    <h1 class="module-title">{_escape(module.title)}</h1>
    <hr class="module-divider">
    {content_html}
    {quiz_html}
    {quiz_js}
</body>
</html>"""


def _render_scorm(
    material: Material,
    modules: list[MaterialModule],
    preset: dict,
    scorm_version: str,
) -> bytes:
    """Build a SCORM zip package."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        # imsmanifest.xml
        manifest = _build_scorm_manifest(material, modules, scorm_version)
        zf.writestr("imsmanifest.xml", manifest)

        # HTML pages per module
        for module in modules:
            filename = f"module_{module.order_index}.html"
            html = _build_scorm_html_page(module, preset, scorm_version)
            zf.writestr(filename, html)

    return buf.getvalue()


# ---------------------------------------------------------------------------
# Upload to MinIO
# ---------------------------------------------------------------------------

CONTENT_TYPES = {
    "pdf": "application/pdf",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "html5": "text/html",
    "scorm12": "application/zip",
    "scorm2004": "application/zip",
}

FILE_EXTENSIONS = {
    "pdf": "pdf",
    "pptx": "pptx",
    "docx": "docx",
    "html5": "html",
    "scorm12": "zip",
    "scorm2004": "zip",
}

CANONICAL_EXPORT_FORMATS = {
    "pptx": {
        "exporter": "slides",
        "suffix": ".pptx",
        "factory_kwargs": {},
    },
    "scorm12": {
        "exporter": "scorm",
        "suffix": ".zip",
        "factory_kwargs": {"scorm_version": "1.2"},
    },
    "scorm2004": {
        "exporter": "scorm",
        "suffix": ".zip",
        "factory_kwargs": {"scorm_version": "2004"},
    },
}


async def _upload_export(
    minio_client: Minio,
    material: Material,
    file_data: bytes,
    export_format: str,
) -> str:
    """Upload export file to MinIO. Returns the storage path."""
    settings = get_settings()
    ext = FILE_EXTENSIONS.get(export_format, "bin")
    slug = re.sub(r"[^a-z0-9]+", "-", (material.title or "export").lower())[:50]
    storage_path = f"{material.user_id}/exports/{material.id}/{slug}.{ext}"

    await minio_client.put_object(
        bucket_name=settings.minio_exports_bucket,
        object_name=storage_path,
        data=io.BytesIO(file_data),
        length=len(file_data),
        content_type=CONTENT_TYPES.get(export_format, "application/octet-stream"),
    )

    return storage_path


async def _get_download_url(minio_client: Minio, storage_path: str) -> str:
    """Generate a presigned download URL for an export.

    Forces Content-Disposition: attachment so the browser downloads the file
    instead of rendering it (important for HTML, PDF).
    """
    import os
    from datetime import timedelta

    settings = get_settings()
    filename = os.path.basename(storage_path)
    return await minio_client.presigned_get_object(
        bucket_name=settings.minio_exports_bucket,
        object_name=storage_path,
        expires=timedelta(hours=24),
        response_headers={
            "response-content-disposition": f'attachment; filename="{filename}"',
        },
    )


# ---------------------------------------------------------------------------
# Canonical package export routing
# ---------------------------------------------------------------------------


async def _render_canonical_export_if_available(
    db: AsyncSession,
    minio_client: Minio,
    material: Material,
    export_format: str,
    modules: list[MaterialModule] | None = None,
) -> bytes | None:
    """Use V15 exporters when a canonical package is persisted for the material."""
    config = CANONICAL_EXPORT_FORMATS.get(export_format)
    if config is None:
        return None

    state = await get_material_canonical_state(db, material.id)
    if state is None:
        return None

    from vopa.v14.models.runtime import CoursePackage
    from vopa.v14.rendering.export_factory import get_exporter

    package = CoursePackage.from_dict(state.package_json)
    editorial_view = build_transient_editorial_package(package, modules or [])
    package = editorial_view.package
    visual_asset_resolver = await _build_visual_asset_export_resolver(
        db=db,
        minio_client=minio_client,
        package=package,
    )
    module_render_overrides = _build_render_only_module_overrides(
        editorial_view.render_only_fallbacks
    )
    exporter = get_exporter(
        config["exporter"],
        **config["factory_kwargs"],
    )

    def _export_to_bytes() -> bytes:
        with tempfile.TemporaryDirectory(prefix="vopa_export_") as tmp_dir:
            output_path = os.path.join(tmp_dir, f"canonical_export{config['suffix']}")
            export_options = dict(config["factory_kwargs"])
            if module_render_overrides:
                export_options["module_render_overrides"] = module_render_overrides
            if visual_asset_resolver is not None:
                export_options["visual_asset_resolver"] = visual_asset_resolver
            exporter.export(package, output_path, **export_options)
            with open(output_path, "rb") as f:
                return f.read()

    return await asyncio.to_thread(_export_to_bytes)


def _build_module_render_overrides(
    package,
    modules: list[MaterialModule],
) -> dict[str, dict]:
    if not modules:
        return {}

    by_canonical = {
        module.canonical_module_id: module for module in modules if module.canonical_module_id
    }
    by_order = {module.order_index: module for module in modules}

    overrides: dict[str, dict] = {}
    for idx, package_module in enumerate(package.modules):
        module_row = (
            by_canonical.get(package_module.id)
            or by_order.get(package_module.sequence_order)
            or by_order.get(idx)
        )
        if module_row is None:
            continue
        override = _build_module_render_override(module_row)
        if override:
            overrides[package_module.id] = override
    return overrides


def _build_module_render_override(module: MaterialModule) -> dict | None:
    override: dict[str, object] = {}

    if overlay_ops_require_projection_render(module.overlay_ops_json):
        document = _resolve_module_export_document(module)
        if document and (document.get("blocks") or []):
            from backend.services.document_converter import document_json_to_html

            override["content_html"] = document_json_to_html(document)
            override["slides"] = _build_editorial_slide_sections(
                document,
                fallback_title=module.title,
            )

    speaker_notes = ((module.speaker_notes_md or module.notes_md) or "").strip()
    if speaker_notes:
        override["speaker_notes_md"] = speaker_notes

    notes_md = (module.notes_md or "").strip()
    if notes_md:
        override["notes_md"] = notes_md

    return dict(override) if override else None


def _build_render_only_module_overrides(
    render_only_fallbacks: dict[str, ModuleEditorialFallback],
) -> dict[str, dict]:
    overrides: dict[str, dict] = {}
    for module_id, fallback in (render_only_fallbacks or {}).items():
        reasons = [
            str(reason).strip() for reason in (fallback.reasons or []) if str(reason).strip()
        ]
        if not reasons:
            continue
        override: dict[str, object] = {}
        document = fallback.document_json
        if document and (document.get("blocks") or []):
            from backend.services.document_converter import document_json_to_html

            override["content_html"] = document_json_to_html(document)
            override["slides"] = _build_editorial_slide_sections(
                document,
                fallback_title="Contenuto editoriale",
            )

        speaker_notes = ((fallback.speaker_notes_md or fallback.notes_md) or "").strip()
        if speaker_notes:
            override["speaker_notes_md"] = speaker_notes

        notes_md = (fallback.notes_md or "").strip()
        if notes_md:
            override["notes_md"] = notes_md

        if override:
            overrides[module_id] = override
    return overrides


def _resolve_module_export_document(module: MaterialModule) -> dict | None:
    from backend.services.document_converter import html_to_document_json

    if module.content_json:
        return module.content_json
    if module.content_html:
        return html_to_document_json(module.content_html)
    if module.content_md:
        return html_to_document_json(_md_to_html(module.content_md))
    return None


def _build_editorial_slide_sections(
    document: dict,
    *,
    fallback_title: str,
) -> list[dict[str, str]]:
    blocks = list((document or {}).get("blocks") or [])
    sections: list[dict[str, str]] = []
    current_title = fallback_title or "Contenuto editoriale"
    current_lines: list[str] = []

    def flush(*, force: bool = False) -> None:
        body = "\n".join(line for line in current_lines if line).strip()
        if body or force:
            sections.append(
                {
                    "title": current_title or fallback_title or "Contenuto editoriale",
                    "body": body,
                }
            )

    for block in blocks:
        block_type = str(block.get("type") or "").strip()
        if block_type == "heading":
            level = max(1, min(int(block.get("level", 2) or 2), 6))
            title = _clean_export_text(str(block.get("text") or ""))
            if level <= 2:
                if current_lines or sections:
                    flush()
                current_title = title or fallback_title or "Contenuto editoriale"
                current_lines = []
                continue
            if title:
                current_lines.append(title)
            continue

        current_lines.extend(_document_block_to_slide_lines(block))

    if current_lines or not sections:
        flush(force=not sections)

    return [section for section in sections if section.get("title") or section.get("body")]


async def _build_visual_asset_export_resolver(
    *,
    db: AsyncSession,
    minio_client: Minio,
    package,
) -> InMemoryVisualAssetResolver | None:
    refs = []
    for module in package.modules:
        for beat in module.skeleton.beats if module.skeleton else []:
            refs.extend(list(getattr(beat, "visual_assets", []) or []))
    if not refs:
        return None
    resolved = await resolve_visual_asset_refs(
        db=db,
        minio=minio_client,
        refs_or_ids=refs,
        include_bytes=True,
    )
    if not resolved:
        return None
    return InMemoryVisualAssetResolver(resolved)


def _document_block_to_slide_lines(block: dict) -> list[str]:
    block_type = str(block.get("type") or "").strip()
    if block_type == "paragraph":
        outer_tag = str(block.get("outer_tag") or "p").lower()
        html = str(block.get("html") or "")
        if outer_tag in {"ul", "ol"}:
            items = _extract_list_items(html)
            if items:
                return [f"- {item}" for item in items]
        text = _clean_export_text(html)
        return text.splitlines() if text else []

    if block_type == "callout":
        text = _clean_export_text(str(block.get("html") or ""))
        return text.splitlines() if text else []

    if block_type == "figure":
        caption = _clean_export_text(str(block.get("caption") or ""))
        alt = _clean_export_text(str(block.get("alt") or ""))
        src = _clean_export_text(str(block.get("src") or ""))
        text = caption or alt or src
        return [text] if text else []

    return []


def _extract_list_items(html: str) -> list[str]:
    items = re.findall(r"(?is)<li[^>]*>(.*?)</li>", html or "")
    cleaned = [_clean_export_text(item) for item in items]
    return [item for item in cleaned if item]


def _clean_export_text(value: str) -> str:
    text = re.sub(r"(?i)<br\s*/?>", "\n", value or "")
    text = re.sub(r"(?is)<[^>]+>", "", text)
    text = unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _apply_module_speaker_notes_to_pptx_bytes(
    pptx_bytes: bytes,
    package,
    modules: list[MaterialModule],
) -> bytes:
    from pptx import Presentation

    by_canonical = {
        module.canonical_module_id: module for module in modules if module.canonical_module_id
    }
    by_order = {module.order_index: module for module in modules}
    presentation = Presentation(io.BytesIO(pptx_bytes))

    slide_index = 1  # title slide
    for idx, package_module in enumerate(package.modules):
        if slide_index >= len(presentation.slides):
            break

        module_row = (
            by_canonical.get(package_module.id)
            or by_order.get(package_module.sequence_order)
            or by_order.get(idx)
        )
        speaker_notes = (
            (getattr(module_row, "speaker_notes_md", None) or "").strip()
            if module_row is not None
            else ""
        )
        if speaker_notes:
            presentation.slides[slide_index].notes_slide.notes_text_frame.text = speaker_notes

        slide_index += 1
        slide_index += len(package_module.skeleton.beats or [])
        assessment = package_module.assessment.questions if package_module.assessment else []
        slide_index += len(assessment or [])

    out = io.BytesIO()
    presentation.save(out)
    return out.getvalue()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def assemble_export(
    db: AsyncSession,
    minio_client: Minio,
    material_id: uuid.UUID,
    user_id: uuid.UUID,
    export_format: str,
) -> dict:
    """Assemble and export a material to the specified format.

    Returns {"export_id": str, "download_url": str, "file_size": int}.
    """
    # Load material
    material = await db.get(Material, material_id)
    if material is None:
        raise ValueError(f"Material {material_id} not found")

    if material.status != "ready":
        raise ValueError(f"Material is in '{material.status}' state — must be 'ready' for export")

    # Load modules
    stmt = (
        select(MaterialModule)
        .where(MaterialModule.material_id == material_id)
        .order_by(MaterialModule.order_index)
    )
    result = await db.execute(stmt)
    modules = list(result.scalars().all())

    # Create export record
    export = Export(
        material_id=material_id,
        user_id=user_id,
        format=export_format,
        status="processing",
    )
    db.add(export)
    await db.commit()
    await db.refresh(export)

    preset = _get_preset(material.layout_preset or "editorial")

    try:
        # Render to target format
        export_source = "legacy_projection"
        file_data = await _render_canonical_export_if_available(
            db=db,
            minio_client=minio_client,
            material=material,
            export_format=export_format,
            modules=modules,
        )

        if file_data is not None:
            export_source = "canonical_package"
        elif not modules:
            raise ValueError("Material has no modules to export")
        elif export_format == "pdf":
            file_data = _render_pdf(_build_full_html(material, modules, preset))
        elif export_format == "pptx":
            file_data = _render_pptx(material, modules, preset)
        elif export_format == "docx":
            file_data = _render_docx(material, modules, preset)
        elif export_format == "html5":
            file_data = _build_full_html(material, modules, preset).encode("utf-8")
        elif export_format == "scorm12":
            file_data = _render_scorm(material, modules, preset, "1.2")
        elif export_format == "scorm2004":
            file_data = _render_scorm(material, modules, preset, "2004")
        else:
            raise ValueError(f"Unsupported export format: {export_format}")

        # Upload to MinIO
        storage_path = await _upload_export(minio_client, material, file_data, export_format)
        download_url = await _get_download_url(minio_client, storage_path)

        # Update export record
        export.status = "ready"
        export.minio_path = storage_path
        export.file_size_bytes = len(file_data)
        export.completed_at = datetime.now(UTC)
        await db.commit()

        logger.info(
            "Export complete: material=%s format=%s size=%d",
            material_id,
            export_format,
            len(file_data),
        )

        return {
            "export_id": str(export.id),
            "download_url": download_url,
            "file_size": len(file_data),
            "format": export_format,
            "status": "ready",
            "source": export_source,
        }

    except Exception as exc:
        export.status = "error"
        export.error_message = str(exc)[:500]
        export.completed_at = datetime.now(UTC)
        await db.commit()

        logger.error("Export failed: %s", exc, exc_info=True)
        raise
