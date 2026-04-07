"""Tests for V18 B2: SCORM validator."""

from pathlib import Path
import zipfile

from vopa.v14.models.enums import AssessmentStyle, BeatType, BloomLevel
from vopa.v14.models.runtime import (
    AssessmentQuestion,
    Beat,
    ContentPoint,
    ConversationSkeleton,
    CourseModule,
    CoursePackage,
    ModuleAssessment,
    ModuleObjective,
    RuntimeMetadata,
)
from vopa.v14.rendering.scorm_exporter import SCORMExporter
from vopa.v14.rendering.scorm_validator import SCORMValidator


def _make_test_package() -> CoursePackage:
    return CoursePackage(
        metadata=RuntimeMetadata(
            title="Validator Test Course",
            language="it",
            estimated_duration_minutes=8,
            total_modules=1,
        ),
        modules=[
            CourseModule(
                title="Modulo 1",
                estimated_duration_minutes=8,
                objectives=[
                    ModuleObjective(
                        statement="Comprendere HACCP",
                        bloom_level=BloomLevel.UNDERSTAND,
                    )
                ],
                skeleton=ConversationSkeleton(
                    beats=[
                        Beat(
                            type=BeatType.TEACH,
                            topic="Introduzione",
                            content_points=[ContentPoint(point="HACCP riduce il rischio.")],
                        )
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
        ],
    )


def _write_zip(path: Path, files: dict[str, str]) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)


def test_valid_package(tmp_path: Path) -> None:
    zip_path = tmp_path / "valid_scorm.zip"
    SCORMExporter().export(_make_test_package(), str(zip_path))

    result = SCORMValidator().validate(str(zip_path))

    assert result.valid is True
    assert result.errors == []
    assert result.metadata["n_items"] >= 1
    assert result.metadata["n_resources"] >= 1
    assert result.metadata["scorm_version"] == "1.2"


def test_missing_manifest(tmp_path: Path) -> None:
    zip_path = tmp_path / "missing_manifest.zip"
    _write_zip(zip_path, {"modules/module_1.html": "<html><body>ok</body></html>"})

    result = SCORMValidator().validate(str(zip_path))

    assert result.valid is False
    assert any("imsmanifest.xml" in e for e in result.errors)


def test_missing_resource(tmp_path: Path) -> None:
    zip_path = tmp_path / "missing_resource.zip"
    manifest = """<?xml version="1.0" encoding="UTF-8"?>
<manifest xmlns="http://www.imsproject.org/xsd/imscp_rootv1p1p2"
          xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_rootv1p2">
  <metadata><schema>ADL SCORM</schema><schemaversion>1.2</schemaversion></metadata>
  <organizations default="ORG1">
    <organization identifier="ORG1">
      <item identifier="ITEM_1" identifierref="RES_1"><title>Modulo 1</title></item>
    </organization>
  </organizations>
  <resources>
    <resource identifier="RES_1" type="webcontent" adlcp:scormtype="sco" href="modules/module_1.html">
      <file href="modules/module_1.html"/>
    </resource>
  </resources>
</manifest>
"""
    _write_zip(zip_path, {"imsmanifest.xml": manifest})

    result = SCORMValidator().validate(str(zip_path))

    assert result.valid is False
    assert any("modules/module_1.html" in e for e in result.errors)


def test_invalid_xml(tmp_path: Path) -> None:
    zip_path = tmp_path / "invalid_xml.zip"
    _write_zip(
        zip_path,
        {
            "imsmanifest.xml": "<manifest><bad></manifest>",
            "modules/module_1.html": "<html><body>ok</body></html>",
        },
    )

    result = SCORMValidator().validate(str(zip_path))

    assert result.valid is False
    assert any("Invalid XML" in e for e in result.errors)


def test_roundtrip(tmp_path: Path) -> None:
    zip_path = tmp_path / "roundtrip.zip"
    SCORMExporter().export(_make_test_package(), str(zip_path))

    result = SCORMValidator().validate(str(zip_path))

    assert result.valid is True
    assert result.metadata["scorm_version"] == "1.2"
