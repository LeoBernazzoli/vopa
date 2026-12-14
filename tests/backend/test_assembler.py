"""Tests for the Export Assembler — pure rendering functions."""

import io
import uuid
import zipfile

import pytest

from backend.models.material import Material, MaterialModule
from backend.services.assembler import (
    LAYOUT_PRESETS,
    PUBLIC_RUNTIME_DEFAULT_EXPORT_FORMAT,
    _apply_module_speaker_notes_to_pptx_bytes,
    _build_css,
    _build_full_html,
    _build_module_render_overrides,
    _build_render_only_module_overrides,
    _build_scorm_manifest,
    _build_visual_asset_export_resolver,
    _escape,
    _get_preset,
    _md_to_html,
    _render_scorm,
    get_public_default_export_format,
    get_public_export_formats,
)
from backend.services.editorial_package_adapter import (
    ModuleEditorialFallback,
    build_transient_editorial_package,
)
from backend.services.visual_asset_resolver import ResolvedVisualAsset


def _make_material(**overrides):
    """Create a detached Material instance for unit testing."""
    defaults = dict(
        project_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        material_type="course",
        title="Test Course",
        description="A test course description",
        config={},
    )
    defaults.update(overrides)
    mat = Material(**defaults)
    mat.layout_preset = overrides.get("layout_preset", "editorial")
    return mat


def _make_module(material_id=None, **overrides):
    """Create a detached MaterialModule instance for unit testing."""
    defaults = dict(
        material_id=material_id or uuid.uuid4(),
        order_index=0,
        title="Module 1",
        content_md="# Hello World\n\nThis is a test module.",
        notes_md="Speaker notes here.",
    )
    defaults.update(overrides)
    return MaterialModule(**defaults)


class TestMdToHtml:
    def test_heading_conversion(self):
        html = _md_to_html("# Title\n\nParagraph")
        assert "<h1" in html  # may include id attr, e.g. <h1 id="title">
        assert "Title" in html
        assert "<p>" in html

    def test_bold_conversion(self):
        html = _md_to_html("**bold text**")
        assert "<strong>" in html

    def test_code_block(self):
        md = "```python\nprint('hi')\n```"
        html = _md_to_html(md)
        assert "print" in html

    def test_empty_input(self):
        html = _md_to_html("")
        assert html == ""


class TestEscape:
    def test_html_entities(self):
        assert _escape("<script>") == "&lt;script&gt;"
        assert _escape('He said "hello"') == "He said &quot;hello&quot;"
        assert _escape("A & B") == "A &amp; B"

    def test_plain_text_unchanged(self):
        assert _escape("Hello World") == "Hello World"


class TestLayoutPresets:
    def test_all_presets_exist(self):
        assert "editorial" in LAYOUT_PRESETS
        assert "modern" in LAYOUT_PRESETS
        assert "minimal" in LAYOUT_PRESETS

    def test_preset_structure(self):
        for name, preset in LAYOUT_PRESETS.items():
            assert "fonts" in preset
            assert "colors" in preset
            assert "spacing" in preset

    def test_get_preset_fallback(self):
        preset = _get_preset("nonexistent")
        assert preset == LAYOUT_PRESETS["editorial"]


class TestPublicExportContract:
    def test_public_default_export_format_is_pdf(self):
        assert PUBLIC_RUNTIME_DEFAULT_EXPORT_FORMAT == "pdf"
        assert get_public_default_export_format() == "pdf"

    def test_public_export_formats_keep_pptx_and_scorm(self):
        formats = get_public_export_formats()
        assert formats[0] == "pdf"
        assert "pptx" in formats
        assert "scorm12" in formats


class TestBuildCss:
    def test_css_contains_font_family(self):
        preset = LAYOUT_PRESETS["editorial"]
        css = _build_css(preset)
        assert "Newsreader" in css

    def test_css_contains_colors(self):
        preset = LAYOUT_PRESETS["editorial"]
        css = _build_css(preset)
        assert "#F5F5F3" in css


class TestBuildFullHtml:
    def test_valid_html5_structure(self):
        material = _make_material()
        module = _make_module(material_id=material.id)
        preset = LAYOUT_PRESETS["editorial"]

        html = _build_full_html(material, [module], preset)
        assert "<!DOCTYPE html>" in html
        assert "<html" in html
        assert "</html>" in html
        assert material.title in html

    def test_includes_module_content(self):
        material = _make_material()
        module = _make_module(
            material_id=material.id,
            content_md="# Important Topic\n\nKey content here.",
        )
        preset = LAYOUT_PRESETS["editorial"]

        html = _build_full_html(material, [module], preset)
        assert "Important Topic" in html
        assert "Key content here" in html

    def test_cover_page_included(self):
        material = _make_material(title="My Course")
        module = _make_module(material_id=material.id)
        preset = LAYOUT_PRESETS["editorial"]

        html = _build_full_html(material, [module], preset, include_cover=True)
        assert "cover-page" in html
        assert "My Course" in html


class TestCanonicalOverlayAwareExport:
    def test_build_module_render_overrides_for_document_overlay(self):
        package = type(
            "Package",
            (),
            {
                "modules": [
                    type(
                        "Module",
                        (),
                        {
                            "id": "mod_1",
                            "sequence_order": 0,
                        },
                    )()
                ]
            },
        )()
        module = _make_module(
            canonical_module_id="mod_1",
            overlay_ops_json=[
                {
                    "op": "append_block",
                    "block": {
                        "id": "b2",
                        "type": "paragraph",
                        "html": "Nuovo contenuto",
                        "outer_tag": "p",
                    },
                }
            ],
            content_json={
                "version": 1,
                "blocks": [
                    {"id": "h1", "type": "heading", "level": 2, "text": "Titolo editoriale"},
                    {"id": "p1", "type": "paragraph", "html": "Nuovo contenuto", "outer_tag": "p"},
                    {
                        "id": "l1",
                        "type": "paragraph",
                        "html": "<li>Voce A</li><li>Voce B</li>",
                        "outer_tag": "ul",
                    },
                ],
            },
            speaker_notes_md="Cue relatore",
        )

        overrides = _build_module_render_overrides(package, [module])

        assert "mod_1" in overrides
        assert "Nuovo contenuto" in overrides["mod_1"]["content_html"]
        assert overrides["mod_1"]["slides"][0]["title"] == "Titolo editoriale"
        assert "- Voce A" in overrides["mod_1"]["slides"][0]["body"]
        assert overrides["mod_1"]["speaker_notes_md"] == "Cue relatore"

    def test_apply_module_speaker_notes_to_pptx_bytes(self):
        from pptx import Presentation

        prs = Presentation()
        blank = prs.slide_layouts[6]
        prs.slides.add_slide(blank)
        prs.slides.add_slide(blank)
        buf = io.BytesIO()
        prs.save(buf)

        package = type(
            "Package",
            (),
            {
                "modules": [
                    type(
                        "Module",
                        (),
                        {
                            "id": "mod_1",
                            "sequence_order": 0,
                            "skeleton": type("Skeleton", (), {"beats": []})(),
                            "assessment": None,
                        },
                    )()
                ]
            },
        )()
        module = _make_module(canonical_module_id="mod_1", speaker_notes_md="Cue relatore")

        patched = _apply_module_speaker_notes_to_pptx_bytes(buf.getvalue(), package, [module])
        reopened = Presentation(io.BytesIO(patched))

        assert "Cue relatore" in reopened.slides[1].notes_slide.notes_text_frame.text

    def test_build_render_only_module_overrides_ignores_unmarked_modules(self):
        overrides = _build_render_only_module_overrides(
            {
                "mod_1": ModuleEditorialFallback(
                    speaker_notes_md="Cue fallback",
                    reasons=["speaker_notes_unmapped"],
                ),
                "mod_2": ModuleEditorialFallback(
                    speaker_notes_md="Cue da ignorare",
                    reasons=[],
                ),
            }
        )

        assert "mod_1" in overrides
        assert overrides["mod_1"]["speaker_notes_md"] == "Cue fallback"
        assert "mod_2" not in overrides

    def test_build_render_only_module_overrides_uses_only_modules_marked_fallback_by_adapter(self):
        package = type(
            "Package",
            (),
            {
                "metadata": type("Meta", (), {"title": "Corso", "language": "it"})(),
                "course_opening": type(
                    "Opening", (), {"hook_content": "", "course_overview": ""}
                )(),
                "course_closing": type(
                    "Closing", (), {"summary_points": [], "next_steps": None, "closing_message": ""}
                )(),
                "glossary": [],
                "modules": [
                    type(
                        "Module",
                        (),
                        {
                            "id": "mod_1",
                            "sequence_order": 0,
                            "title": "Modulo singolo",
                            "transition_in": None,
                            "transition_out": None,
                            "intro_speaker_notes_md": None,
                            "objectives": [],
                            "skeleton": type(
                                "Skeleton",
                                (),
                                {
                                    "beats": [
                                        type(
                                            "Beat",
                                            (),
                                            {
                                                "id": "beat_1",
                                                "sequence": 0,
                                                "type": "teach",
                                                "topic": "Tema singolo",
                                                "content_points": [],
                                                "speaker_notes_md": None,
                                            },
                                        )()
                                    ]
                                },
                            )(),
                            "assessment": type("Assessment", (), {"questions": []})(),
                        },
                    )(),
                    type(
                        "Module",
                        (),
                        {
                            "id": "mod_2",
                            "sequence_order": 1,
                            "title": "Modulo fallback",
                            "transition_in": None,
                            "transition_out": None,
                            "intro_speaker_notes_md": None,
                            "objectives": [],
                            "skeleton": type(
                                "Skeleton",
                                (),
                                {
                                    "beats": [
                                        type(
                                            "Beat",
                                            (),
                                            {
                                                "id": "beat_2",
                                                "sequence": 0,
                                                "type": "teach",
                                                "topic": "Tema fallback",
                                                "content_points": [],
                                                "speaker_notes_md": None,
                                            },
                                        )(),
                                        type(
                                            "Beat",
                                            (),
                                            {
                                                "id": "beat_3",
                                                "sequence": 1,
                                                "type": "check",
                                                "topic": "Check fallback",
                                                "content_points": [],
                                                "speaker_notes_md": None,
                                            },
                                        )(),
                                    ]
                                },
                            )(),
                            "assessment": type("Assessment", (), {"questions": []})(),
                        },
                    )(),
                ],
                "generation_metadata": {},
            },
        )()
        normalized_module = _make_module(
            canonical_module_id="mod_1",
            content_json={
                "version": 1,
                "blocks": [
                    {"id": "p1", "type": "paragraph", "html": "Body only", "outer_tag": "p"},
                ],
            },
            overlay_ops_json=[
                {
                    "op": "replace_document",
                    "document_json": {
                        "version": 1,
                        "blocks": [
                            {"id": "p1", "type": "paragraph", "html": "Body only", "outer_tag": "p"}
                        ],
                    },
                }
            ],
        )
        fallback_module = _make_module(
            canonical_module_id="mod_2",
            content_json={
                "version": 1,
                "blocks": [
                    {
                        "id": "h1",
                        "type": "heading",
                        "level": 2,
                        "text": "Esercitazione — Nuova pratica",
                    },
                    {"id": "p1", "type": "paragraph", "html": "Scenario: X", "outer_tag": "p"},
                    {"id": "p2", "type": "paragraph", "html": "Compito: Y", "outer_tag": "p"},
                ],
            },
            overlay_ops_json=[
                {
                    "op": "replace_document",
                    "document_json": {
                        "version": 1,
                        "blocks": [
                            {
                                "id": "h1",
                                "type": "heading",
                                "level": 2,
                                "text": "Esercitazione — Nuova pratica",
                            },
                            {
                                "id": "p1",
                                "type": "paragraph",
                                "html": "Scenario: X",
                                "outer_tag": "p",
                            },
                            {
                                "id": "p2",
                                "type": "paragraph",
                                "html": "Compito: Y",
                                "outer_tag": "p",
                            },
                        ],
                    },
                }
            ],
        )

        editorial_view = build_transient_editorial_package(
            package, [normalized_module, fallback_module]
        )
        overrides = _build_render_only_module_overrides(editorial_view.render_only_fallbacks)

        assert "mod_1" not in overrides
        assert "mod_2" in overrides

    def test_build_render_only_module_overrides_skips_sparse_canonical_beat_patch(self):
        package = type(
            "Package",
            (),
            {
                "metadata": type("Meta", (), {"title": "Corso", "language": "it"})(),
                "course_opening": type(
                    "Opening", (), {"hook_content": "", "course_overview": ""}
                )(),
                "course_closing": type(
                    "Closing", (), {"summary_points": [], "next_steps": None, "closing_message": ""}
                )(),
                "glossary": [],
                "generation_metadata": {},
                "modules": [
                    type(
                        "Module",
                        (),
                        {
                            "id": "mod_1",
                            "sequence_order": 0,
                            "title": "Modulo canonico",
                            "transition_in": "Intro",
                            "transition_out": None,
                            "intro_speaker_notes_md": None,
                            "objectives": [],
                            "skeleton": type(
                                "Skeleton",
                                (),
                                {
                                    "beats": [
                                        type(
                                            "Beat",
                                            (),
                                            {
                                                "id": "beat_1",
                                                "sequence": 0,
                                                "type": "teach",
                                                "topic": "Tema originale",
                                                "content_points": [
                                                    type(
                                                        "Point",
                                                        (),
                                                        {
                                                            "point": "Punto originale",
                                                            "source_chunk_id": "",
                                                            "entity_ids": [],
                                                        },
                                                    )()
                                                ],
                                                "speaker_notes_md": None,
                                            },
                                        )(),
                                        type(
                                            "Beat",
                                            (),
                                            {
                                                "id": "beat_2",
                                                "sequence": 1,
                                                "type": "check",
                                                "topic": "Check originale",
                                                "question": "Domanda originale",
                                                "expected_answer": "Risposta originale",
                                                "content_points": [],
                                                "speaker_notes_md": None,
                                            },
                                        )(),
                                    ]
                                },
                            )(),
                            "assessment": type("Assessment", (), {"questions": []})(),
                        },
                    )(),
                ],
            },
        )()
        normalized_module = _make_module(
            canonical_module_id="mod_1",
            content_json={
                "version": 1,
                "blocks": [
                    {
                        "id": "h1",
                        "type": "heading",
                        "level": 2,
                        "text": "Check - Verifica aggiornata",
                    },
                    {"id": "c1", "type": "callout", "html": "Nuova domanda"},
                    {
                        "id": "p1",
                        "type": "paragraph",
                        "html": "<em>Risposta attesa:</em> Nuova risposta",
                        "outer_tag": "p",
                    },
                ],
            },
            overlay_ops_json=[
                {
                    "op": "replace_document",
                    "document_json": {
                        "version": 1,
                        "blocks": [
                            {
                                "id": "h1",
                                "type": "heading",
                                "level": 2,
                                "text": "Check - Verifica aggiornata",
                            },
                            {"id": "c1", "type": "callout", "html": "Nuova domanda"},
                            {
                                "id": "p1",
                                "type": "paragraph",
                                "html": "<em>Risposta attesa:</em> Nuova risposta",
                                "outer_tag": "p",
                            },
                        ],
                    },
                }
            ],
        )

        editorial_view = build_transient_editorial_package(package, [normalized_module])
        overrides = _build_render_only_module_overrides(editorial_view.render_only_fallbacks)

        assert overrides == {}

    def test_cover_page_excluded(self):
        material = _make_material()
        module = _make_module(material_id=material.id)
        preset = LAYOUT_PRESETS["editorial"]

        html = _build_full_html(material, [module], preset, include_cover=False)
        # CSS always defines .cover-page class; check for actual cover div
        assert '<div class="cover-page"' not in html

    def test_multiple_modules(self):
        material = _make_material()
        modules = [
            _make_module(material_id=material.id, order_index=0, title="Intro"),
            _make_module(material_id=material.id, order_index=1, title="Deep Dive"),
        ]
        preset = LAYOUT_PRESETS["editorial"]

        html = _build_full_html(material, modules, preset)
        assert "Intro" in html
        assert "Deep Dive" in html

    @pytest.mark.asyncio
    async def test_build_visual_asset_export_resolver_collects_beat_assets(self, monkeypatch):
        asset_ref = type(
            "Ref",
            (),
            {
                "document_image_asset_id": "img_001",
                "caption": "Schema DPI",
                "alt_text": "Schema DPI",
            },
        )()
        package = type(
            "Package",
            (),
            {
                "modules": [
                    type(
                        "Module",
                        (),
                        {
                            "skeleton": type(
                                "Skeleton",
                                (),
                                {"beats": [type("Beat", (), {"visual_assets": [asset_ref]})()]},
                            )()
                        },
                    )()
                ]
            },
        )()

        async def fake_resolve_visual_asset_refs(*, db, minio, refs_or_ids, include_bytes):  # noqa: ARG001
            assert include_bytes is True
            assert refs_or_ids == [asset_ref]
            return {
                "img_001": ResolvedVisualAsset(
                    document_image_asset_id="img_001",
                    image_id="raw_001",
                    source_document_id="doc_001",
                    page=1,
                    caption="Schema DPI",
                    alt_text="Schema DPI",
                    source_heading="DPI",
                    mime_type="image/png",
                    width=640,
                    height=360,
                    minio_path="images/schema.png",
                    bytes_data=b"png-bytes",
                )
            }

        monkeypatch.setattr(
            "backend.services.assembler.resolve_visual_asset_refs",
            fake_resolve_visual_asset_refs,
        )

        resolver = await _build_visual_asset_export_resolver(
            db=object(),
            minio_client=object(),
            package=package,
        )

        assert resolver is not None
        assert resolver.resolve(asset_ref).document_image_asset_id == "img_001"


class TestScormManifest:
    def test_manifest_scorm12(self):
        material = _make_material()
        modules = [
            _make_module(material_id=material.id, order_index=0, title="M1"),
            _make_module(material_id=material.id, order_index=1, title="M2"),
        ]

        xml = _build_scorm_manifest(material, modules, "1.2")
        assert '<?xml version="1.0"' in xml
        assert "<manifest" in xml
        assert "ADL SCORM" in xml
        assert "M1" in xml
        assert "M2" in xml
        assert "module_0.html" in xml
        assert "module_1.html" in xml

    def test_manifest_scorm2004(self):
        material = _make_material()
        modules = [
            _make_module(material_id=material.id, order_index=0, title="M1"),
        ]

        xml = _build_scorm_manifest(material, modules, "2004")
        assert "2004 4th Edition" in xml


class TestRenderScorm:
    def test_scorm_zip_valid(self):
        material = _make_material()
        modules = [
            _make_module(material_id=material.id, order_index=0, title="Module 1"),
            _make_module(material_id=material.id, order_index=1, title="Module 2"),
        ]
        preset = LAYOUT_PRESETS["editorial"]

        data = _render_scorm(material, modules, preset, "1.2")
        assert isinstance(data, bytes)
        assert len(data) > 0

        # Verify it's a valid zip
        buf = io.BytesIO(data)
        with zipfile.ZipFile(buf, "r") as zf:
            names = zf.namelist()
            assert "imsmanifest.xml" in names
            assert "module_0.html" in names
            assert "module_1.html" in names

            # Verify manifest content
            manifest = zf.read("imsmanifest.xml").decode("utf-8")
            assert "Module 1" in manifest

            # Verify HTML pages contain content
            page = zf.read("module_0.html").decode("utf-8")
            assert "<!DOCTYPE html>" in page
            assert "Hello World" in page

    def test_scorm2004_api_integration(self):
        material = _make_material()
        modules = [
            _make_module(material_id=material.id, order_index=0),
        ]
        preset = LAYOUT_PRESETS["editorial"]

        data = _render_scorm(material, modules, preset, "2004")
        buf = io.BytesIO(data)
        with zipfile.ZipFile(buf, "r") as zf:
            page = zf.read("module_0.html").decode("utf-8")
            assert "API_1484_11" in page  # SCORM 2004 API
