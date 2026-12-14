"""Skeleton Critic - Translates validation violations into actionable repair actions.

Takes a ``ValidationResult`` from the skeleton validator and produces
``RepairAction`` objects that the ``SkeletonRepairer`` can execute
to fix structural issues in the course package.
"""

from dataclasses import dataclass, field

from vopa.v14.models.enums import BeatType, BloomLevel
from vopa.v14.models.runtime import CoursePackage

# Ordered bloom levels for comparison
_BLOOM_ORDER = [
    BloomLevel.REMEMBER,
    BloomLevel.UNDERSTAND,
    BloomLevel.APPLY,
    BloomLevel.ANALYZE,
    BloomLevel.EVALUATE,
    BloomLevel.CREATE,
]

_BLOOM_INDEX = {level: i for i, level in enumerate(_BLOOM_ORDER)}


@dataclass
class CritiqueResult:
    """Result of critic analysis."""

    actions: list["RepairAction"] = field(default_factory=list)
    unfixable_codes: list[str] = field(default_factory=list)
    unfixable_reasons: list[str] = field(default_factory=list)


@dataclass
class RepairAction:
    """A single repair action to apply to the course package.

    Attributes:
        code: Matches the Violation.code that triggered this action.
        module_idx: Which module to fix (-1 for course-level).
        action: Action type: add_beat, split_beat, swap_bloom, mutate_pattern, add_check.
        params: Action-specific parameters.
        priority: Lower = more urgent (1-5).
        description: Human-readable description of what will be done.
    """

    code: str = ""
    module_idx: int = -1
    action: str = ""
    params: dict = field(default_factory=dict)
    priority: int = 5
    description: str = ""


class SkeletonCritic:
    """Analyzes validation results and produces repair actions."""

    def critique(self, result, package: CoursePackage) -> CritiqueResult:
        """Analyze validation result and produce repair actions.

        Args:
            result: A ValidationResult from the skeleton validator.
            package: The CoursePackage being validated.

        Returns:
            CritiqueResult with actions, unfixable_codes, and unfixable_reasons.
        """
        actions: list[RepairAction] = []
        unfixable_codes: list[str] = []
        unfixable_reasons: list[str] = []

        # Phase 1: Map violations to repair actions
        for violation in result.violations:
            action = self._violation_to_action(violation, package)
            if action is not None:
                actions.append(action)
            elif violation.severity in ("critical", "error"):
                unfixable_codes.append(violation.code)
                unfixable_reasons.append(f"{violation.code}: {violation.description}")

        # Phase 2: Score-based additional actions
        score = result.score
        if score.coherence < 14:
            actions.extend(self._coherence_actions(package))
        if score.diversity < 10:
            actions.extend(self._diversity_actions(package))
        if score.progression < 10:
            actions.extend(self._progression_actions(package))

        # Sort by priority (ascending = most urgent first)
        actions.sort(key=lambda a: a.priority)
        return CritiqueResult(
            actions=actions,
            unfixable_codes=unfixable_codes,
            unfixable_reasons=unfixable_reasons,
        )

    def _violation_to_action(self, violation, package: CoursePackage) -> RepairAction | None:
        """Map a single violation to a repair action, or None if not auto-fixable."""
        code = violation.code
        mod_idx = violation.module_idx

        if code == "ORPHAN_OBJECTIVE":
            # Find the orphan objective's entity_ids from the alignment matrix
            entity_ids = self._entity_ids_for_orphan_objective(violation, package)
            objective_id = self._extract_objective_id(violation)
            return RepairAction(
                code=code,
                module_idx=mod_idx,
                action="add_beat",
                params={
                    "beat_type": "teach",
                    "entity_ids": entity_ids,
                    "objective_id": objective_id,
                },
                priority=1,
                description=f"Add TEACH beat for orphan objective in module {mod_idx}",
            )

        if code == "EMPTY_CONTENT_POINTS":
            beat_id = self._extract_beat_id(violation)
            entity_ids = self._entity_ids_for_beat(beat_id, mod_idx, package)
            return RepairAction(
                code=code,
                module_idx=mod_idx,
                action="add_beat",
                params={
                    "beat_type": "teach",
                    "beat_id": beat_id,
                    "entity_ids": entity_ids,
                },
                priority=2,
                description=f"Add content for beat {beat_id} in module {mod_idx}",
            )

        if code == "NO_TEACH_BEAT":
            entity_ids = self._first_objective_entity_ids(mod_idx, package)
            return RepairAction(
                code=code,
                module_idx=mod_idx,
                action="add_beat",
                params={
                    "beat_type": "teach",
                    "entity_ids": entity_ids,
                },
                priority=1,
                description=f"Add TEACH beat to module {mod_idx} which has none",
            )

        if code == "EXCESSIVE_TEACH_SIZE":
            beat_id = self._extract_beat_id(violation)
            return RepairAction(
                code=code,
                module_idx=mod_idx,
                action="split_beat",
                params={
                    "beat_id": beat_id,
                    "max_size": 3,
                },
                priority=3,
                description=f"Split oversized TEACH beat {beat_id} in module {mod_idx}",
            )

        if code == "MISSING_OBJECTIVES":
            # Can't auto-fix objectives
            return None

        if code == "EMPTY_BEATS":
            entity_ids = self._first_objective_entity_ids(mod_idx, package)
            return RepairAction(
                code=code,
                module_idx=mod_idx,
                action="add_beat",
                params={
                    "beat_type": "teach",
                    "entity_ids": entity_ids,
                },
                priority=1,
                description=f"Add TEACH beat to module {mod_idx} which has empty beats",
            )

        # Unknown violation code - skip
        return None

    # --- Score-based action generators ---

    def _coherence_actions(self, package: CoursePackage) -> list[RepairAction]:
        """Find bloom regressions within modules and produce swap_bloom actions."""
        actions: list[RepairAction] = []
        for mod_idx, module in enumerate(package.modules):
            beats = module.skeleton.beats if module.skeleton else []
            regressions = self._find_bloom_regressions(beats)
            if regressions:
                actions.append(
                    RepairAction(
                        code="LOW_COHERENCE",
                        module_idx=mod_idx,
                        action="swap_bloom",
                        params={
                            "module_idx": mod_idx,
                            "beat_indices": regressions,
                        },
                        priority=4,
                        description=f"Fix {len(regressions)} bloom regression(s) in module {mod_idx}",
                    )
                )
        return actions

    def _diversity_actions(self, package: CoursePackage) -> list[RepairAction]:
        """Produce mutate_pattern actions for modules with duplicate beat patterns."""
        actions: list[RepairAction] = []
        patterns_seen: dict[str, int] = {}

        for mod_idx, module in enumerate(package.modules):
            beats = module.skeleton.beats if module.skeleton else []
            pattern = self._beat_pattern_key(beats)
            if pattern in patterns_seen:
                # This module duplicates a pattern we've seen
                mutation = self._pick_mutation(mod_idx)
                actions.append(
                    RepairAction(
                        code="LOW_DIVERSITY",
                        module_idx=mod_idx,
                        action="mutate_pattern",
                        params={
                            "module_idx": mod_idx,
                            "mutation": mutation,
                        },
                        priority=4,
                        description=f"Mutate beat pattern in module {mod_idx} to increase diversity",
                    )
                )
            else:
                patterns_seen[pattern] = mod_idx

        return actions

    def _progression_actions(self, package: CoursePackage) -> list[RepairAction]:
        """Produce swap_bloom actions for module-level bloom progression issues."""
        actions: list[RepairAction] = []
        if len(package.modules) < 2:
            return actions

        # Compute average bloom per module
        module_blooms: list[float] = []
        for module in package.modules:
            beats = module.skeleton.beats if module.skeleton else []
            if beats:
                avg = sum(_BLOOM_INDEX.get(b.bloom_level, 0) for b in beats) / len(beats)
            else:
                avg = 0.0
            module_blooms.append(avg)

        # Check for regressions (later module has significantly lower bloom)
        for i in range(1, len(module_blooms)):
            if module_blooms[i] < module_blooms[i - 1] - 0.5:
                # Module i regresses — bump its teach beats
                module = package.modules[i]
                beats = module.skeleton.beats if module.skeleton else []
                fixes = []
                target_idx = min(
                    _BLOOM_INDEX.get(beats[0].bloom_level, 0) + 1 if beats else 1,
                    len(_BLOOM_ORDER) - 1,
                )
                target = _BLOOM_ORDER[target_idx].value
                for bi, beat in enumerate(beats):
                    if beat.type == BeatType.TEACH:
                        current_idx = _BLOOM_INDEX.get(beat.bloom_level, 0)
                        if current_idx < target_idx:
                            fixes.append((bi, target))
                if fixes:
                    actions.append(
                        RepairAction(
                            code="LOW_PROGRESSION",
                            module_idx=i,
                            action="swap_bloom",
                            params={
                                "module_idx": i,
                                "beat_indices": fixes,
                            },
                            priority=4,
                            description=f"Bump bloom levels in module {i} for progression",
                        )
                    )

        return actions

    # --- Helper methods ---

    def _find_bloom_regressions(self, beats: list) -> list[tuple[int, str]]:
        """Find beats where bloom regresses compared to earlier beats of the same flow.

        Returns list of (beat_index, target_bloom_value) tuples.
        """
        if len(beats) < 2:
            return []

        regressions: list[tuple[int, str]] = []
        max_bloom_idx = _BLOOM_INDEX.get(beats[0].bloom_level, 0)

        for i in range(1, len(beats)):
            beat = beats[i]
            # Only check teach/example/check beats for regressions
            if beat.type not in (BeatType.TEACH, BeatType.EXAMPLE, BeatType.CHECK):
                continue
            current_idx = _BLOOM_INDEX.get(beat.bloom_level, 0)
            if current_idx < max_bloom_idx - 1:
                # Regression: bump to at least max_bloom_idx - 1
                target_idx = max(0, min(max_bloom_idx, len(_BLOOM_ORDER) - 1))
                regressions.append((i, _BLOOM_ORDER[target_idx].value))
            max_bloom_idx = max(max_bloom_idx, current_idx)

        return regressions

    def _beat_pattern_key(self, beats: list) -> str:
        """Create a string key representing the beat type sequence."""
        return ",".join(b.type.value for b in beats)

    def _pick_mutation(self, mod_idx: int) -> str:
        """Pick a mutation type, cycling through options based on module index."""
        mutations = ["bump_check_bloom", "bump_teach_bloom", "add_bridge"]
        return mutations[mod_idx % len(mutations)]

    def _first_objective_entity_ids(self, mod_idx: int, package: CoursePackage) -> list[str]:
        """Get entity_ids from the first objective of the given module."""
        if mod_idx < 0 or mod_idx >= len(package.modules):
            return []
        module = package.modules[mod_idx]
        if module.objectives:
            return list(module.objectives[0].entity_ids)
        return []

    def _entity_ids_for_beat(self, beat_id: str, mod_idx: int, package: CoursePackage) -> list[str]:
        """Get entity_ids from a specific beat."""
        if mod_idx < 0 or mod_idx >= len(package.modules):
            return []
        module = package.modules[mod_idx]
        if module.skeleton:
            for beat in module.skeleton.beats:
                if beat.id == beat_id:
                    return list(beat.entity_ids)
        return []

    def _entity_ids_for_orphan_objective(self, violation, package: CoursePackage) -> list[str]:
        """Extract entity_ids for an orphan objective from the violation description."""
        objective_id = self._extract_objective_id(violation)
        if not objective_id:
            return self._first_objective_entity_ids(violation.module_idx, package)

        # Search across modules for the objective
        for module in package.modules:
            for obj in module.objectives:
                if obj.id == objective_id:
                    return list(obj.entity_ids)

        return self._first_objective_entity_ids(violation.module_idx, package)

    def _extract_objective_id(self, violation) -> str:
        """Try to extract an objective ID from the violation description."""
        desc = violation.description
        # Look for objective ID patterns (UUID-like or prefixed)
        if "objective" in desc.lower():
            parts = desc.split()
            for part in parts:
                # Heuristic: IDs are longer strings, often UUID-like
                cleaned = part.strip("'\"(),")
                if len(cleaned) > 8 and "-" in cleaned:
                    return cleaned
        return ""

    def _extract_beat_id(self, violation) -> str:
        """Try to extract a beat ID from the violation description."""
        desc = violation.description
        if "beat" in desc.lower():
            parts = desc.split()
            for part in parts:
                cleaned = part.strip("'\"(),")
                if len(cleaned) > 8 and "-" in cleaned:
                    return cleaned
        return ""
