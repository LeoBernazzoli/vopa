"""SCORM 1.2 exporter for CoursePackage."""

from __future__ import annotations

import io
from mimetypes import guess_extension
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from xml.dom import minidom

from vopa.v14.models.enums import BeatType
from vopa.v14.models.runtime import CoursePackage
from vopa.v14.rendering.export_protocol import ExportResult, ExporterProtocol


class SCORMExporter(ExporterProtocol):
    """Export CoursePackage to a SCORM 1.2 zip package."""

    def __init__(self, scorm_version: str = "1.2"):
        self.scorm_version = scorm_version

    @property
    def format_name(self) -> str:
        return "scorm"

    def supported_options(self) -> dict[str, str]:
        return {
            "include_assessment": "Include module assessments (default: True)",
            "theme": "Visual theme (default: 'default')",
        }

    def export(self, package: CoursePackage, output_path: str, **options) -> ExportResult:
        include_assessment = bool(options.get("include_assessment", True))
        module_render_overrides = dict(options.get("module_render_overrides") or {})
        visual_asset_resolver = options.get("visual_asset_resolver")
        rendered_modules: list[str] = []
        shared_assets: dict[str, bytes] = {}
        total_modules = len(package.modules)
        for i, module in enumerate(package.modules, start=1):
            html, module_assets = self._generate_module_html(
                module=module,
                module_index=i,
                total_modules=total_modules,
                package=package,
                include_assessment=include_assessment,
                module_override=self._module_render_override(
                    module_render_overrides,
                    module,
                    i,
                ),
                visual_asset_resolver=visual_asset_resolver,
            )
            rendered_modules.append(html)
            for asset_href, asset_bytes in module_assets.items():
                shared_assets.setdefault(asset_href, asset_bytes)

        manifest = self._generate_manifest(
            package,
            shared_asset_paths=list(shared_assets),
        )
        css = self._generate_css()
        scorm_js = self._generate_scorm_js()

        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("imsmanifest.xml", manifest)
            zf.writestr("css/style.css", css)
            zf.writestr("js/scorm_api.js", scorm_js)

            for asset_href, asset_bytes in shared_assets.items():
                zf.writestr(asset_href, asset_bytes)
            for i, html in enumerate(rendered_modules, start=1):
                zf.writestr(f"modules/module_{i}.html", html)

        with open(output_path, "wb") as f:
            f.write(buffer.getvalue())

        return ExportResult(
            format=self.format_name,
            output_path=output_path,
            file_size_bytes=os.path.getsize(output_path),
            metadata={
                "n_modules": len(package.modules),
                "n_scos": len(package.modules),
                "scorm_version": self.scorm_version,
                "has_assessment": include_assessment,
            },
        )

    def _generate_manifest(
        self,
        package: CoursePackage,
        *,
        shared_asset_paths: list[str] | None = None,
    ) -> str:
        ns_imscp = "http://www.imsproject.org/xsd/imscp_rootv1p1p2"
        ns_adlcp = "http://www.adlnet.org/xsd/adlcp_rootv1p2"
        ns_xsi = "http://www.w3.org/2001/XMLSchema-instance"

        ET.register_namespace("", ns_imscp)
        ET.register_namespace("adlcp", ns_adlcp)
        ET.register_namespace("xsi", ns_xsi)

        manifest = ET.Element(
            "manifest",
            {
                "identifier": f"manifest_{self._sanitize_identifier(package.metadata.title or 'course')}",
                "version": "1.0",
                "{%s}schemaLocation" % ns_xsi: (
                    f"{ns_imscp} imscp_rootv1p1p2.xsd "
                    f"{ns_adlcp} adlcp_rootv1p2.xsd"
                ),
            },
        )

        metadata = ET.SubElement(manifest, "metadata")
        ET.SubElement(metadata, "schema").text = "ADL SCORM"
        ET.SubElement(metadata, "schemaversion").text = self.scorm_version

        organizations = ET.SubElement(manifest, "organizations", {"default": "ORG1"})
        organization = ET.SubElement(organizations, "organization", {"identifier": "ORG1"})
        ET.SubElement(organization, "title").text = package.metadata.title or "Corso"

        resources = ET.SubElement(manifest, "resources")

        for i, module in enumerate(package.modules, start=1):
            item_attrib = {
                "identifier": f"ITEM_{i}",
                "identifierref": f"RES_{i}",
            }
            if i > 1:
                item_attrib["{%s}prerequisites" % ns_adlcp] = f'module_{i-1}="completed"'
            item = ET.SubElement(organization, "item", item_attrib)
            ET.SubElement(item, "title").text = module.title or f"Modulo {i}"

            passing = int(round((module.assessment.passing_score if module.assessment else 0.7) * 100))
            ET.SubElement(item, "{%s}masteryscore" % ns_adlcp).text = str(passing)

            resource = ET.SubElement(
                resources,
                "resource",
                {
                    "identifier": f"RES_{i}",
                    "type": "webcontent",
                    "{%s}scormtype" % ns_adlcp: "sco",
                    "href": f"modules/module_{i}.html",
                },
            )
            ET.SubElement(resource, "file", {"href": f"modules/module_{i}.html"})
            ET.SubElement(resource, "dependency", {"identifierref": "shared_resources"})

        shared = ET.SubElement(
            resources,
            "resource",
            {
                "identifier": "shared_resources",
                "type": "webcontent",
                "{%s}scormtype" % ns_adlcp: "asset",
            },
        )
        ET.SubElement(shared, "file", {"href": "css/style.css"})
        ET.SubElement(shared, "file", {"href": "js/scorm_api.js"})
        for asset_path in shared_asset_paths or []:
            ET.SubElement(shared, "file", {"href": asset_path})

        raw = ET.tostring(manifest, encoding="utf-8")
        pretty = minidom.parseString(raw).toprettyxml(indent="  ", encoding="utf-8")
        return pretty.decode("utf-8")

    def _generate_module_html(
        self,
        module,
        module_index: int,
        total_modules: int,
        package: CoursePackage,
        include_assessment: bool,
        module_override: dict | None = None,
        visual_asset_resolver=None,
    ) -> tuple[str, dict[str, bytes]]:
        title = module.title or f"Modulo {module_index}"
        objectives = "".join(f"<li>{obj.statement}</li>" for obj in module.objectives)
        intro_html = ""
        if module.transition_in:
            intro_html = (
                "<section class='module-transition module-transition-in'>"
                "<h2>Introduzione</h2>"
                f"<p>{self._escape_html(module.transition_in)}</p>"
                "</section>"
            )
        transition_out_html = ""
        if module.transition_out:
            transition_out_html = (
                "<section class='module-transition module-transition-out'>"
                "<h2>Transizione</h2>"
                f"<p>{self._escape_html(module.transition_out)}</p>"
                "</section>"
            )
        opening_html = ""
        if module_index == 1:
            opening_parts: list[str] = []
            if package.course_opening.hook_content:
                opening_parts.append(
                    "<section class='course-opening'>"
                    "<h2>Apertura del corso</h2>"
                    f"<p>{self._escape_html(package.course_opening.hook_content)}</p>"
                    "</section>"
                )
            if package.course_opening.course_overview:
                opening_parts.append(
                    "<section class='course-overview'>"
                    "<h2>Panoramica</h2>"
                    f"<p>{self._escape_html(package.course_opening.course_overview)}</p>"
                    "</section>"
                )
            opening_html = "".join(opening_parts)

        override_html = ""
        if module_override is not None:
            override_html = str(module_override.get("content_html") or "").strip()

        module_assets: dict[str, bytes] = {}
        if override_html:
            body_html = override_html
        else:
            beat_sections: list[str] = []
            check_counter = 0
            for beat in module.skeleton.beats:
                beat_type = self._beat_type(beat.type)
                topic = beat.topic or ""
                content_points = "".join(
                    f"<li>{self._escape_html(cp.point)}</li>"
                    for cp in (beat.content_points or [])
                    if getattr(cp, "point", "")
                )
                figure_html = self._beat_visual_asset_figure(
                    beat,
                    visual_asset_resolver,
                    module_assets,
                )

                if beat_type == BeatType.HOOK:
                    beat_sections.append(
                        f"<section class='beat beat-hook'><h3>Introduzione {self._escape_html(topic)}</h3><ul>{content_points}</ul>{figure_html}</section>"
                    )
                elif beat_type == BeatType.TEACH:
                    beat_sections.append(
                        f"<section class='beat beat-teach'><h3>{self._escape_html(topic)}</h3><ul>{content_points}</ul>{figure_html}</section>"
                    )
                elif beat_type == BeatType.EXAMPLE:
                    beat_sections.append(
                        f"<section class='beat beat-example'><h3>Esempio: {self._escape_html(topic)}</h3><ul>{content_points}</ul>{figure_html}</section>"
                    )
                elif beat_type == BeatType.CHECK:
                    check_counter += 1
                    question = self._escape_html(beat.question or "Domanda di verifica")
                    expected = self._escape_html(beat.expected_answer or "Risposta attesa")
                    beat_sections.append(
                        """
                        <section class='beat beat-check'>
                          <h3>Verifica</h3>
                          <div class='question'>{question}</div>
                          <input type='text' id='check_{idx}' placeholder='Scrivi la tua risposta'>
                          <button onclick='checkAnswer({idx})'>Verifica</button>
                          <div class='feedback' id='feedback_{idx}' style='display:none'>{expected}</div>
                          {figure_html}
                        </section>
                        """.format(
                            question=question,
                            idx=check_counter,
                            expected=expected,
                            figure_html=figure_html,
                        )
                    )
                elif beat_type == BeatType.PRACTICE:
                    scenario = self._escape_html(beat.scenario or "Scenario")
                    task = self._escape_html(beat.task or "Task")
                    beat_sections.append(
                        f"<section class='beat beat-practice'><h3>Esercitazione</h3><p><strong>Scenario:</strong> {scenario}</p><p><strong>Compito:</strong> {task}</p>{figure_html}</section>"
                    )
                elif beat_type == BeatType.RECAP:
                    beat_sections.append(
                        f"<section class='beat beat-recap'><h3>Riepilogo</h3><ul>{content_points}</ul>{figure_html}</section>"
                    )
                elif beat_type == BeatType.BRIDGE:
                    beat_sections.append(
                        f"<section class='beat beat-bridge'><h3>Collegamento</h3><ul>{content_points}</ul>{figure_html}</section>"
                    )
            body_html = intro_html + "".join(beat_sections) + transition_out_html

        assessment_html = ""
        if include_assessment and module.assessment and module.assessment.questions:
            question_blocks: list[str] = []
            for i, q in enumerate(module.assessment.questions, start=1):
                options = self._build_assessment_options(q)
                option_html = "".join(
                    f"<label><input type='radio' name='q{i}' value='{idx}'>{self._escape_html(opt)}</label><br>"
                    for idx, opt in enumerate(options)
                )
                question_blocks.append(
                    f"<div class='assessment-question'><p>{i}. {self._escape_html(q.question_text)}</p>{option_html}</div>"
                )

            assessment_html = (
                "<section class='assessment'><h3>Assessment modulo</h3>"
                + "".join(question_blocks)
                + "<button onclick='submitAssessment()'>Invia</button></section>"
            )

        closing_html = ""
        if module_index == total_modules:
            closing_sections: list[str] = []
            if package.course_closing.summary_points or package.course_closing.next_steps or package.course_closing.closing_message:
                closing_lines = "".join(
                    f"<li>{self._escape_html(point)}</li>"
                    for point in (package.course_closing.summary_points or [])
                )
                next_steps_html = (
                    f"<p><strong>Prossimi passi:</strong> {self._escape_html(package.course_closing.next_steps)}</p>"
                    if package.course_closing.next_steps
                    else ""
                )
                closing_message_html = (
                    f"<p>{self._escape_html(package.course_closing.closing_message)}</p>"
                    if package.course_closing.closing_message
                    else ""
                )
                closing_sections.append(
                    "<section class='course-closing'><h2>Chiusura del corso</h2>"
                    f"<ul>{closing_lines}</ul>{next_steps_html}{closing_message_html}</section>"
                )
            if package.glossary:
                glossary_items = "".join(
                    f"<li><strong>{self._escape_html(entry.term)}</strong>: {self._escape_html(entry.definition)}</li>"
                    for entry in package.glossary
                )
                closing_sections.append(
                    "<section class='course-glossary'><h2>Glossario essenziale</h2>"
                    f"<ul>{glossary_items}</ul></section>"
                )
            closing_html = "".join(closing_sections)

        nav_prev = (
            f"<a class='nav-link' href='module_{module_index-1}.html'>&laquo; Modulo precedente</a>"
            if module_index > 1
            else ""
        )
        nav_next = (
            f"<a class='nav-link' href='module_{module_index+1}.html'>Modulo successivo &raquo;</a>"
            if module_index < total_modules
            else ""
        )

        html = f"""<!doctype html>
<html lang='it'>
<head>
  <meta charset='utf-8'>
  <meta name='viewport' content='width=device-width, initial-scale=1'>
  <title>{self._escape_html(title)}</title>
  <link rel='stylesheet' href='../css/style.css'>
  <script src='../js/scorm_api.js'></script>
</head>
<body onload='initSCORM()' onunload='finishSCORM()'>
  <main class='container'>
    <header>
      <h1>{self._escape_html(title)}</h1>
      <p><strong>Durata:</strong> {module.estimated_duration_minutes} minuti</p>
      <h2>Obiettivi</h2>
      <ul>{objectives}</ul>
    </header>

    {opening_html}
    {body_html}

    {assessment_html}
    {closing_html}

    <footer class='module-nav'>
      {nav_prev}
      {nav_next}
    </footer>
  </main>
</body>
</html>
"""
        return html, module_assets

    def _generate_css(self) -> str:
        return """
body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif; background: #f6f7fb; color: #1f2937; }
.container { max-width: 900px; margin: 0 auto; background: white; padding: 24px; }
h1, h2, h3 { margin-top: 0; }
.beat { margin: 16px 0; padding: 12px 16px; border-left: 4px solid #d1d5db; background: #fff; }
.beat-hook { border-left-color: #3498db; }
.beat-teach { border-left-color: #2ecc71; }
.beat-example { border-left-color: #27ae60; background: #f0fff0; }
.beat-check { border-left-color: #e67e22; background: #fff8f0; }
.beat-practice { border-left-color: #9b59b6; background: #f8f0ff; }
.beat-recap { border-left-color: #95a5a6; }
.beat-bridge { border-left-color: #7f8c8d; }
.beat-figure { margin: 12px 0 0; }
.beat-figure img { max-width: 100%; border-radius: 8px; display: block; }
.beat-figure figcaption { font-size: 12px; color: #6b7280; margin-top: 6px; }
.assessment { margin-top: 24px; padding: 16px; border: 1px solid #d1d5db; border-radius: 8px; }
.module-transition, .course-opening, .course-overview, .course-closing, .course-glossary { margin: 16px 0; padding: 12px 16px; background: #f9fafb; border-radius: 8px; }
.module-nav { margin-top: 24px; display: flex; justify-content: space-between; }
.nav-link { color: #2563eb; text-decoration: none; }
button { background: #2563eb; color: #fff; border: 0; padding: 8px 14px; border-radius: 6px; cursor: pointer; }
input[type='text'] { width: 100%; max-width: 500px; padding: 8px; margin: 8px 0; }
""".strip()

    def _beat_visual_asset_figure(self, beat, resolver, asset_map: dict[str, bytes]) -> str:
        if resolver is None or not getattr(beat, "visual_assets", None):
            return ""
        try:
            resolved = resolver.resolve(beat.visual_assets[0])
        except Exception:
            return ""
        if not getattr(resolved, "bytes_data", None):
            return ""

        asset_href = self._visual_asset_href(resolved)
        asset_map.setdefault(asset_href, resolved.bytes_data)
        caption = (
            f"<figcaption>{self._escape_html(resolved.caption)}</figcaption>"
            if resolved.caption
            else ""
        )
        return (
            "<figure class='beat-figure'>"
            f"<img src='../{asset_href}' alt='{self._escape_html(resolved.alt_text or '')}'>"
            f"{caption}"
            "</figure>"
        )

    @staticmethod
    def _visual_asset_href(resolved_asset) -> str:
        ext = guess_extension(resolved_asset.mime_type or "") or ".png"
        return f"assets/images/{resolved_asset.document_image_asset_id}{ext}"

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

    def _generate_scorm_js(self) -> str:
        return """
var _api = null;
function findAPI(win) {
  var tries = 0;
  while ((win != null) && (tries < 10)) {
    if (win.API != null) return win.API;
    tries++;
    win = win.parent;
  }
  return null;
}
function initSCORM() {
  _api = findAPI(window);
  if (_api) {
    _api.LMSInitialize("");
    _api.LMSSetValue("cmi.core.lesson_status", "incomplete");
    _api.LMSCommit("");
  }
}
function finishSCORM() {
  if (_api) {
    _api.LMSFinish("");
  }
}
function setScore(score) {
  if (!_api) return;
  _api.LMSSetValue("cmi.core.score.raw", String(score));
  _api.LMSSetValue("cmi.core.score.min", "0");
  _api.LMSSetValue("cmi.core.score.max", "100");
  _api.LMSCommit("");
}
function setCompleted() {
  if (!_api) return;
  _api.LMSSetValue("cmi.core.lesson_status", "completed");
  _api.LMSCommit("");
}
function checkAnswer(n) {
  var feedback = document.getElementById("feedback_" + n);
  if (feedback) feedback.style.display = "block";
}
function submitAssessment() {
  setScore(100);
  setCompleted();
  alert("Assessment inviato");
}
""".strip()

    def _build_assessment_options(self, question) -> list[str]:
        eval_data = getattr(question, "evaluation", {}) or {}
        key_points = list(eval_data.get("correct_answer_key_points", []) or [])
        wrong_answers = list(eval_data.get("common_wrong_answers", []) or [])

        correct = "; ".join(key_points[:2]).strip() or "Risposta corretta"
        distractors: list[str] = []
        for wrong in wrong_answers[:3]:
            if isinstance(wrong, dict):
                value = wrong.get("pattern") or wrong.get("text") or "Risposta non corretta"
            else:
                value = str(wrong)
            distractors.append(value)

        while len(distractors) < 2:
            distractors.append("Opzione alternativa")

        return [correct] + distractors[:3]

    @staticmethod
    def _sanitize_identifier(text: str) -> str:
        cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", text.strip())
        cleaned = re.sub(r"_+", "_", cleaned).strip("_")
        return cleaned or "item"

    @staticmethod
    def _escape_html(value: str) -> str:
        return (
            str(value)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
            .replace("'", "&#39;")
        )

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
    register_exporter("scorm", SCORMExporter)
except ValueError:
    pass
