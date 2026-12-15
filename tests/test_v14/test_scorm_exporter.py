"""Tests for V18 B1: SCORM exporter core."""

import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from backend.services.visual_asset_resolver import InMemoryVisualAssetResolver, ResolvedVisualAsset
from vopa.v14.models.ckb import GlossaryEntry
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
from vopa.v14.rendering.scorm_exporter import SCORMExporter


def _make_test_package() -> CoursePackage:
    module1 = CourseModule(
        title="Modulo Uno",
        estimated_duration_minutes=10,
        objectives=[ModuleObjective(statement="Obj 1", bloom_level=BloomLevel.UNDERSTAND)],
        skeleton=ConversationSkeleton(
            beats=[
                Beat(
                    type=BeatType.HOOK, topic="Hook", content_points=[ContentPoint(point="Intro")]
                ),
                Beat(
                    type=BeatType.TEACH,
                    topic="Teach",
                    content_points=[ContentPoint(point="Spiegazione")],
                ),
                Beat(
                    type=BeatType.EXAMPLE,
                    topic="Example",
                    content_points=[ContentPoint(point="Esempio")],
                ),
                Beat(
                    type=BeatType.CHECK,
                    topic="Check",
                    question="Domanda?",
                    expected_answer="Risposta",
                ),
                Beat(type=BeatType.PRACTICE, topic="Practice", scenario="Scenario", task="Task"),
                Beat(
                    type=BeatType.RECAP,
                    topic="Recap",
                    content_points=[ContentPoint(point="Riepilogo")],
                ),
            ]
        ),
        assessment=ModuleAssessment(
            type=AssessmentStyle.QUIZ,
            passing_score=0.8,
            questions=[
                AssessmentQuestion(
                    question_text="Q1",
                    bloom_level=BloomLevel.REMEMBER,
                    evaluation={
                        "correct_answer_key_points": ["kp1", "kp2"],
                        "common_wrong_answers": ["wrong1", "wrong2"],
                    },
                ),
                AssessmentQuestion(
                    question_text="Q2",
                    bloom_level=BloomLevel.UNDERSTAND,
                    evaluation={
                        "correct_answer_key_points": ["kp3"],
                        "common_wrong_answers": ["wrong3"],
                    },
                ),
            ],
        ),
    )

    module2 = CourseModule(
        title="Modulo Due",
        estimated_duration_minutes=8,
        objectives=[ModuleObjective(statement="Obj 2", bloom_level=BloomLevel.APPLY)],
        skeleton=ConversationSkeleton(
            beats=[
                Beat(
                    type=BeatType.TEACH,
                    topic="Teach 2",
                    content_points=[ContentPoint(point="Spiegazione 2")],
                ),
                Beat(
                    type=BeatType.CHECK,
                    topic="Check 2",
                    question="Domanda2?",
                    expected_answer="Risposta2",
                ),
            ]
        ),
        assessment=ModuleAssessment(
            type=AssessmentStyle.QUIZ,
            passing_score=0.7,
            questions=[
                AssessmentQuestion(
                    question_text="Q3",
                    bloom_level=BloomLevel.APPLY,
                    evaluation={"correct_answer_key_points": ["kp4"]},
                )
            ],
        ),
    )

    return CoursePackage(
        metadata=RuntimeMetadata(
            title="Corso Test SCORM", language="it", estimated_duration_minutes=18, total_modules=2
        ),
        modules=[module1, module2],
        course_closing=CourseClosing(summary_points=["Fine"]),
        glossary=[GlossaryEntry(term="HACCP", definition="Sistema", entity_id="e1")],
    )


def _read_zip_text(zip_path: Path, member: str) -> str:
    with zipfile.ZipFile(zip_path, "r") as zf:
        return zf.read(member).decode("utf-8")


def test_export_creates_zip(tmp_path: Path) -> None:
    output = tmp_path / "course_scorm.zip"
    result = SCORMExporter().export(_make_test_package(), str(output))

    assert output.exists()
    assert zipfile.is_zipfile(output)
    assert result.format == "scorm"


def test_manifest_present(tmp_path: Path) -> None:
    output = tmp_path / "manifest.zip"
    SCORMExporter().export(_make_test_package(), str(output))
    with zipfile.ZipFile(output, "r") as zf:
        assert "imsmanifest.xml" in zf.namelist()


def test_manifest_valid_xml(tmp_path: Path) -> None:
    output = tmp_path / "xml.zip"
    SCORMExporter().export(_make_test_package(), str(output))
    manifest = _read_zip_text(output, "imsmanifest.xml")

    root = ET.fromstring(manifest)
    assert root.tag.endswith("manifest")


def test_manifest_structure(tmp_path: Path) -> None:
    output = tmp_path / "structure.zip"
    SCORMExporter().export(_make_test_package(), str(output))
    manifest = _read_zip_text(output, "imsmanifest.xml")

    root = ET.fromstring(manifest)

    org = root.find(".//organizations/organization")
    assert org is not None
    items = root.findall(".//organizations/organization/item")
    resources = root.findall(".//resources/resource")
    assert len(items) == 2
    assert len(resources) >= 3


def test_module_html_present(tmp_path: Path) -> None:
    output = tmp_path / "modules.zip"
    SCORMExporter().export(_make_test_package(), str(output))

    with zipfile.ZipFile(output, "r") as zf:
        names = set(zf.namelist())
    assert "modules/module_1.html" in names
    assert "modules/module_2.html" in names


def test_beat_types_rendered_in_module_html(tmp_path: Path) -> None:
    output = tmp_path / "beats.zip"
    SCORMExporter().export(_make_test_package(), str(output))
    html = _read_zip_text(output, "modules/module_1.html")

    assert "beat-teach" in html
    assert "beat-check" in html
    assert "beat-practice" in html
    assert "beat-example" in html


def test_css_present(tmp_path: Path) -> None:
    output = tmp_path / "css.zip"
    SCORMExporter().export(_make_test_package(), str(output))
    with zipfile.ZipFile(output, "r") as zf:
        assert "css/style.css" in zf.namelist()


def test_js_present(tmp_path: Path) -> None:
    output = tmp_path / "js.zip"
    SCORMExporter().export(_make_test_package(), str(output))
    with zipfile.ZipFile(output, "r") as zf:
        assert "js/scorm_api.js" in zf.namelist()


def test_mastery_score_in_manifest(tmp_path: Path) -> None:
    output = tmp_path / "mastery.zip"
    SCORMExporter().export(_make_test_package(), str(output))
    manifest = _read_zip_text(output, "imsmanifest.xml")

    assert "masteryscore" in manifest


def test_prerequisites_for_second_module(tmp_path: Path) -> None:
    output = tmp_path / "prereq.zip"
    SCORMExporter().export(_make_test_package(), str(output))
    manifest = _read_zip_text(output, "imsmanifest.xml")

    assert "module_1=&quot;completed&quot;" in manifest


def test_assessment_disabled_removes_assessment_section(tmp_path: Path) -> None:
    output = tmp_path / "no_assessment.zip"
    SCORMExporter().export(_make_test_package(), str(output), include_assessment=False)
    html = _read_zip_text(output, "modules/module_1.html")

    assert "assessment" not in html.lower()


def test_module_render_overrides_replace_module_body(tmp_path: Path) -> None:
    output = tmp_path / "editorial_override.zip"
    package = _make_test_package()
    override = {
        package.modules[0].id: {
            "content_html": "<section class='editorial'><h3>Titolo editoriale</h3><p>Contenuto aggiornato</p></section>",
        }
    }

    SCORMExporter().export(
        package,
        str(output),
        module_render_overrides=override,
    )
    html = _read_zip_text(output, "modules/module_1.html")

    assert "Titolo editoriale" in html
    assert "Contenuto aggiornato" in html
    assert "beat-teach" not in html


def test_native_package_sections_render_opening_transitions_and_closing(tmp_path: Path) -> None:
    output = tmp_path / "native_sections.zip"
    package = _make_test_package()
    package.course_opening.hook_content = "Hook editoriale"
    package.course_opening.course_overview = "Panoramica editoriale"
    package.modules[0].transition_in = "Intro modulo editoriale"
    package.modules[0].transition_out = "Transizione modulo editoriale"
    package.course_closing.summary_points = ["Sintesi editoriale"]
    package.course_closing.next_steps = "Step successivo"
    package.course_closing.closing_message = "Chiusura editoriale"
    package.glossary = [
        GlossaryEntry(term="Policy", definition="Definizione editoriale", entity_id="g2")
    ]

    SCORMExporter().export(package, str(output))
    first_html = _read_zip_text(output, "modules/module_1.html")
    second_html = _read_zip_text(output, "modules/module_2.html")

    assert "Hook editoriale" in first_html
    assert "Panoramica editoriale" in first_html
    assert "Intro modulo editoriale" in first_html
    assert "Transizione modulo editoriale" in first_html
    assert "Sintesi editoriale" in second_html
    assert "Step successivo" in second_html
    assert "Chiusura editoriale" in second_html
    assert "Definizione editoriale" in second_html


def test_export_result_metadata(tmp_path: Path) -> None:
    output = tmp_path / "meta.zip"
    result = SCORMExporter().export(_make_test_package(), str(output))

    assert result.metadata["n_modules"] == 2
    assert result.metadata["n_scos"] == 2
    assert result.metadata["scorm_version"] == "1.2"


def test_native_visual_asset_renders_inline_figure_and_includes_shared_asset(
    tmp_path: Path,
) -> None:
    output = tmp_path / "visual_asset.zip"
    package = _make_test_package()
    package.modules[0].skeleton.beats[1].visual_assets = [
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
                bytes_data=b"png-bytes",
            )
        }
    )

    SCORMExporter().export(
        package,
        str(output),
        visual_asset_resolver=resolver,
    )

    html = _read_zip_text(output, "modules/module_1.html")
    manifest = _read_zip_text(output, "imsmanifest.xml")
    with zipfile.ZipFile(output, "r") as zf:
        assert "assets/images/img_001.png" in zf.namelist()

    assert "beat-figure" in html
    assert "../assets/images/img_001.png" in html
    assert "Schema DPI" in html
    assert "assets/images/img_001.png" in manifest
