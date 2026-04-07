"""V18 D1 E2E tests: ingest -> generate -> export."""

from __future__ import annotations

import json
from pathlib import Path
import time
import zipfile

import pytest
from pptx import Presentation

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.factory import create_generation_pipeline, create_ingestion_pipeline
from vopa.v14.models.config import Audience, CourseConfig, Scope, ScopeDocument, Structure
from vopa.v14.models.enums import DocumentPriority, Seniority
from vopa.v14.models.runtime import CoursePackage
from vopa.v14.rendering.export_factory import get_exporter
from vopa.v14.rendering.scorm_validator import SCORMValidator

import vopa.v14.rendering.markdown_exporter  # noqa: F401
import vopa.v14.rendering.scorm_exporter  # noqa: F401
import vopa.v14.rendering.slide_exporter  # noqa: F401

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _make_config(doc_ids: list[str], output_format: str = "full_course") -> CourseConfig:
    return CourseConfig(
        title="Test Export Course",
        language="it",
        audience=Audience(
            role="operatore",
            seniority=Seniority.ENTRY,
            learning_context="formazione interna",
        ),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id=doc_id, priority=DocumentPriority.PRIMARY)
                for doc_id in doc_ids
            ]
        ),
        structure=Structure(
            max_modules=3,
            target_duration_minutes=25,
        ),
        output_format=output_format,
    )


@pytest.fixture(scope="module")
def generated_packages(tmp_path_factory):
    """Ingest fixture docs and generate full/summary packages once per module."""
    ckb = CompanyKnowledgeBase()
    ingest = create_ingestion_pipeline(ckb=ckb)

    doc_ids: list[str] = []
    for fixture_name, title in [
        ("doc_haccp.md", "HACCP"),
        ("doc_sicurezza.md", "Sicurezza"),
        ("doc_qualita.md", "Qualita"),
    ]:
        text = (FIXTURES_DIR / fixture_name).read_text(encoding="utf-8")
        doc = ingest.ingest_text(text, title=title)
        doc_ids.append(doc.id)

    gen = create_generation_pipeline(ckb=ckb)
    full_package = gen.generate(_make_config(doc_ids, output_format="full_course"))
    summary_package = gen.generate(_make_config(doc_ids, output_format="summary"))

    assert hasattr(full_package, "modules")
    assert hasattr(summary_package, "modules")
    assert len(full_package.modules) > 0
    assert len(summary_package.modules) > 0

    return {
        "workdir": tmp_path_factory.mktemp("v18_e2e"),
        "full": full_package,
        "summary": summary_package,
    }


def test_markdown_export_e2e(generated_packages) -> None:
    package = generated_packages["full"]
    output = generated_packages["workdir"] / "course.md"

    result = get_exporter("markdown").export(package, str(output))

    assert output.exists()
    assert output.stat().st_size > 0
    content = output.read_text(encoding="utf-8")
    assert package.metadata.title in content
    assert "## Modulo" in content
    assert result.format == "markdown"


def test_scorm_export_e2e(generated_packages) -> None:
    package = generated_packages["full"]
    output = generated_packages["workdir"] / "course_scorm.zip"

    get_exporter("scorm").export(package, str(output))

    assert output.exists()
    assert zipfile.is_zipfile(output)
    with zipfile.ZipFile(output, "r") as zf:
        names = set(zf.namelist())
    assert "imsmanifest.xml" in names
    assert any(name.startswith("modules/module_") and name.endswith(".html") for name in names)


def test_scorm_validation_e2e(generated_packages) -> None:
    package = generated_packages["full"]
    output = generated_packages["workdir"] / "course_scorm_validated.zip"

    get_exporter("scorm").export(package, str(output))
    result = SCORMValidator().validate(str(output))

    assert result.valid is True
    assert result.errors == []


def test_slides_export_e2e(generated_packages) -> None:
    package = generated_packages["full"]
    output = generated_packages["workdir"] / "course_slides.pptx"

    get_exporter("slides").export(package, str(output))

    assert output.exists()
    prs = Presentation(str(output))
    assert len(prs.slides) >= 3


def test_multi_profile_export(generated_packages) -> None:
    full_package = generated_packages["full"]
    summary_package = generated_packages["summary"]
    workdir = generated_packages["workdir"]

    full_md = workdir / "full_course.md"
    summary_md = workdir / "summary.md"
    get_exporter("markdown").export(full_package, str(full_md))
    get_exporter("markdown").export(summary_package, str(summary_md))

    assert full_md.exists()
    assert summary_md.exists()
    assert summary_md.stat().st_size <= full_md.stat().st_size


def test_export_from_json(generated_packages) -> None:
    package = generated_packages["full"]
    workdir = generated_packages["workdir"]
    json_path = workdir / "package.json"
    json_path.write_text(json.dumps(package.to_dict(), ensure_ascii=False), encoding="utf-8")

    loaded = CoursePackage.from_dict(json.loads(json_path.read_text(encoding="utf-8")))
    output = workdir / "from_json.md"
    get_exporter("markdown").export(loaded, str(output))

    assert output.exists()
    assert output.read_text(encoding="utf-8").strip() != ""


def test_export_performance(generated_packages) -> None:
    package = generated_packages["full"]
    workdir = generated_packages["workdir"]

    t0 = time.time()
    get_exporter("markdown").export(package, str(workdir / "perf.md"))
    markdown_elapsed = time.time() - t0

    t0 = time.time()
    get_exporter("scorm").export(package, str(workdir / "perf.zip"))
    scorm_elapsed = time.time() - t0

    t0 = time.time()
    get_exporter("slides").export(package, str(workdir / "perf.pptx"))
    slides_elapsed = time.time() - t0

    assert markdown_elapsed < 1.0
    assert scorm_elapsed < 3.0
    assert slides_elapsed < 3.0


def test_export_size(generated_packages) -> None:
    package = generated_packages["full"]
    workdir = generated_packages["workdir"]

    md_path = workdir / "size.md"
    zip_path = workdir / "size.zip"
    pptx_path = workdir / "size.pptx"

    get_exporter("markdown").export(package, str(md_path))
    get_exporter("scorm").export(package, str(zip_path))
    get_exporter("slides").export(package, str(pptx_path))

    assert md_path.stat().st_size < 500 * 1024
    assert zip_path.stat().st_size < 5 * 1024 * 1024
    assert pptx_path.stat().st_size < 2 * 1024 * 1024
