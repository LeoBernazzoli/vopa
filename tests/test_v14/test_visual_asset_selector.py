"""Tests for canonical beat visual asset selection."""

from vopa.v14.generation.visual_asset_selector import (
    VisualAssetCandidate,
    apply_auto_visual_assets,
    rank_candidates_for_beat,
)
from vopa.v14.models.enums import BeatType, BloomLevel
from vopa.v14.models.runtime import Beat, ContentPoint, ConversationSkeleton, CourseModule


def _make_module() -> CourseModule:
    return CourseModule(
        id="mod_visual",
        title="Modulo visuale",
        skeleton=ConversationSkeleton(
            beats=[
                Beat(
                    id="beat_teach",
                    type=BeatType.TEACH,
                    topic="Password sicure",
                    bloom_level=BloomLevel.UNDERSTAND,
                    entity_ids=["ent_password"],
                    content_points=[
                        ContentPoint(
                            point="Usa password lunghe e univoche",
                            entity_ids=["ent_password"],
                        )
                    ],
                ),
                Beat(
                    id="beat_check",
                    type=BeatType.CHECK,
                    topic="Check",
                    entity_ids=["ent_password"],
                    question="Quale password e piu sicura?",
                ),
            ]
        ),
    )


def test_rank_candidates_requires_positive_overlap_and_skips_decorative():
    module = _make_module()
    ranked = rank_candidates_for_beat(
        module,
        "beat_teach",
        [
            VisualAssetCandidate(
                document_image_asset_id="img_decorative",
                decorative_candidate=True,
                candidate_entity_ids=["ent_password"],
                analysis_confidence=0.99,
            ),
            VisualAssetCandidate(
                document_image_asset_id="img_other",
                candidate_entity_ids=["ent_other"],
                analysis_confidence=0.95,
            ),
            VisualAssetCandidate(
                document_image_asset_id="img_match",
                candidate_entity_ids=["ent_password"],
                analysis_confidence=0.80,
            ),
        ],
    )

    assert [candidate.document_image_asset_id for candidate in ranked] == ["img_match"]


def test_rank_candidates_prefers_higher_overlap_then_confidence():
    module = _make_module()
    module.skeleton.beats[0].entity_ids = ["ent_password", "ent_mfa"]
    ranked = rank_candidates_for_beat(
        module,
        "beat_teach",
        [
            VisualAssetCandidate(
                document_image_asset_id="img_best",
                candidate_entity_ids=["ent_password", "ent_mfa"],
                analysis_confidence=0.60,
            ),
            VisualAssetCandidate(
                document_image_asset_id="img_second",
                candidate_entity_ids=["ent_password"],
                analysis_confidence=0.95,
            ),
        ],
    )

    assert [candidate.document_image_asset_id for candidate in ranked] == ["img_best", "img_second"]


def test_apply_auto_visual_assets_respects_manual_states_and_max_one_asset():
    module = _make_module()
    module.skeleton.beats[0].visual_asset_state = "manual_suppressed"

    attached = apply_auto_visual_assets(
        module,
        [
            VisualAssetCandidate(
                document_image_asset_id="img_match",
                candidate_entity_ids=["ent_password"],
                analysis_confidence=0.80,
            )
        ],
    )

    assert attached == {}
    assert module.skeleton.beats[0].visual_assets == []
    assert module.skeleton.beats[1].visual_assets == []


def test_apply_auto_visual_assets_attaches_single_auto_asset_to_eligible_beat():
    module = _make_module()

    attached = apply_auto_visual_assets(
        module,
        [
            VisualAssetCandidate(
                document_image_asset_id="img_match",
                image_id="image-1",
                source_document_id="doc-1",
                page=3,
                caption="Schema password",
                alt_text="Schema password",
                source_heading="Password",
                candidate_entity_ids=["ent_password"],
                analysis_confidence=0.88,
            )
        ],
    )

    assert list(attached) == ["beat_teach"]
    assert module.skeleton.beats[0].visual_assets[0].document_image_asset_id == "img_match"
    assert module.skeleton.beats[0].visual_assets[0].selection_mode == "auto"
    assert module.skeleton.beats[1].visual_assets == []
