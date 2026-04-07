"""Edit Operations — applies structured edits to CoursePackage."""

import logging
from uuid import uuid4

from vopa.v14.models.enums import BeatType, BloomLevel
from vopa.v14.models.review import EditOperation, EditOperationType
from vopa.v14.models.runtime import (
    Beat,
    ContentPoint,
    ConversationSkeleton,
    CourseModule,
    CoursePackage,
    ModuleObjective,
    VisualAssetRef,
)

logger = logging.getLogger(__name__)


class EditError(Exception):
    """Raised when an edit operation fails."""
    pass


class EditOperationApplier:
    """Applies typed edit operations to a CoursePackage.

    Each apply method returns (before_snapshot, after_snapshot) for audit.
    The package is modified in place.
    """

    def apply(self, package: CoursePackage, edit: EditOperation) -> tuple[dict, dict]:
        """Apply a single edit operation. Returns (before, after) snapshots."""
        dispatch = {
            EditOperationType.SPLIT_MODULE: self._apply_split_module,
            EditOperationType.MERGE_MODULES: self._apply_merge_modules,
            EditOperationType.MOVE_ENTITY: self._apply_move_entity,
            EditOperationType.SET_MODULE_BLOOM_TARGET: self._apply_set_bloom_target,
            EditOperationType.FORCE_INCLUDE_TOPIC: self._apply_force_include,
            EditOperationType.FORCE_EXCLUDE_TOPIC: self._apply_force_exclude,
            EditOperationType.REGENERATE_MODULE: self._apply_regenerate_module,
            EditOperationType.RENAME_MODULE: self._apply_rename_module,
            EditOperationType.REPLACE_BEAT_VISUAL_ASSET: self._apply_replace_beat_visual_asset,
            EditOperationType.SUPPRESS_BEAT_VISUAL_ASSET: self._apply_suppress_beat_visual_asset,
            EditOperationType.ENABLE_AUTO_BEAT_VISUAL_ASSET: self._apply_enable_auto_beat_visual_asset,
        }
        handler = dispatch.get(edit.operation)
        if handler is None:
            raise EditError(f"Unknown operation: {edit.operation}")
        return handler(package, edit)

    def _apply_split_module(self, pkg: CoursePackage, edit: EditOperation) -> tuple[dict, dict]:
        """Split a module into two at a given beat index."""
        idx = edit.params["module_idx"]
        split_after = edit.params["split_after_beat_idx"]

        if idx < 0 or idx >= len(pkg.modules):
            raise EditError(f"Module index {idx} out of range (0-{len(pkg.modules)-1})")

        module = pkg.modules[idx]
        beats = module.skeleton.beats if module.skeleton else []

        if split_after < 0 or split_after >= len(beats) - 1:
            raise EditError(f"split_after_beat_idx {split_after} invalid for module with {len(beats)} beats")

        before = {"module_idx": idx, "title": module.title, "beat_count": len(beats)}

        # Split beats
        beats_a = beats[:split_after + 1]
        beats_b = beats[split_after + 1:]

        # Split objectives based on entity overlap
        entity_ids_a = set()
        for b in beats_a:
            entity_ids_a.update(b.entity_ids or [])
        entity_ids_b = set()
        for b in beats_b:
            entity_ids_b.update(b.entity_ids or [])

        objs_a = [o for o in module.objectives if set(o.entity_ids or []) & entity_ids_a]
        objs_b = [o for o in module.objectives if set(o.entity_ids or []) & entity_ids_b]
        # Objectives not covered by either go to first module
        covered_ids = {o.id for o in objs_a} | {o.id for o in objs_b}
        for o in module.objectives:
            if o.id not in covered_ids:
                objs_a.append(o)

        # Create two modules
        new_title_a = edit.params.get("title_a", f"{module.title} (Parte 1)")
        new_title_b = edit.params.get("title_b", f"{module.title} (Parte 2)")

        # Preserve module bloom level if set, otherwise use UNDERSTAND as default
        module_bloom = getattr(module, "bloom_level", BloomLevel.UNDERSTAND)

        module_a = CourseModule(
            id=module.id,
            title=new_title_a,
            objectives=objs_a,
            skeleton=ConversationSkeleton(beats=beats_a),
            estimated_duration_minutes=sum(b.estimated_duration_seconds for b in beats_a) // 60,
        )
        module_b = CourseModule(
            id=str(uuid4()),
            title=new_title_b,
            objectives=objs_b,
            skeleton=ConversationSkeleton(beats=beats_b),
            estimated_duration_minutes=sum(b.estimated_duration_seconds for b in beats_b) // 60,
        )

        # Resequence beats
        for i, b in enumerate(module_a.skeleton.beats):
            b.sequence = i
        for i, b in enumerate(module_b.skeleton.beats):
            b.sequence = i

        # Replace module with two new ones
        pkg.modules[idx:idx+1] = [module_a, module_b]

        after = {
            "module_a": {"idx": idx, "title": new_title_a, "beat_count": len(beats_a)},
            "module_b": {"idx": idx+1, "title": new_title_b, "beat_count": len(beats_b)},
        }
        return before, after

    def _apply_merge_modules(self, pkg: CoursePackage, edit: EditOperation) -> tuple[dict, dict]:
        """Merge multiple modules into one."""
        indices = sorted(edit.params["module_indices"])

        for i in indices:
            if i < 0 or i >= len(pkg.modules):
                raise EditError(f"Module index {i} out of range")

        modules_to_merge = [pkg.modules[i] for i in indices]
        before = {"modules": [{"idx": i, "title": pkg.modules[i].title} for i in indices]}

        # Merge all into first
        merged_title = edit.params.get("title", " + ".join(m.title for m in modules_to_merge))
        merged_objectives = []
        merged_beats = []
        seen_obj_ids = set()

        for m in modules_to_merge:
            for obj in m.objectives:
                if obj.id not in seen_obj_ids:
                    merged_objectives.append(obj)
                    seen_obj_ids.add(obj.id)
            beats = m.skeleton.beats if m.skeleton else []
            merged_beats.extend(beats)

        # Resequence
        for i, b in enumerate(merged_beats):
            b.sequence = i

        merged = CourseModule(
            id=modules_to_merge[0].id,
            title=merged_title,
            objectives=merged_objectives,
            skeleton=ConversationSkeleton(beats=merged_beats),
            estimated_duration_minutes=sum(m.estimated_duration_minutes for m in modules_to_merge),
        )

        # Remove old, insert merged at first position
        for i in reversed(indices):
            pkg.modules.pop(i)
        pkg.modules.insert(indices[0], merged)

        after = {"merged_idx": indices[0], "title": merged_title, "beat_count": len(merged_beats)}
        return before, after

    def _apply_move_entity(self, pkg: CoursePackage, edit: EditOperation) -> tuple[dict, dict]:
        """Move an entity from one module to another."""
        entity_id = edit.params["entity_id"]
        from_idx = edit.params["from_module_idx"]
        to_idx = edit.params["to_module_idx"]

        if from_idx < 0 or from_idx >= len(pkg.modules):
            raise EditError(f"from_module_idx {from_idx} out of range")
        if to_idx < 0 or to_idx >= len(pkg.modules):
            raise EditError(f"to_module_idx {to_idx} out of range")
        if from_idx == to_idx:
            raise EditError("from_module_idx and to_module_idx must differ")

        from_mod = pkg.modules[from_idx]
        to_mod = pkg.modules[to_idx]

        before = {
            "entity_id": entity_id,
            "from_module": {"idx": from_idx, "title": from_mod.title},
            "to_module": {"idx": to_idx, "title": to_mod.title},
        }

        # Move beats containing this entity
        moved_beats = []
        remaining_beats = []
        for beat in (from_mod.skeleton.beats if from_mod.skeleton else []):
            if entity_id in (beat.entity_ids or []):
                moved_beats.append(beat)
            else:
                remaining_beats.append(beat)

        if from_mod.skeleton:
            from_mod.skeleton.beats = remaining_beats

        if to_mod.skeleton is None:
            to_mod.skeleton = ConversationSkeleton(beats=[])

        # Insert moved beats before CHECK/PRACTICE/RECAP in target
        insert_idx = len(to_mod.skeleton.beats)
        for i, b in enumerate(to_mod.skeleton.beats):
            if b.type in (BeatType.CHECK, BeatType.PRACTICE, BeatType.RECAP):
                insert_idx = i
                break
        for j, mb in enumerate(moved_beats):
            to_mod.skeleton.beats.insert(insert_idx + j, mb)

        # Move objectives containing this entity
        moved_objs = []
        remaining_objs = []
        for obj in from_mod.objectives:
            if entity_id in (obj.entity_ids or []):
                moved_objs.append(obj)
            else:
                remaining_objs.append(obj)
        from_mod.objectives = remaining_objs

        existing_obj_ids = {o.id for o in to_mod.objectives}
        for obj in moved_objs:
            if obj.id not in existing_obj_ids:
                to_mod.objectives.append(obj)

        # Resequence
        for i, b in enumerate(from_mod.skeleton.beats if from_mod.skeleton else []):
            b.sequence = i
        for i, b in enumerate(to_mod.skeleton.beats):
            b.sequence = i

        after = {
            "entity_id": entity_id,
            "beats_moved": len(moved_beats),
            "objectives_moved": len(moved_objs),
        }
        return before, after

    def _apply_set_bloom_target(self, pkg: CoursePackage, edit: EditOperation) -> tuple[dict, dict]:
        """Set bloom level target for a module."""
        idx = edit.params["module_idx"]
        bloom_str = edit.params["bloom_level"]

        if idx < 0 or idx >= len(pkg.modules):
            raise EditError(f"Module index {idx} out of range")

        try:
            target_bloom = BloomLevel(bloom_str)
        except ValueError:
            raise EditError(f"Invalid bloom level: {bloom_str}")

        module = pkg.modules[idx]
        # Get current bloom from beats (module doesn't have a bloom_level field)
        current_bloom = "none"
        if module.skeleton and module.skeleton.beats:
            teach_beats = [b for b in module.skeleton.beats if b.type == BeatType.TEACH]
            if teach_beats:
                current_bloom = teach_beats[0].bloom_level.value

        before = {"module_idx": idx, "bloom_level": current_bloom}

        # Update beats to respect the new target
        if module.skeleton:
            for beat in module.skeleton.beats:
                if beat.type in (BeatType.TEACH, BeatType.EXAMPLE):
                    beat.bloom_level = target_bloom

        after = {"module_idx": idx, "bloom_level": target_bloom.value}
        return before, after

    def _apply_replace_beat_visual_asset(self, pkg: CoursePackage, edit: EditOperation) -> tuple[dict, dict]:
        module, beat = self._resolve_module_and_beat(pkg, edit)
        before = {
            "module_idx": edit.params["module_idx"],
            "beat_id": beat.id,
            "visual_asset_state": beat.visual_asset_state,
            "visual_assets": [item.document_image_asset_id for item in (beat.visual_assets or [])],
        }

        beat.visual_assets = [
            VisualAssetRef(
                document_image_asset_id=str(edit.params["document_image_asset_id"]),
                image_id=edit.params.get("image_id"),
                asset_type="source_document",
                source_document_id=edit.params.get("source_document_id"),
                page=edit.params.get("page"),
                caption=edit.params.get("caption"),
                alt_text=edit.params.get("alt_text"),
                selection_mode="manual",
                analysis_confidence=edit.params.get("analysis_confidence"),
                source_heading=edit.params.get("source_heading"),
            )
        ]
        beat.visual_asset_state = "manual_selected"

        after = {
            "module_idx": edit.params["module_idx"],
            "beat_id": beat.id,
            "visual_asset_state": beat.visual_asset_state,
            "visual_assets": [item.document_image_asset_id for item in beat.visual_assets],
        }
        return before, after

    def _apply_suppress_beat_visual_asset(self, pkg: CoursePackage, edit: EditOperation) -> tuple[dict, dict]:
        _module, beat = self._resolve_module_and_beat(pkg, edit)
        before = {
            "beat_id": beat.id,
            "visual_asset_state": beat.visual_asset_state,
            "visual_assets": [item.document_image_asset_id for item in (beat.visual_assets or [])],
        }
        beat.visual_assets = []
        beat.visual_asset_state = "manual_suppressed"
        after = {
            "beat_id": beat.id,
            "visual_asset_state": beat.visual_asset_state,
            "visual_assets": [],
        }
        return before, after

    def _apply_enable_auto_beat_visual_asset(self, pkg: CoursePackage, edit: EditOperation) -> tuple[dict, dict]:
        _module, beat = self._resolve_module_and_beat(pkg, edit)
        before = {
            "beat_id": beat.id,
            "visual_asset_state": beat.visual_asset_state,
            "visual_assets": [item.document_image_asset_id for item in (beat.visual_assets or [])],
        }
        beat.visual_assets = []
        beat.visual_asset_state = "auto_eligible"
        after = {
            "beat_id": beat.id,
            "visual_asset_state": beat.visual_asset_state,
            "visual_assets": [],
        }
        return before, after

    @staticmethod
    def _resolve_module_and_beat(pkg: CoursePackage, edit: EditOperation) -> tuple[CourseModule, Beat]:
        module_idx = int(edit.params["module_idx"])
        if module_idx < 0 or module_idx >= len(pkg.modules):
            raise EditError(f"Module index {module_idx} out of range")
        module = pkg.modules[module_idx]
        beat_id = str(edit.params["beat_id"])
        beats = module.skeleton.beats if module.skeleton else []
        for beat in beats:
            if beat.id == beat_id:
                return module, beat
        raise EditError(f"Beat {beat_id} not found in module {module_idx}")

    def _apply_force_include(self, pkg: CoursePackage, edit: EditOperation) -> tuple[dict, dict]:
        """Force include an entity — add a placeholder TEACH beat to a module."""
        entity_id = edit.params["entity_id"]
        target_module_idx = edit.params.get("module_idx", len(pkg.modules) - 1)

        if target_module_idx < 0 or target_module_idx >= len(pkg.modules):
            raise EditError(f"Module index {target_module_idx} out of range")

        module = pkg.modules[target_module_idx]
        before = {"entity_id": entity_id, "module_idx": target_module_idx}

        new_beat = Beat(
            id=str(uuid4()),
            type=BeatType.TEACH,
            bloom_level=BloomLevel.UNDERSTAND,
            entity_ids=[entity_id],
            content_points=[ContentPoint(
                point=f"Content for {entity_id}",
                source_chunk_id="",
                entity_ids=[entity_id],
            )],
            estimated_duration_seconds=90,
        )

        if module.skeleton is None:
            module.skeleton = ConversationSkeleton(beats=[])

        # Insert before CHECK/PRACTICE/RECAP
        insert_idx = len(module.skeleton.beats)
        for i, b in enumerate(module.skeleton.beats):
            if b.type in (BeatType.CHECK, BeatType.PRACTICE, BeatType.RECAP):
                insert_idx = i
                break
        module.skeleton.beats.insert(insert_idx, new_beat)

        for i, b in enumerate(module.skeleton.beats):
            b.sequence = i

        after = {"entity_id": entity_id, "beat_id": new_beat.id, "module_idx": target_module_idx}
        return before, after

    def _apply_force_exclude(self, pkg: CoursePackage, edit: EditOperation) -> tuple[dict, dict]:
        """Force exclude an entity — remove all beats containing only this entity."""
        entity_id = edit.params["entity_id"]
        idx = edit.params["module_idx"]

        if idx < 0 or idx >= len(pkg.modules):
            raise EditError(f"Module index {idx} out of range")

        module = pkg.modules[idx]
        before = {
            "entity_id": entity_id,
            "module_idx": idx,
            "beat_count": len(module.skeleton.beats) if module.skeleton else 0,
        }

        if module.skeleton:
            remaining = []
            for beat in module.skeleton.beats:
                beat_entities = set(beat.entity_ids or [])
                if entity_id in beat_entities:
                    beat_entities.discard(entity_id)
                    if beat_entities:
                        # Beat still has other entities, just remove this one
                        beat.entity_ids = [e for e in beat.entity_ids if e != entity_id]
                        remaining.append(beat)
                    # else: beat only had this entity, remove entirely
                else:
                    remaining.append(beat)
            module.skeleton.beats = remaining
            for i, b in enumerate(module.skeleton.beats):
                b.sequence = i

        # Remove objectives that only reference this entity
        module.objectives = [
            o for o in module.objectives
            if not (set(o.entity_ids or []) == {entity_id})
        ]
        # Remove entity from objectives that reference multiple entities
        for obj in module.objectives:
            if entity_id in (obj.entity_ids or []):
                obj.entity_ids = [e for e in obj.entity_ids if e != entity_id]

        after = {
            "entity_id": entity_id,
            "module_idx": idx,
            "beat_count": len(module.skeleton.beats) if module.skeleton else 0,
        }
        return before, after

    def _apply_regenerate_module(self, pkg: CoursePackage, edit: EditOperation) -> tuple[dict, dict]:
        """Mark a module for regeneration, with optional scoped semantics."""
        idx = edit.params["module_idx"]
        scope = str(edit.params.get("regeneration_scope") or "full_module")

        if idx < 0 or idx >= len(pkg.modules):
            raise EditError(f"Module index {idx} out of range")

        module = pkg.modules[idx]
        before = {
            "module_idx": idx,
            "title": module.title,
            "regeneration_scope": scope,
            "beat_count": len(module.skeleton.beats) if module.skeleton else 0,
        }

        if scope == "full_module":
            # Clear skeleton and assessment — will be regenerated.
            module.skeleton = ConversationSkeleton(beats=[])
            module.assessment = None

        after = {
            "module_idx": idx,
            "title": module.title,
            "regeneration_scope": scope,
            "target_beat_indices": list(edit.params.get("target_beat_indices") or []),
            "needs_regeneration": True,
        }
        return before, after

    def _apply_rename_module(self, pkg: CoursePackage, edit: EditOperation) -> tuple[dict, dict]:
        """Rename a module (title only, no regeneration needed)."""
        idx = edit.params["module_idx"]
        new_title = str(edit.params["new_title"])

        if idx < 0 or idx >= len(pkg.modules):
            raise EditError(f"Module index {idx} out of range")

        module = pkg.modules[idx]
        before = {"module_idx": idx, "title": module.title}
        module.title = new_title
        after = {"module_idx": idx, "title": new_title}
        return before, after
