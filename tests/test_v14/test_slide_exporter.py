"""Tests for V18 C1: slide exporter."""

import base64
import uuid
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from backend.models.material import MaterialModule
from backend.services.editorial_package_adapter import build_transient_editorial_package
from backend.services.visual_asset_resolver import InMemoryVisualAssetResolver, ResolvedVisualAsset
from vopa.v14.generation.assessment_identity import stable_assessment_question_id
from vopa.v14.models.enums import AssessmentStyle, BeatType, BloomLevel
from vopa.v14.models.runtime import (
    AssessmentQuestion,
    Beat,
    ContentPoint,
    ConversationSkeleton,
    CourseClosing,
    CourseModule,
    CoursePackage,
    ModuleAssessment,
    ModuleObjective,
    RuntimeMetadata,
    VisualAssetRef,
)
from vopa.v14.rendering.slide_exporter import SlideExporter

_PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO7Zl7kAAAAASUVORK5CYII="
)


def _make_test_package() -> CoursePackage:
    module1 = CourseModule(
        title="Modulo Sicurezza",
        estimated_duration_minutes=9,
        objectives=[ModuleObjective(statement="Capire HACCP", bloom_level=BloomLevel.UNDERSTAND)],
        skeleton=ConversationSkeleton(
            beats=[
                Beat(
                    type=BeatType.HOOK,
                    topic="Hook",
                    content_points=[ContentPoint(point="Introduzione")],
                ),
                Beat(
                    type=BeatType.TEACH,
                    topic="Teach",
                    content_points=[ContentPoint(point="Concetto 1")],
                ),
                Beat(
                    type=BeatType.CHECK,
                    topic="Check",
                    question="Domanda",
                    expected_answer="Risposta",
                ),
                Beat(
                    type=BeatType.PRACTICE,
                    topic="Practice",
                    scenario="Scenario",
                    task="Task",
                    success_criteria="Criterio",
                ),
                Beat(
                    type=BeatType.RECAP,
                    topic="Recap",
                    content_points=[ContentPoint(point="Riepilogo")],
                ),
            ]
        ),
        assessment=ModuleAssessment(
            type=AssessmentStyle.QUIZ,
            passing_score=0.7,
            questions=[
                AssessmentQuestion(
                    question_text="Q1",
                    evaluation={
                        "correct_answer_key_points": ["kp1"],
                        "common_wrong_answers": ["wrong1"],
                    },
                )
            ],
        ),
    )

    module2 = CourseModule(
        title="Modulo Qualita",
        estimated_duration_minutes=7,
        objectives=[ModuleObjective(statement="Applicare checklist", bloom_level=BloomLevel.APPLY)],
        skeleton=ConversationSkeleton(
            beats=[
                Beat(
                    type=BeatType.TEACH,
                    topic="Teach2",
                    content_points=[ContentPoint(point="Concetto 2")],
                ),
                Beat(
                    type=BeatType.EXAMPLE,
                    topic="Example2",
                    content_points=[ContentPoint(point="Esempio 2")],
                ),
            ]
        ),
        assessment=ModuleAssessment(
            type=AssessmentStyle.QUIZ,
            passing_score=0.7,
            questions=[
                AssessmentQuestion(
                    question_text="Q2", evaluation={"correct_answer_key_points": ["kp2"]}
                )
            ],
        ),
    )

    return CoursePackage(
        metadata=RuntimeMetadata(
            title="Corso Slide Test", language="it", estimated_duration_minutes=16, total_modules=2
        ),
        modules=[module1, module2],
        course_closing=CourseClosing(summary_points=["Sintesi finale"], closing_message="Fine"),
    )


def _slide_text(slide) -> str:
    chunks = []
    for shape in slide.shapes:
        if hasattr(shape, "text"):
            chunks.append(shape.text)
    return "\n".join(chunks)


def test_export_creates_pptx(tmp_path: Path) -> None:
    output = tmp_path / "course.pptx"
    result = SlideExporter().export(_make_test_package(), str(output))

    assert output.exists()
    prs = Presentation(str(output))
    assert len(prs.slides) > 0
    assert result.format == "slides"


def test_title_slide_contains_course_title(tmp_path: Path) -> None:
    output = tmp_path / "title.pptx"
    SlideExporter().export(_make_test_package(), str(output))
    prs = Presentation(str(output))

    assert "Corso Slide Test" in _slide_text(prs.slides[0])


def test_module_slides_present(tmp_path: Path) -> None:
    output = tmp_path / "modules.pptx"
    SlideExporter().export(_make_test_package(), str(output))
    prs = Presentation(str(output))

    all_text = "\n".join(_slide_text(slide) for slide in prs.slides)
    assert "Modulo 1: Modulo Sicurezza" in all_text
    assert "Modulo 2: Modulo Qualita" in all_text


def test_beat_slides_for_key_types(tmp_path: Path) -> None:
    output = tmp_path / "beats.pptx"
    SlideExporter().export(_make_test_package(), str(output))
    prs = Presentation(str(output))

    all_text = "\n".join(_slide_text(slide) for slide in prs.slides)
    assert "Spiegazione: Teach" in all_text
    assert "Verifica: Check" in all_text
    assert "Esercitazione: Practice" in all_text


def test_speaker_notes_present_for_teach_slide(tmp_path: Path) -> None:
    output = tmp_path / "notes.pptx"
    SlideExporter().export(_make_test_package(), str(output), include_speaker_notes=True)
    prs = Presentation(str(output))

    notes_text = [
        slide.notes_slide.notes_text_frame.text for slide in prs.slides if slide.has_notes_slide
    ]
    assert any(text is not None for text in notes_text)


def test_assessment_slides_present(tmp_path: Path) -> None:
    output = tmp_path / "assessment.pptx"
    SlideExporter().export(_make_test_package(), str(output), include_assessment=True)
    prs = Presentation(str(output))

    all_text = "\n".join(_slide_text(slide) for slide in prs.slides)
    assert "Verifica 1.1" in all_text
    assert "Verifica 2.1" in all_text


def test_module_render_overrides_replace_beat_slides(tmp_path: Path) -> None:
    output = tmp_path / "editorial_override.pptx"
    package = _make_test_package()
    override = {
        package.modules[0].id: {
            "slides": [
                {
                    "title": "Titolo editoriale",
                    "body": "Linea 1\n- Punto A\n- Punto B",
                }
            ],
            "speaker_notes_md": "Cue relatore modulo",
        }
    }

    SlideExporter().export(
        package,
        str(output),
        include_speaker_notes=True,
        module_render_overrides=override,
    )
    prs = Presentation(str(output))

    all_text = "\n".join(_slide_text(slide) for slide in prs.slides)
    notes_text = [
        slide.notes_slide.notes_text_frame.text for slide in prs.slides if slide.has_notes_slide
    ]

    assert "Titolo editoriale" in all_text
    assert "Concetto 1" not in all_text
    assert any("Cue relatore modulo" in text for text in notes_text)


def test_native_editorial_metadata_drives_title_and_module_intro(tmp_path: Path) -> None:
    output = tmp_path / "native_editorial.pptx"
    package = _make_test_package()
    package.course_opening.hook_content = "Hook editoriale"
    package.course_opening.course_overview = "Panoramica editoriale"
    package.modules[0].transition_in = "Intro editoriale"
    package.modules[0].transition_out = "Bridge editoriale"
    package.generation_metadata["editorial_export"] = {
        "modules": {
            package.modules[0].id: {
                "speaker_notes": {
                    "module_intro": "Cue modulo nativo",
                }
            }
        }
    }

    SlideExporter().export(package, str(output), include_speaker_notes=True)
    prs = Presentation(str(output))

    assert "Hook editoriale" in _slide_text(prs.slides[0])
    assert "Panoramica editoriale" in _slide_text(prs.slides[0])
    assert "Intro editoriale" in _slide_text(prs.slides[1])
    assert "Bridge editoriale" in _slide_text(prs.slides[1])
    assert "Cue modulo nativo" in prs.slides[1].notes_slide.notes_text_frame.text


def test_native_speaker_notes_fields_drive_intro_beat_and_assessment_slides(tmp_path: Path) -> None:
    output = tmp_path / "native_speaker_notes.pptx"
    package = _make_test_package()
    module = package.modules[0]
    module.intro_speaker_notes_md = "Cue intro nativa"
    module.skeleton.beats[0].speaker_notes_md = "Cue hook nativa"
    module.assessment.questions[0].speaker_notes_md = "Cue assessment nativa"
    package.generation_metadata["editorial_export"] = {
        "modules": {
            module.id: {
                "speaker_notes": {
                    "module_intro": "Cue legacy da ignorare",
                }
            }
        }
    }

    SlideExporter().export(package, str(output), include_speaker_notes=True)
    prs = Presentation(str(output))

    assert prs.slides[1].notes_slide.notes_text_frame.text == "Cue intro nativa"
    assert prs.slides[2].notes_slide.notes_text_frame.text == "Cue hook nativa"
    assert prs.slides[7].notes_slide.notes_text_frame.text == "Cue assessment nativa"


def test_legacy_assessment_stable_id_speaker_notes_flow_into_pptx(tmp_path: Path) -> None:
    output = tmp_path / "legacy_assessment_stable_id_notes.pptx"
    package = _make_test_package()
    module = package.modules[0]
    module.id = "mod_legacy"
    module.assessment.questions[0].id = "2afdb698-7cb7-4d3d-b504-8797caf905a7"
    stable_id = stable_assessment_question_id(module.id, module.assessment.questions[0])
    row = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id=module.id,
        order_index=99,
        speaker_notes_md=f"## Assessment: {stable_id}\nCue assessment legacy",
    )

    editorial_view = build_transient_editorial_package(package, [row])

    SlideExporter().export(editorial_view.package, str(output), include_speaker_notes=True)
    prs = Presentation(str(output))

    assert editorial_view.render_only_fallbacks == {}
    assert prs.slides[7].notes_slide.notes_text_frame.text == "Cue assessment legacy"


def test_slide_count_matches_metadata(tmp_path: Path) -> None:
    output = tmp_path / "count.pptx"
    result = SlideExporter().export(_make_test_package(), str(output))
    prs = Presentation(str(output))

    assert result.metadata["n_slides"] == len(prs.slides)


def test_no_assessment_reduces_slide_count(tmp_path: Path) -> None:
    output_with = tmp_path / "with_assessment.pptx"
    output_without = tmp_path / "without_assessment.pptx"

    SlideExporter().export(_make_test_package(), str(output_with), include_assessment=True)
    SlideExporter().export(_make_test_package(), str(output_without), include_assessment=False)

    prs_with = Presentation(str(output_with))
    prs_without = Presentation(str(output_without))
    assert len(prs_without.slides) < len(prs_with.slides)


def test_closing_slide_present(tmp_path: Path) -> None:
    output = tmp_path / "closing.pptx"
    SlideExporter().export(_make_test_package(), str(output))
    prs = Presentation(str(output))

    assert "Conclusione" in _slide_text(prs.slides[-1])


def test_file_size_under_two_mb(tmp_path: Path) -> None:
    output = tmp_path / "size.pptx"
    SlideExporter().export(_make_test_package(), str(output))

    assert output.stat().st_size < 2 * 1024 * 1024


def test_native_visual_asset_adds_extra_slide_after_the_beat(tmp_path: Path) -> None:
    output = tmp_path / "visual_asset.pptx"
    package = _make_test_package()
    target_beat = package.modules[0].skeleton.beats[1]
    target_beat.visual_assets = [
        VisualAssetRef(
            document_image_asset_id="img_001",
            caption="Schema DPI",
            alt_text="Schema DPI",
            selection_mode="manual",
        )
    ]
    resolver = InMemoryVisualAssetResolver(
        {
            "img_001": ResolvedVisualAsset(
                document_image_asset_id="img_001",
                image_id="raw_001",
                source_document_id="doc_001",
                page=2,
                caption="Schema DPI",
                alt_text="Schema DPI",
                source_heading="DPI",
                mime_type="image/png",
                width=640,
                height=360,
                minio_path="images/schema.png",
                bytes_data=_PNG_BYTES,
            )
        }
    )

    SlideExporter().export(
        package,
        str(output),
        visual_asset_resolver=resolver,
    )
    prs = Presentation(str(output))
    slide_texts = [_slide_text(slide) for slide in prs.slides]
    beat_index = next(
        index
        for index, text in enumerate(slide_texts)
        if "Spiegazione: Teach" in text and "Concetto 1" in text
    )
    image_slide = prs.slides[beat_index + 1]

    assert "Schema DPI" in _slide_text(image_slide)
    assert any(shape.shape_type == MSO_SHAPE_TYPE.PICTURE for shape in image_slide.shapes)
