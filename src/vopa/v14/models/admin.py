"""Admin instruction models for generation-time overrides."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from vopa.v14.models.enums import BloomLevel


@dataclass
class AdminInstructions:
    """Structured admin controls for scope and blueprint overrides."""

    force_include_entities: list[str] = field(default_factory=list)
    force_exclude_entities: list[str] = field(default_factory=list)
    bloom_overrides: dict[str, str] = field(default_factory=dict)
    module_assignments: dict[str, int] = field(default_factory=dict)
    max_modules_override: int | None = None
    duration_override: int | None = None
    custom_profile: dict | None = None
    regeneration_contract: dict[str, Any] | None = None
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "force_include_entities": list(self.force_include_entities),
            "force_exclude_entities": list(self.force_exclude_entities),
            "bloom_overrides": dict(self.bloom_overrides),
            "module_assignments": dict(self.module_assignments),
            "max_modules_override": self.max_modules_override,
            "duration_override": self.duration_override,
            "custom_profile": dict(self.custom_profile) if isinstance(self.custom_profile, dict) else self.custom_profile,
            "regeneration_contract": (
                dict(self.regeneration_contract)
                if isinstance(self.regeneration_contract, dict)
                else self.regeneration_contract
            ),
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict | None) -> "AdminInstructions":
        data = data or {}
        return cls(
            force_include_entities=list(data.get("force_include_entities") or []),
            force_exclude_entities=list(data.get("force_exclude_entities") or []),
            bloom_overrides=dict(data.get("bloom_overrides") or {}),
            module_assignments=dict(data.get("module_assignments") or {}),
            max_modules_override=data.get("max_modules_override"),
            duration_override=data.get("duration_override"),
            custom_profile=data.get("custom_profile"),
            regeneration_contract=data.get("regeneration_contract"),
            notes=data.get("notes", ""),
        )

    def is_empty(self) -> bool:
        """Return True when no operational override is set."""
        return not any(
            [
                self.force_include_entities,
                self.force_exclude_entities,
                self.bloom_overrides,
                self.module_assignments,
                self.max_modules_override is not None,
                self.duration_override is not None,
                self.custom_profile is not None,
                self.regeneration_contract is not None,
            ]
        )

    def validate(self, ckb: Any) -> list[str]:
        """Validate references and values. Returns warnings (non-blocking)."""
        warnings: list[str] = []

        valid_bloom = {b.value for b in BloomLevel}
        for entity_name, bloom in self.bloom_overrides.items():
            if bloom not in valid_bloom:
                warnings.append(
                    f"Invalid bloom level for '{entity_name}': '{bloom}'"
                )

        for entity_name, module_idx in self.module_assignments.items():
            if not isinstance(module_idx, int) or module_idx < 0:
                warnings.append(
                    f"Invalid module index for '{entity_name}': {module_idx}"
                )

        if self.max_modules_override is not None and self.max_modules_override < 1:
            warnings.append("max_modules_override must be >= 1")

        if self.duration_override is not None and self.duration_override < 1:
            warnings.append("duration_override must be >= 1")

        if self.custom_profile is not None and not isinstance(self.custom_profile, dict):
            warnings.append("custom_profile must be a dictionary")
        if self.regeneration_contract is not None and not isinstance(self.regeneration_contract, dict):
            warnings.append("regeneration_contract must be a dictionary")

        if ckb is None:
            return warnings

        for entity_name in self.force_include_entities:
            if ckb.find_entity_by_name(entity_name) is None:
                warnings.append(
                    f"force_include entity not found in CKB: '{entity_name}'"
                )

        for entity_name in self.force_exclude_entities:
            if ckb.find_entity_by_name(entity_name) is None:
                warnings.append(
                    f"force_exclude entity not found in CKB: '{entity_name}'"
                )

        for entity_name in self.bloom_overrides.keys():
            if ckb.find_entity_by_name(entity_name) is None:
                warnings.append(
                    f"bloom_override entity not found in CKB: '{entity_name}'"
                )

        for entity_name in self.module_assignments.keys():
            if ckb.find_entity_by_name(entity_name) is None:
                warnings.append(
                    f"module_assignment entity not found in CKB: '{entity_name}'"
                )

        return warnings
