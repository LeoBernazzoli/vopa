"""Tests for V18 A2: markdown exporter."""

from pathlib import Path

from vopa.v14.models.ckb import GlossaryEntry
from vopa.v14.models.enums import AssessmentStyle, BeatType, BloomLevel, HookType
from vopa.v14.models.runtime import (
    AssessmentQuestion,
    Beat,
    ContentPoint,
    ConversationSkeleton,
    CourseClosing,
    CourseModule,
    CourseOpening,
    CoursePackage,
    LearnerContext,
    ModuleAssessment,
    ModuleObjective,
    RetrievalContext,
    RuntimeMetadata,
)
from vopa.v14.rendering.markdown_exporter import MarkdownExporter


def _make_test_package() -> CoursePackage:
    module1 = CourseModule(
        title="Introduzione HACCP",
        estimated_duration_minutes=10,
        retrieval_context=RetrievalContext(primary_entity_ids=["e1"], primary_chunk_ids=["c1"]),
        objectives=[
            ModuleObjective(
                statement="Comprendere i principi HACCP",
                bloom_level=BloomLevel.UNDERSTAND,
                entity_ids=["e1"],
            )
        ],
        skeleton=ConversationSkeleton(
            beats=[
                Beat(
                    sequence=0,
                    type=BeatType.HOOK,
                    topic="Perché HACCP",
                    content_points=[ContentPoint(point="Immagina una cucina professionale.")],
                ),
                Beat(
                    sequence=1,
                    type=BeatType.TEACH,
                    topic="Principi base",
                    content_points=[
                        ContentPoint(point="HACCP previene i rischi alimentari."),
                        ContentPoint(point="I CCP sono punti critici di controllo."),
                    ],
                ),
                Beat(
                    sequence=2,
                    type=BeatType.EXAMPLE,
                    topic="Esempio reale",
                    content_points=[ContentPoint(point="Controllo temperatura frigorifero.")],
                ),
                Beat(
                    sequence=3,
                    type=BeatType.CHECK,
                    topic="Domanda rapida",
                    question="Qual e il primo principio HACCP?",
                    expected_answer="Analisi dei pericoli",
                ),
                Beat(
                    sequence=4,
                    type=BeatType.PRACTICE,
                    topic="Applicazione",
                    scenario="Ristorante con rischio contaminazione",
                    task="Identifica un CCP",
                    success_criteria="Individua almeno un punto critico realistico",
                ),
                Beat(
                    sequence=5,
                    type=BeatType.RECAP,
                    topic="Riepilogo",
                    content_points=[ContentPoint(point="HACCP = prevenzione e controllo")],
                ),
            ]
        ),
        assessment=ModuleAssessment(
            type=AssessmentStyle.QUIZ,
            passing_score=0.7,
            questions=[
                AssessmentQuestion(
                    question_text="Cosa significa HACCP?",
                    bloom_level=BloomLevel.REMEMBER,
                    evaluation={"correct_answer_key_points": ["analisi", "controllo"]},
                )
            ],
        ),
    )

    module2 = CourseModule(
        title="Procedure operative",
        estimated_duration_minutes=8,
        objectives=[
            ModuleObjective(statement="Applicare la verifica", bloom_level=BloomLevel.APPLY)
        ],
        skeleton=ConversationSkeleton(
            beats=[
                Beat(
                    sequence=0,
                    type=BeatType.TEACH,
                    topic="Checklist",
                    content_points=[ContentPoint(point="Usa checklist giornaliera.")],
                ),
                Beat(
                    sequence=1,
                    type=BeatType.BRIDGE,
                    topic="Collegamento al modulo successivo",
                    content_points=[ContentPoint(point="Passiamo al monitoraggio continuo.")],
                ),
            ]
        ),
        assessment=ModuleAssessment(type=AssessmentStyle.MIXED, passing_score=0.7, questions=[]),
    )

    return CoursePackage(
        output_format="full_course",
        metadata=RuntimeMetadata(
            title="Corso HACCP",
            language="it",
            estimated_duration_minutes=18,
            total_modules=2,
        ),
        learner_context=LearnerContext(role="operatore"),
        course_opening=CourseOpening(
            hook_type=HookType.SCENARIO,
            course_overview="Panoramica del sistema HACCP",
        ),
        course_closing=CourseClosing(
            summary_points=["Controlla i CCP", "Documenta le verifiche"],
            closing_message="Ottimo lavoro",
            next_steps="Applica la checklist",
        ),
        modules=[module1, module2],
        glossary=[GlossaryEntry(term="HACCP", definition="Sistema di controllo", entity_id="e1")],
    )


def test_basic_export(tmp_path: Path) -> None:
    exporter = MarkdownExporter()
    package = _make_test_package()
    output = tmp_path / "course.md"

    result = exporter.export(package, str(output))

    assert output.exists()
    assert output.read_text(encoding="utf-8").strip() != ""
    assert result.format == "markdown"
    assert result.file_size_bytes > 0
    assert result.metadata["n_modules"] == 2


def test_multiple_modules_titles_present(tmp_path: Path) -> None:
    output = tmp_path / "modules.md"
    MarkdownExporter().export(_make_test_package(), str(output))
    content = output.read_text(encoding="utf-8")

    assert "## Modulo 1: Introduzione HACCP" in content
    assert "## Modulo 2: Procedure operative" in content


def test_all_beat_types_rendered(tmp_path: Path) -> None:
    output = tmp_path / "beats.md"
    MarkdownExporter().export(_make_test_package(), str(output))
    content = output.read_text(encoding="utf-8")

    assert "### Principi base" in content  # TEACH
    assert "### Verifica: Domanda rapida" in content  # CHECK
    assert "### Esercitazione: Applicazione" in content  # PRACTICE
    assert "### Esempio: Esempio reale" in content  # EXAMPLE


def test_assessment_included(tmp_path: Path) -> None:
    output = tmp_path / "assessment.md"
    MarkdownExporter().export(_make_test_package(), str(output))
    content = output.read_text(encoding="utf-8")

    assert "### Verifica" in content
    assert "Cosa significa HACCP?" in content


def test_glossary_present(tmp_path: Path) -> None:
    output = tmp_path / "glossary.md"
    MarkdownExporter().export(_make_test_package(), str(output))
    content = output.read_text(encoding="utf-8")

    assert "## Glossario" in content
    assert "**HACCP**" in content


def test_frontmatter_when_enabled(tmp_path: Path) -> None:
    output = tmp_path / "frontmatter.md"
    MarkdownExporter().export(
        _make_test_package(),
        str(output),
        include_metadata=True,
    )
    content = output.read_text(encoding="utf-8")

    assert content.startswith("---\n")
    assert 'title: "Corso HACCP"' in content
    assert "modules: 2" in content
