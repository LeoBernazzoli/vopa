"""PPTX slide exporter for CoursePackage."""

from __future__ import annotations

import os
from io import BytesIO

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from vopa.v14.models.enums import BeatType
from vopa.v14.models.runtime import CoursePackage
from vopa.v14.rendering.export_factory import register_exporter
from vopa.v14.rendering.export_protocol import ExporterProtocol, ExportResult


class SlideExporter(ExporterProtocol):
    """Export CoursePackage to PPTX."""

    BEAT_COLORS = {
        BeatType.TEACH: RGBColor(0x34, 0x98, 0xDB),
        BeatType.EXAMPLE: RGBColor(0x27, 0xAE, 0x60),
        BeatType.CHECK: RGBColor(0xE6, 0x7E, 0x22),
        BeatType.PRACTICE: RGBColor(0x9B, 0x59, 0xB6),
        BeatType.RECAP: RGBColor(0x95, 0xA5, 0xA6),
        BeatType.HOOK: RGBColor(0x34, 0x98, 0xDB),
        BeatType.BRIDGE: RGBColor(0x7F, 0x8C, 0x8D),
    }
    DEFAULT_COLOR = RGBColor(0x2C, 0x3E, 0x50)

    @property
    def format_name(self) -> str:
        return "slides"

    def supported_options(self) -> dict[str, str]:
        return {
            "include_speaker_notes": "Add speaker notes (default: True)",
            "include_assessment": "Include assessment slides (default: True)",
        }

    def export(self, package: CoursePackage, output_path: str, **options) -> ExportResult:
        include_speaker_notes = bool(options.get("include_speaker_notes", True))
        include_assessment = bool(options.get("include_assessment", True))
        module_render_overrides = dict(options.get("module_render_overrides") or {})
        visual_asset_resolver = options.get("visual_asset_resolver")

        prs = Presentation()
        blank = prs.slide_layouts[6]

        # Title slide
        title_slide = prs.slides.add_slide(blank)
        self._add_title(title_slide, package.metadata.title or "Corso", size=34)
        subtitle_lines: list[str] = []
        if package.course_opening.hook_content:
            subtitle_lines.append(package.course_opening.hook_content)
        subtitle_lines.extend(
            [
                f"Durata: {package.metadata.estimated_duration_minutes} min",
                f"Moduli: {package.metadata.total_modules}",
                f"Difficolta: {self._enum_value(package.metadata.difficulty)}",
            ]
        )
        if package.course_opening.course_overview:
            subtitle_lines.extend(["", package.course_opening.course_overview])
        subtitle = "\n".join(subtitle_lines)
        self._add_body(title_slide, subtitle)
        if include_speaker_notes and package.course_opening.course_overview:
            self._set_notes(title_slide, package.course_opening.course_overview)

        # Modules and beats
        for idx, module in enumerate(package.modules, start=1):
            module_override = self._module_render_override(
                module_render_overrides,
                module,
                idx,
            )
            mod_slide = prs.slides.add_slide(blank)
            self._add_title(mod_slide, f"Modulo {idx}: {module.title}")
            obj_lines = [f"Durata: {module.estimated_duration_minutes} min"]
            if module.transition_in:
                obj_lines.extend(["", module.transition_in])
            obj_lines.extend(["", "Obiettivi:"])
            obj_lines.extend(f"- {objective.statement}" for objective in module.objectives)
            if module.transition_out:
                obj_lines.extend(["", "Transizione:", module.transition_out])
            self._add_body(mod_slide, "\n".join(obj_lines))
            if include_speaker_notes:
                intro_notes = self._module_intro_speaker_notes(package, module, idx)
                if not intro_notes and module_override is not None:
                    intro_notes = str(module_override.get("speaker_notes_md") or "").strip()
                if intro_notes:
                    self._set_notes(mod_slide, intro_notes)

            override_slides = list((module_override or {}).get("slides") or [])
            if override_slides:
                for slide_spec in override_slides:
                    slide = prs.slides.add_slide(blank)
                    self._add_accent_bar(slide, self.DEFAULT_COLOR)
                    title = str(slide_spec.get("title") or module.title or "Contenuto")
                    body = str(slide_spec.get("body") or "").strip()
                    self._add_title(slide, title)
                    self._add_body(slide, body or title)
                    if include_speaker_notes:
                        notes = str(slide_spec.get("speaker_notes_md") or "").strip()
                        if notes:
                            self._set_notes(slide, notes)
            else:
                for beat in module.skeleton.beats:
                    slide = prs.slides.add_slide(blank)
                    beat_type = self._beat_type(beat.type)
                    color = self.BEAT_COLORS.get(beat_type, self.DEFAULT_COLOR)
                    self._add_accent_bar(slide, color)

                    title = self._beat_title(beat_type, beat.topic)
                    self._add_title(slide, title)
                    body = self._beat_body(beat_type, beat)
                    self._add_body(slide, body)

                    if include_speaker_notes:
                        notes = str(getattr(beat, "speaker_notes_md", None) or "").strip()
                        if not notes:
                            notes = self._beat_notes(beat_type, beat)
                        if notes:
                            self._set_notes(slide, notes)
                    self._add_visual_asset_slide(
                        prs,
                        blank,
                        beat,
                        beat_type,
                        visual_asset_resolver,
                    )

            if include_assessment and module.assessment and module.assessment.questions:
                for q_idx, question in enumerate(module.assessment.questions, start=1):
                    q_slide = prs.slides.add_slide(blank)
                    self._add_title(q_slide, f"Verifica {idx}.{q_idx}")
                    options_lines = self._assessment_options(question)
                    body = question.question_text
                    if options_lines:
                        body += "\n\n" + "\n".join(f"- {opt}" for opt in options_lines)
                    self._add_body(q_slide, body)
                    if include_speaker_notes:
                        notes = str(getattr(question, "speaker_notes_md", None) or "").strip()
                        if not notes:
                            answer = "; ".join(
                                question.evaluation.get("correct_answer_key_points", [])
                            )
                            if answer:
                                notes = f"Risposta corretta: {answer}"
                        if notes:
                            self._set_notes(q_slide, notes)

        # Closing slide
        closing_slide = prs.slides.add_slide(blank)
        self._add_title(closing_slide, "Conclusione")
        closing_lines = [f"- {point}" for point in package.course_closing.summary_points]
        if package.course_closing.next_steps:
            closing_lines.append("")
            closing_lines.append(f"Prossimi passi: {package.course_closing.next_steps}")
        if package.course_closing.closing_message:
            closing_lines.append("")
            closing_lines.append(package.course_closing.closing_message)
        self._add_body(closing_slide, "\n".join(closing_lines))

        prs.save(output_path)

        return ExportResult(
            format=self.format_name,
            output_path=output_path,
            file_size_bytes=os.path.getsize(output_path),
            metadata={
                "n_slides": len(prs.slides),
                "n_modules": len(package.modules),
                "has_speaker_notes": include_speaker_notes,
                "has_assessment": include_assessment,
            },
        )

    @staticmethod
    def _module_intro_speaker_notes(package: CoursePackage, module, module_index: int) -> str:
        native_notes = str(getattr(module, "intro_speaker_notes_md", None) or "").strip()
        if native_notes:
            return native_notes
        editorial_export = dict(package.generation_metadata.get("editorial_export", {}) or {})
        modules = dict(editorial_export.get("modules", {}) or {})
        module_meta = (
            modules.get(module.id)
            or modules.get(str(module.id))
            or modules.get(module.sequence_order)
            or modules.get(str(module.sequence_order))
            or modules.get(module_index - 1)
            or modules.get(str(module_index - 1))
            or {}
        )
        notes = dict(module_meta.get("speaker_notes", {}) or {})
        return str(notes.get("module_intro") or "").strip()

    @staticmethod
    def _add_title(slide, text: str, size: int = 28):
        box = slide.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(9), Inches(1.2))
        tf = box.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        p.text = text
        p.font.size = Pt(size)
        p.font.bold = True
        p.alignment = PP_ALIGN.LEFT

    @staticmethod
    def _add_body(slide, text: str):
        box = slide.shapes.add_textbox(Inches(0.5), Inches(1.8), Inches(9), Inches(5.2))
        tf = box.text_frame
        tf.word_wrap = True
        tf.clear()
        p = tf.paragraphs[0]
        p.text = text
        p.font.size = Pt(18)
        p.alignment = PP_ALIGN.LEFT

    @staticmethod
    def _add_accent_bar(slide, color: RGBColor):
        shape = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE,
            Inches(0.5),
            Inches(1.55),
            Inches(9),
            Inches(0.08),
        )
        shape.fill.solid()
        shape.fill.fore_color.rgb = color
        shape.line.fill.background()

    @staticmethod
    def _set_notes(slide, text: str):
        notes = slide.notes_slide.notes_text_frame
        notes.text = text

    @staticmethod
    def _beat_title(beat_type: BeatType, topic: str) -> str:
        topic = topic or "Senza titolo"
        labels = {
            BeatType.HOOK: "Introduzione",
            BeatType.TEACH: "Spiegazione",
            BeatType.EXAMPLE: "Esempio",
            BeatType.CHECK: "Verifica",
            BeatType.PRACTICE: "Esercitazione",
            BeatType.RECAP: "Riepilogo",
            BeatType.BRIDGE: "Collegamento",
        }
        return f"{labels.get(beat_type, 'Contenuto')}: {topic}"

    @staticmethod
    def _beat_body(beat_type: BeatType, beat) -> str:
        if beat_type in {
            BeatType.TEACH,
            BeatType.EXAMPLE,
            BeatType.HOOK,
            BeatType.RECAP,
            BeatType.BRIDGE,
        }:
            points = [cp.point for cp in (beat.content_points or []) if getattr(cp, "point", "")]
            if not points:
                return beat.topic or "Nessun contenuto disponibile"
            return "\n".join(f"- {point}" for point in points)

        if beat_type == BeatType.CHECK:
            question = beat.question or "Domanda"
            expected = beat.expected_answer or ""
            return f"{question}\n\nRisposta attesa: {expected}" if expected else question

        if beat_type == BeatType.PRACTICE:
            lines = []
            if beat.scenario:
                lines.append(f"Scenario: {beat.scenario}")
            if beat.task:
                lines.append(f"Compito: {beat.task}")
            if beat.success_criteria:
                lines.append(f"Criteri di successo: {beat.success_criteria}")
            return "\n".join(lines) if lines else (beat.topic or "Esercitazione")

        return beat.topic or "Contenuto"

    @staticmethod
    def _beat_notes(beat_type: BeatType, beat) -> str:
        if beat_type == BeatType.CHECK:
            wrong = beat.wrong_answer_patterns or []
            wrong_lines = []
            for item in wrong[:3]:
                if isinstance(item, dict):
                    wrong_lines.append(item.get("pattern") or item.get("text") or "")
                else:
                    wrong_lines.append(str(item))
            wrong_lines = [w for w in wrong_lines if w]
            if wrong_lines:
                return "Errori comuni:\n" + "\n".join(f"- {w}" for w in wrong_lines)

        if beat_type == BeatType.PRACTICE and beat.success_criteria:
            return beat.success_criteria

        return ""

    def _add_visual_asset_slide(
        self,
        prs: Presentation,
        blank,
        beat,
        beat_type: BeatType,
        resolver,
    ) -> None:
        if resolver is None or not getattr(beat, "visual_assets", None):
            return
        try:
            resolved = resolver.resolve(beat.visual_assets[0])
        except Exception:
            return
        image_bytes = getattr(resolved, "bytes_data", None)
        if not image_bytes:
            return

        slide = prs.slides.add_slide(blank)
        color = self.BEAT_COLORS.get(beat_type, self.DEFAULT_COLOR)
        self._add_accent_bar(slide, color)
        title = resolved.caption or self._beat_title(beat_type, beat.topic)
        self._add_title(slide, title)
        if resolved.alt_text:
            self._add_body(slide, resolved.alt_text)
        image_stream = BytesIO(image_bytes)
        slide.shapes.add_picture(
            image_stream,
            Inches(0.8),
            Inches(1.9),
            width=Inches(8.4),
            height=Inches(4.5),
        )

    @staticmethod
    def _assessment_options(question) -> list[str]:
        evaluation = question.evaluation or {}
        correct = list(evaluation.get("correct_answer_key_points", []) or [])
        wrong = list(evaluation.get("common_wrong_answers", []) or [])

        options: list[str] = []
        if correct:
            options.append("; ".join(correct[:2]))
        for item in wrong[:3]:
            if isinstance(item, dict):
                options.append(item.get("pattern") or item.get("text") or "Distrattore")
            else:
                options.append(str(item))
        return [opt for opt in options if opt]

    @staticmethod
    def _module_render_override(
        module_render_overrides: dict,
        module,
        module_index: int,
    ) -> dict | None:
        return (
            module_render_overrides.get(module.id)
            or module_render_overrides.get(str(module.id))
            or module_render_overrides.get(module.sequence_order)
            or module_render_overrides.get(str(module.sequence_order))
            or module_render_overrides.get(module_index - 1)
            or module_render_overrides.get(str(module_index - 1))
        )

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


try:
    register_exporter("slides", SlideExporter)
except ValueError:
    pass
