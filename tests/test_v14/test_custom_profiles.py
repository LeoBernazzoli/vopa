"""Tests for V17 D1: runtime custom output profiles."""

import logging

import pytest

from vopa.v14.generation.output_profiles import (
    BUILTIN_PROFILES,
    OUTPUT_FORMAT_PROFILES,
    get_profile,
    register_profile,
    unregister_profile,
)


@pytest.fixture(autouse=True)
def _cleanup_custom_profiles():
    yield
    custom_names = [
        name for name in list(OUTPUT_FORMAT_PROFILES.keys()) if name not in BUILTIN_PROFILES
    ]
    for name in custom_names:
        unregister_profile(name)


def _custom_profile(depth: str = "minimal") -> dict:
    return {
        "entities_per_module": 4,
        "beat_sequence": ["teach", "check"],
        "bloom_range": ["remember", "understand"],
        "depth": depth,
        "assessment": False,
    }


def test_register_custom_profile() -> None:
    register_profile("custom_test", _custom_profile())
    assert "custom_test" in OUTPUT_FORMAT_PROFILES


def test_get_profile_finds_custom_profile() -> None:
    register_profile("custom_summary", _custom_profile(depth="summary"))
    profile = get_profile("custom_summary")

    assert profile["depth"] == "summary"
    assert profile["entities_per_module"] == 4


def test_register_profile_missing_required_keys_raises() -> None:
    with pytest.raises(ValueError, match="missing required keys"):
        register_profile("bad_profile", {"entities_per_module": 3})


def test_overwrite_existing_profile_logs_warning(caplog) -> None:
    caplog.set_level(logging.WARNING)

    register_profile("custom_override", _custom_profile(depth="v1"))
    register_profile("custom_override", _custom_profile(depth="v2"))

    assert "Overwriting existing output profile" in caplog.text
    assert get_profile("custom_override")["depth"] == "v2"


def test_unregister_does_not_remove_builtin() -> None:
    result = unregister_profile("full_course")

    assert result is False
    assert "full_course" in OUTPUT_FORMAT_PROFILES


def test_unregister_custom_profile_removes_it() -> None:
    register_profile("custom_delete", _custom_profile())

    assert unregister_profile("custom_delete") is True
    with pytest.raises(ValueError):
        get_profile("custom_delete")
