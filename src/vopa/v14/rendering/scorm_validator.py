"""SCORM 1.2 package validator."""

from __future__ import annotations

from dataclasses import dataclass, field
import zipfile
import xml.etree.ElementTree as ET


@dataclass
class SCORMValidationResult:
    """Validation result for a SCORM package."""

    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


class SCORMValidator:
    """Validate SCORM 1.2 ZIP packages."""

    def validate(self, zip_path: str) -> SCORMValidationResult:
        errors: list[str] = []
        warnings: list[str] = []
        metadata: dict = {
            "n_items": 0,
            "n_resources": 0,
            "scorm_version": "",
        }

        if not zipfile.is_zipfile(zip_path):
            return SCORMValidationResult(
                valid=False,
                errors=["Invalid ZIP file"],
                warnings=warnings,
                metadata=metadata,
            )

        with zipfile.ZipFile(zip_path, "r") as zf:
            names = set(zf.namelist())
            manifest_name = "imsmanifest.xml"
            if manifest_name not in names:
                return SCORMValidationResult(
                    valid=False,
                    errors=["Missing imsmanifest.xml at package root"],
                    warnings=warnings,
                    metadata=metadata,
                )

            manifest_xml = zf.read(manifest_name).decode("utf-8", errors="replace")
            root, parse_errors = self._parse_manifest(manifest_xml)
            if parse_errors:
                return SCORMValidationResult(
                    valid=False,
                    errors=parse_errors,
                    warnings=warnings,
                    metadata=metadata,
                )

            schema = root.findtext(".//{*}metadata/{*}schema", default="").strip()
            if schema != "ADL SCORM":
                errors.append("Manifest metadata.schema must be 'ADL SCORM'")

            schemaversion = root.findtext(".//{*}metadata/{*}schemaversion", default="").strip()
            metadata["scorm_version"] = schemaversion
            if schemaversion != "1.2":
                errors.append("Manifest metadata.schemaversion must be '1.2'")

            organizations = root.findall(".//{*}organizations/{*}organization")
            if not organizations:
                errors.append("Manifest must contain at least one organization")
            else:
                for org in organizations:
                    org_items = org.findall("{*}item")
                    if not org_items:
                        warnings.append("Organization without items")

            items = root.findall(".//{*}organizations/{*}organization/{*}item")
            metadata["n_items"] = len(items)
            for item in items:
                identifier = item.attrib.get("identifier", "").strip()
                identifierref = item.attrib.get("identifierref", "").strip()
                if not identifier:
                    errors.append("Item missing identifier")
                if not identifierref:
                    errors.append("Item missing identifierref")

            resources = root.findall(".//{*}resources/{*}resource")
            metadata["n_resources"] = len(resources)
            resources_by_id = {
                (res.attrib.get("identifier") or "").strip(): res
                for res in resources
                if (res.attrib.get("identifier") or "").strip()
            }

            for item in items:
                identifierref = (item.attrib.get("identifierref") or "").strip()
                if identifierref and identifierref not in resources_by_id:
                    errors.append(
                        f"Item identifierref '{identifierref}' has no matching resource"
                    )

            for resource in resources:
                rid = (resource.attrib.get("identifier") or "").strip() or "<unknown>"
                href = (resource.attrib.get("href") or "").strip()
                rtype = (resource.attrib.get("type") or "").strip()
                if not href:
                    warnings.append(f"Resource '{rid}' missing href")
                if rtype != "webcontent":
                    errors.append(f"Resource '{rid}' must have type='webcontent'")

            resource_errors, resource_warnings = self._check_resources(root, zf)
            errors.extend(resource_errors)
            warnings.extend(resource_warnings)

        return SCORMValidationResult(
            valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            metadata=metadata,
        )

    def _parse_manifest(self, manifest_xml: str) -> tuple[ET.Element | None, list[str]]:
        """Parse manifest XML and return (root, errors)."""
        try:
            root = ET.fromstring(manifest_xml)
        except ET.ParseError as exc:
            return None, [f"Invalid XML in imsmanifest.xml: {exc}"]

        if not str(root.tag).endswith("manifest"):
            return None, ["Root element must be <manifest>"]
        return root, []

    def _check_resources(
        self,
        root: ET.Element,
        zip_file: zipfile.ZipFile,
    ) -> tuple[list[str], list[str]]:
        """Check referenced resources/files exist in ZIP."""
        errors: list[str] = []
        warnings: list[str] = []
        names = set(zip_file.namelist())

        for resource in root.findall(".//{*}resources/{*}resource"):
            rid = (resource.attrib.get("identifier") or "").strip() or "<unknown>"
            href = (resource.attrib.get("href") or "").strip()
            if href and href not in names:
                errors.append(f"Missing resource href in ZIP: {href} (resource '{rid}')")

            file_hrefs = [
                (elem.attrib.get("href") or "").strip()
                for elem in resource.findall("{*}file")
            ]
            for file_href in file_hrefs:
                if file_href and file_href not in names:
                    errors.append(
                        f"Missing referenced file in ZIP: {file_href} (resource '{rid}')"
                    )

            html_candidates = [href] + file_hrefs
            for candidate in html_candidates:
                if not candidate or candidate not in names:
                    continue
                lowered = candidate.lower()
                if not (lowered.endswith(".html") or lowered.endswith(".htm")):
                    continue
                try:
                    html = zip_file.read(candidate).decode("utf-8", errors="replace").lower()
                except Exception:
                    warnings.append(f"HTML resource unreadable: {candidate}")
                    continue
                if "<html" not in html or "<body" not in html:
                    warnings.append(f"HTML resource missing <html>/<body>: {candidate}")

        return errors, warnings
