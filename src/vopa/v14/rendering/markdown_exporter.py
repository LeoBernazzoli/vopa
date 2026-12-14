"""Markdown exporter for CoursePackage."""

from __future__ import annotations

import os
from collections.abc import Iterable

from vopa.v14.models.enums import BeatType
from vopa.v14.models.runtime import CoursePackage
from vopa.v14.rendering.export_protocol import ExporterProtocol, ExportResult


class MarkdownExporter(ExporterProtocol):
    """Export CoursePackage to a readable Markdown document."""

    @property
    def format_name(self) -> str:
        return "markdown"

    def supported_options(self) -> dict[str, str]:
        return {"include_metadata": "Add YAML frontmatter with course metadata"}

    def export(self, package: CoursePackage, output_path: str, **options) -> ExportResult:
        include_metadata = bool(options.get("include_metadata", False))

        lines: list[str] = []
        if include_metadata:
            lines.extend(self._build_frontmatter(package))

        lines.append(f"# {package.metadata.title or 'Corso'}")
        lines.append("")
        lines.append(
            f"Durata stimata: **{package.metadata.estimated_duration_minutes} min**  ")
        lines.append(f"Moduli: **{package.metadata.total_modules}**  ")
        lines.append(f"Difficolta: **{self._enum_value(package.metadata.difficulty)}**")
        lines.append("")

        if package.course_opening.course_overview:
            lines.append("## Panoramica")
            lines.append(package.course_opening.course_overview)
            lines.append("")

        beat_count = 0
        for idx, module in enumerate(package.modules, start=1):
            lines.append(f"## Modulo {idx}: {module.title}")
            lines.append("")
            lines.append(f"Durata: {module.estimated_duration_minutes} minuti")
            if module.objectives:
                lines.append("Obiettivi:")
                for objective in module.objectives:
                    lines.append(f"- {objective.statement}")
            lines.append("")

            for beat in module.skeleton.beats:
                beat_count += 1
                beat_type = self._beat_type(beat.type)
                topic = beat.topic or "Senza titolo"
                lines.extend(self._render_beat(beat_type, topic, beat))

            if module.assessment and module.assessment.questions:
                lines.append("### Verifica")
                for q_idx, question in enumerate(module.assessment.questions, start=1):
                    lines.append(f"{q_idx}. {question.question_text}")
                lines.append("")

        lines.append("## Chiusura")
        for point in package.course_closing.summary_points:
            lines.append(f"- {point}")
        if package.course_closing.next_steps:
            lines.append(f"Prossimi passi: {package.course_closing.next_steps}")
        if package.course_closing.closing_message:
            lines.append(package.course_closing.closing_message)
        lines.append("")

        if package.glossary:
            lines.append("## Glossario")
            for entry in package.glossary:
                lines.append(f"- **{entry.term}**: {entry.definition}")
            lines.append("")

        markdown = "\n".join(lines).rstrip() + "\n"
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(markdown)

        metadata = {
            "n_modules": len(package.modules),
            "n_beats": beat_count,
            "has_glossary": bool(package.glossary),
            "has_assessment": any(
                module.assessment and module.assessment.questions
                for module in package.modules
            ),
        }

        return ExportResult(
            format=self.format_name,
            output_path=output_path,
            file_size_bytes=os.path.getsize(output_path),
            metadata=metadata,
        )

    def _build_frontmatter(self, package: CoursePackage) -> list[str]:
        return [
            "---",
            f'title: "{package.metadata.title or "Corso"}"',
            f"language: {package.metadata.language}",
            f"duration_minutes: {package.metadata.estimated_duration_minutes}",
            f"modules: {package.metadata.total_modules}",
            f"difficulty: {self._enum_value(package.metadata.difficulty)}",
            "---",
            "",
        ]

    def _render_beat(self, beat_type: BeatType, topic: str, beat) -> list[str]:
        lines: list[str] = []

        if beat_type == BeatType.TEACH:
            lines.append(f"### {topic}")
            for point in self._iter_content_points(beat.content_points):
                lines.append(f"- {point}")
            lines.append("")
            return lines

        if beat_type == BeatType.CHECK:
            lines.append(f"### Verifica: {topic}")
            if beat.question:
                lines.append(f"> {beat.question}")
            if beat.expected_answer:
                lines.append(f"*Risposta attesa:* {beat.expected_answer}")
            lines.append("")
            return lines

        if beat_type == BeatType.PRACTICE:
            lines.append(f"### Esercitazione: {topic}")
            if beat.scenario:
                lines.append(f"**Scenario**: {beat.scenario}")
            if beat.task:
                lines.append(f"**Compito**: {beat.task}")
            lines.append("")
            return lines

        if beat_type == BeatType.EXAMPLE:
            lines.append(f"### Esempio: {topic}")
            for point in self._iter_content_points(beat.content_points):
                lines.append(f"- {point}")
            lines.append("")
            return lines

        if beat_type == BeatType.HOOK:
            lines.append(f"### [Introduzione] {topic}")
            for point in self._iter_content_points(beat.content_points):
                lines.append(f"- {point}")
            lines.append("")
            return lines

        if beat_type == BeatType.RECAP:
            lines.append(f"### [Riepilogo] {topic}")
            for point in self._iter_content_points(beat.content_points):
                lines.append(f"- {point}")
            lines.append("")
            return lines

        if beat_type == BeatType.BRIDGE:
            lines.append(f"### [Collegamento] {topic}")
            for point in self._iter_content_points(beat.content_points):
                lines.append(f"- {point}")
            lines.append("")
            return lines

        lines.append(f"### {topic}")
        for point in self._iter_content_points(getattr(beat, "content_points", [])):
            lines.append(f"- {point}")
        lines.append("")
        return lines

    @staticmethod
    def _iter_content_points(content_points: Iterable) -> list[str]:
        values: list[str] = []
        for content in content_points or []:
            point = getattr(content, "point", "")
            if point:
                values.append(point)
        return values

    @staticmethod
    def _enum_value(value) -> str:
        if hasattr(value, "value"):
            return str(value.value)
        return str(value)

    @staticmethod
    def _beat_type(value) -> BeatType:
        if isinstance(value, BeatType):
            return value
        try:
            return BeatType(str(value))
        except Exception:
            return BeatType.TEACH


from vopa.v14.rendering.export_factory import register_exporter

try:
    register_exporter("markdown", MarkdownExporter)
except ValueError:
    pass
