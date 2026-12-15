"""Skeleton Repairer - Applies deterministic patches to CoursePackage modules.

Takes ``RepairAction`` objects produced by the ``SkeletonCritic`` and
applies structural fixes to the course package (adding beats, splitting
oversized beats, fixing bloom regressions, diversifying patterns).
"""

from copy import deepcopy
from dataclasses import dataclass
from uuid import uuid4

from vopa.v14.generation.skeleton_critic import RepairAction
from vopa.v14.models.enums import BeatType, BloomLevel
from vopa.v14.models.runtime import Beat, ContentPoint, ConversationSkeleton, CoursePackage

REPAIR_MARKER = "__repair_generated__"

# Ordered bloom levels for increment operations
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
class RepairLog:
    """Log entry for a single repair action attempt.

    Attributes:
        action: The RepairAction that was attempted.
        applied: Whether the action was successfully applied.
        details: Description of what was actually changed (or why it was skipped).
    """

    action: RepairAction
    applied: bool
    details: str
    reason_if_skipped: str = ""


class SkeletonRepairer:
    """Applies repair actions to a CoursePackage."""

    def repair(
        self, package: CoursePackage, actions: list[RepairAction]
    ) -> tuple[CoursePackage, list[RepairLog]]:
        """Apply repair actions to package.

        Creates a deep copy of the package before modifying. Each action
        is applied in order; actions that reference non-existent modules
        or beats are skipped with applied=False.

        Args:
            package: The CoursePackage to repair.
            actions: List of RepairAction objects to apply.

        Returns:
            Tuple of (modified CoursePackage, list of RepairLog entries).
        """
        pkg = deepcopy(package)
        logs: list[RepairLog] = []

        for action in actions:
            log = self._apply_action(pkg, action)
            logs.append(log)

        return pkg, logs

    def _apply_action(self, pkg: CoursePackage, action: RepairAction) -> RepairLog:
        """Dispatch and apply a single repair action."""
        dispatch = {
            "add_beat": self._apply_add_beat,
            "split_beat": self._apply_split_beat,
            "swap_bloom": self._apply_swap_bloom,
            "mutate_pattern": self._apply_mutate_pattern,
            "add_check": self._apply_add_check,
        }

        handler = dispatch.get(action.action)
        if handler is None:
            return RepairLog(
                action=action,
                applied=False,
                details=f"Unknown action type: {action.action}",
                reason_if_skipped=f"Unknown action type: {action.action}",
            )

        return handler(pkg, action)

    # --- Action handlers ---

    def _apply_add_beat(self, pkg: CoursePackage, action: RepairAction) -> RepairLog:
        """Insert a new TEACH beat into a module's skeleton."""
        mod_idx = action.module_idx
        if mod_idx < 0 or mod_idx >= len(pkg.modules):
            msg = f"Module index {mod_idx} out of range (0-{len(pkg.modules) - 1})"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        module = pkg.modules[mod_idx]

        # Ensure skeleton exists
        if module.skeleton is None:
            module.skeleton = ConversationSkeleton(beats=[])

        entity_ids = action.params.get("entity_ids", [])
        beat_type_str = action.params.get("beat_type", "teach")
        try:
            beat_type = BeatType(beat_type_str)
        except ValueError:
            beat_type = BeatType.TEACH

        # Create content points: one per entity_id
        content_points = [
            ContentPoint(
                point=f"Content about {eid}",
                source_chunk_id="",
                entity_ids=[eid],
            )
            for eid in entity_ids
        ]
        if not content_points:
            content_points = [
                ContentPoint(point="Placeholder content", source_chunk_id="", entity_ids=[])
            ]

        new_beat = Beat(
            id=str(uuid4()),
            type=beat_type,
            bloom_level=BloomLevel.UNDERSTAND,
            entity_ids=list(entity_ids),
            content_points=content_points,
            estimated_duration_seconds=max(60, len(entity_ids) * 40),
        )

        new_beat.chunk_ids = [REPAIR_MARKER]

        # Find insertion point: before first CHECK/PRACTICE/RECAP, or at end
        beats = module.skeleton.beats
        insert_idx = len(beats)
        for i, beat in enumerate(beats):
            if beat.type in (BeatType.CHECK, BeatType.PRACTICE, BeatType.RECAP):
                insert_idx = i
                break

        beats.insert(insert_idx, new_beat)
        self._resequence(beats)

        return RepairLog(
            action=action,
            applied=True,
            details=f"Added {beat_type.value} beat at position {insert_idx} with {len(entity_ids)} entities",
        )

    def _apply_split_beat(self, pkg: CoursePackage, action: RepairAction) -> RepairLog:
        """Split a TEACH beat with too many entities into smaller beats."""
        mod_idx = action.module_idx
        if mod_idx < 0 or mod_idx >= len(pkg.modules):
            msg = f"Module index {mod_idx} out of range"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        module = pkg.modules[mod_idx]
        if module.skeleton is None:
            msg = f"Module {mod_idx} has no skeleton"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        beat_id = action.params.get("beat_id", "")
        max_size = action.params.get("max_size", 3)

        # Find the beat
        beats = module.skeleton.beats
        beat_idx = None
        for i, beat in enumerate(beats):
            if beat.id == beat_id:
                beat_idx = i
                break

        if beat_idx is None:
            msg = f"Beat {beat_id} not found in module {mod_idx}"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        original = beats[beat_idx]
        entity_chunks = self._chunk_list(original.entity_ids, max_size)

        if len(entity_chunks) <= 1:
            msg = f"Beat {beat_id} has {len(original.entity_ids)} entities, no split needed (max_size={max_size})"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        # Build entity_id -> content_points mapping
        cp_by_entity: dict[str, list[ContentPoint]] = {}
        unmatched_cps: list[ContentPoint] = []
        for cp in original.content_points:
            if cp.entity_ids:
                for eid in cp.entity_ids:
                    cp_by_entity.setdefault(eid, []).append(cp)
            else:
                unmatched_cps.append(cp)

        # Create new beats for each chunk
        new_beats: list[Beat] = []
        for chunk_idx, eid_chunk in enumerate(entity_chunks):
            # Collect content points for this chunk
            chunk_cps: list[ContentPoint] = []
            seen_cp_points: set[str] = set()
            for eid in eid_chunk:
                for cp in cp_by_entity.get(eid, []):
                    if cp.point not in seen_cp_points:
                        chunk_cps.append(cp)
                        seen_cp_points.add(cp.point)

            # Give unmatched CPs to the first chunk
            if chunk_idx == 0:
                for cp in unmatched_cps:
                    if cp.point not in seen_cp_points:
                        chunk_cps.append(cp)
                        seen_cp_points.add(cp.point)

            if not chunk_cps:
                chunk_cps = [
                    ContentPoint(
                        point=f"Content about {eid}",
                        source_chunk_id="",
                        entity_ids=[eid],
                    )
                    for eid in eid_chunk
                ]

            new_beats.append(
                Beat(
                    id=str(uuid4()),
                    type=original.type,
                    bloom_level=original.bloom_level,
                    topic=original.topic,
                    entity_ids=list(eid_chunk),
                    chunk_ids=list(original.chunk_ids),
                    content_points=chunk_cps,
                    estimated_duration_seconds=max(60, len(eid_chunk) * 40),
                )
            )

        # Replace original beat with new beats
        beats[beat_idx : beat_idx + 1] = new_beats
        self._resequence(beats)

        return RepairLog(
            action=action,
            applied=True,
            details=f"Split beat {beat_id} into {len(new_beats)} beats (max_size={max_size})",
        )

    def _apply_swap_bloom(self, pkg: CoursePackage, action: RepairAction) -> RepairLog:
        """Fix bloom level regressions by setting target levels."""
        mod_idx = action.params.get("module_idx", action.module_idx)
        if mod_idx < 0 or mod_idx >= len(pkg.modules):
            msg = f"Module index {mod_idx} out of range"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        module = pkg.modules[mod_idx]
        if module.skeleton is None:
            msg = f"Module {mod_idx} has no skeleton"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        beat_indices = action.params.get("beat_indices", [])
        if not beat_indices:
            msg = "No beat_indices provided"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        beats = module.skeleton.beats
        swapped = 0
        for beat_idx, target_bloom_value in beat_indices:
            if beat_idx < 0 or beat_idx >= len(beats):
                continue
            try:
                target_bloom = BloomLevel(target_bloom_value)
            except ValueError:
                continue
            beats[beat_idx].bloom_level = target_bloom
            swapped += 1

        if swapped == 0:
            msg = "No valid beat indices to swap"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        return RepairLog(
            action=action,
            applied=True,
            details=f"Swapped bloom level on {swapped} beat(s) in module {mod_idx}",
        )

    def _apply_mutate_pattern(self, pkg: CoursePackage, action: RepairAction) -> RepairLog:
        """Apply a pattern mutation to diversify a module's beat structure."""
        mod_idx = action.params.get("module_idx", action.module_idx)
        if mod_idx < 0 or mod_idx >= len(pkg.modules):
            msg = f"Module index {mod_idx} out of range"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        module = pkg.modules[mod_idx]
        if module.skeleton is None:
            msg = f"Module {mod_idx} has no skeleton"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        mutation = action.params.get("mutation", "")
        beats = module.skeleton.beats

        if mutation == "bump_check_bloom":
            return self._mutate_bump_check_bloom(beats, mod_idx, action)
        elif mutation == "bump_teach_bloom":
            return self._mutate_bump_teach_bloom(beats, mod_idx, action)
        elif mutation == "add_bridge":
            return self._mutate_add_bridge(beats, mod_idx, action)
        else:
            msg = f"Unknown mutation type: {mutation}"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

    def _apply_add_check(self, pkg: CoursePackage, action: RepairAction) -> RepairLog:
        """Insert a CHECK beat after a specific TEACH beat."""
        mod_idx = action.params.get("module_idx", action.module_idx)
        if mod_idx < 0 or mod_idx >= len(pkg.modules):
            msg = f"Module index {mod_idx} out of range"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        module = pkg.modules[mod_idx]
        if module.skeleton is None:
            module.skeleton = ConversationSkeleton(beats=[])

        after_beat_id = action.params.get("after_beat_id", "")
        entity_ids = action.params.get("entity_ids", [])

        beats = module.skeleton.beats
        insert_idx = None
        for i, beat in enumerate(beats):
            if beat.id == after_beat_id:
                insert_idx = i + 1
                break

        if insert_idx is None:
            msg = f"Beat {after_beat_id} not found in module {mod_idx}"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        check_beat = Beat(
            id=str(uuid4()),
            type=BeatType.CHECK,
            bloom_level=BloomLevel.UNDERSTAND,
            entity_ids=list(entity_ids),
            question="Verification question placeholder",
            expected_answer="Expected answer placeholder",
            linked_teach_beat_id=after_beat_id,
            estimated_duration_seconds=45,
        )
        check_beat.chunk_ids = [REPAIR_MARKER]

        beats.insert(insert_idx, check_beat)
        self._resequence(beats)

        return RepairLog(
            action=action,
            applied=True,
            details=f"Added CHECK beat after beat {after_beat_id} in module {mod_idx}",
        )

    # --- Mutation helpers ---

    def _mutate_bump_check_bloom(
        self, beats: list[Beat], mod_idx: int, action: RepairAction
    ) -> RepairLog:
        """Find last CHECK beat and increment its bloom by 1 level."""
        last_check = None
        for i in range(len(beats) - 1, -1, -1):
            if beats[i].type == BeatType.CHECK:
                last_check = i
                break

        if last_check is None:
            msg = f"No CHECK beat found in module {mod_idx}"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        current_idx = _BLOOM_INDEX.get(beats[last_check].bloom_level, 0)
        if current_idx >= len(_BLOOM_ORDER) - 1:
            msg = f"CHECK beat in module {mod_idx} already at max bloom level"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        beats[last_check].bloom_level = _BLOOM_ORDER[current_idx + 1]
        return RepairLog(
            action=action,
            applied=True,
            details=f"Bumped CHECK beat bloom to {_BLOOM_ORDER[current_idx + 1].value} in module {mod_idx}",
        )

    def _mutate_bump_teach_bloom(
        self, beats: list[Beat], mod_idx: int, action: RepairAction
    ) -> RepairLog:
        """Find first TEACH beat and increment its bloom by 1 level."""
        first_teach = None
        for i, beat in enumerate(beats):
            if beat.type == BeatType.TEACH:
                first_teach = i
                break

        if first_teach is None:
            msg = f"No TEACH beat found in module {mod_idx}"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        current_idx = _BLOOM_INDEX.get(beats[first_teach].bloom_level, 0)
        if current_idx >= len(_BLOOM_ORDER) - 1:
            msg = f"TEACH beat in module {mod_idx} already at max bloom level"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        beats[first_teach].bloom_level = _BLOOM_ORDER[current_idx + 1]
        return RepairLog(
            action=action,
            applied=True,
            details=f"Bumped TEACH beat bloom to {_BLOOM_ORDER[current_idx + 1].value} in module {mod_idx}",
        )

    def _mutate_add_bridge(
        self, beats: list[Beat], mod_idx: int, action: RepairAction
    ) -> RepairLog:
        """Insert a BRIDGE beat between last TEACH and first CHECK."""
        last_teach = None
        first_check = None
        for i, beat in enumerate(beats):
            if beat.type == BeatType.TEACH:
                last_teach = i
            if beat.type == BeatType.CHECK and first_check is None:
                first_check = i

        if last_teach is None or first_check is None:
            msg = f"Cannot find TEACH/CHECK boundary in module {mod_idx}"
            return RepairLog(
                action=action,
                applied=False,
                details=msg,
                reason_if_skipped=msg,
            )

        if first_check <= last_teach:
            # CHECK comes before last TEACH - insert after last TEACH
            insert_idx = last_teach + 1
        else:
            insert_idx = first_check

        bridge_beat = Beat(
            id=str(uuid4()),
            type=BeatType.BRIDGE,
            bloom_level=BloomLevel.UNDERSTAND,
            content_points=[
                ContentPoint(
                    point="Bridge connecting concepts to assessment",
                    source_chunk_id="",
                    entity_ids=[],
                )
            ],
            estimated_duration_seconds=30,
        )
        bridge_beat.chunk_ids = [REPAIR_MARKER]

        beats.insert(insert_idx, bridge_beat)
        self._resequence(beats)

        return RepairLog(
            action=action,
            applied=True,
            details=f"Added BRIDGE beat at position {insert_idx} in module {mod_idx}",
        )

    # --- Utilities ---

    @staticmethod
    def _resequence(beats: list[Beat]) -> None:
        """Re-number beat.sequence for all beats in order."""
        for i, beat in enumerate(beats):
            beat.sequence = i

    @staticmethod
    def _chunk_list(items: list, chunk_size: int) -> list[list]:
        """Split a list into chunks of at most chunk_size."""
        if chunk_size < 1:
            chunk_size = 1
        return [items[i : i + chunk_size] for i in range(0, max(len(items), 1), chunk_size)]
