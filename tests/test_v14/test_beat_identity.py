"""Tests for stable beat identity helpers."""

from copy import deepcopy

from vopa.v14.generation.beat_identity import (
    assign_stable_beat_ids,
    resolve_effective_beat_entity_ids,
    stable_beat_id,
)
from vopa.v14.models.enums import BeatType, BloomLevel
from vopa.v14.models.runtime import (
    Beat,
    ContentPoint,
    ConversationSkeleton,
    CourseModule,
    ModuleObjective,
)


def _make_module(module_id: str = "mod_a") -> CourseModule:
    teach = Beat(
        id="teach-old",
        sequence=0,
        type=BeatType.TEACH,
        topic="Login sicuro",
        bloom_level=BloomLevel.UNDERSTAND,
        content_points=[
            ContentPoint(
                point="Attiva MFA prima dell'accesso",
                entity_ids=["ent_login", "ent_mfa"],
            )
        ],
    )
    check = Beat(
        id="check-old",
        sequence=1,
        type=BeatType.CHECK,
        topic="Verifica login",
        question="Quale controllo viene prima del login?",
        expected_answer="Attivare MFA",
        linked_teach_beat_id="teach-old",
    )
    return CourseModule(
        id=module_id,
        title="Modulo login",
        objectives=[
            ModuleObjective(
                statement="Applicare MFA al login",
                bloom_level=BloomLevel.UNDERSTAND,
                entity_ids=["ent_login", "ent_mfa"],
            )
        ],
        skeleton=ConversationSkeleton(beats=[teach, check]),
    )


def test_stable_beat_id_ignores_sequence_for_semantically_equal_beat():
    module = _make_module()
    beat = deepcopy(module.skeleton.beats[0])
    baseline = stable_beat_id(module.id, beat, module)

    reordered = deepcopy(beat)
    reordered.sequence = 99
    assert stable_beat_id(module.id, reordered, module) == baseline


def test_stable_beat_id_changes_when_beat_moves_between_modules():
    module_a = _make_module("mod_a")
    module_b = _make_module("mod_b")
    beat = deepcopy(module_a.skeleton.beats[0])

    assert stable_beat_id(module_a.id, beat, module_a) != stable_beat_id(
        module_b.id, beat, module_b
    )


def test_resolve_effective_beat_entity_ids_falls_back_to_linked_teach_and_objectives():
    module = _make_module()
    check = module.skeleton.beats[1]

    assert resolve_effective_beat_entity_ids(module, check) == ["ent_login", "ent_mfa"]


def test_assign_stable_beat_ids_sets_missing_entities_and_updates_check_link():
    module = _make_module()
    old_teach_id = module.skeleton.beats[0].id

    old_to_new = assign_stable_beat_ids(module)

    teach = module.skeleton.beats[0]
    check = module.skeleton.beats[1]

    assert teach.id.startswith("beat_")
    assert check.id.startswith("beat_")
    assert teach.entity_ids == ["ent_login", "ent_mfa"]
    assert check.entity_ids == ["ent_login", "ent_mfa"]
    assert old_to_new[old_teach_id] == teach.id
    assert check.linked_teach_beat_id == teach.id
