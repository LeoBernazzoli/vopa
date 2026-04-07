"""V15 Output Format Profiles.

Defines the output format profiles that control how the generation pipeline
produces content for different use cases (full course, exercises, concept map, etc.).
"""

import logging

logger = logging.getLogger(__name__)


OUTPUT_FORMAT_PROFILES: dict[str, dict] = {
    "full_course": {
        "entities_per_module": 6,
        "beat_sequence": ["hook", "teach", "example", "check", "practice", "recap"],
        "bloom_range": ["remember", "understand", "apply", "analyze", "evaluate"],
        "depth": "standard",
        "assessment": True,
    },
    "exercises_only": {
        "entities_per_module": 10,
        "beat_sequence": ["check", "practice"],
        "bloom_range": ["apply", "analyze", "evaluate"],
        "depth": "minimal",
        "assessment": True,
    },
    "concept_map": {
        "entities_per_module": None,  # all entities, no modules
        "beat_sequence": [],  # no beats
        "bloom_range": [],
        "depth": None,
        "assessment": False,
        "output_type": "graph",
    },
    "remedial": {
        "entities_per_module": 4,
        "beat_sequence": ["teach", "check"],
        "bloom_range": ["remember", "understand"],
        "depth": "extended",
        "assessment": True,
    },
    "deep_dive": {
        "entities_per_module": 3,
        "beat_sequence": ["hook", "teach", "example", "check", "practice", "recap"],
        "bloom_range": ["understand", "apply", "analyze", "evaluate"],
        "depth": "deep",
        "assessment": True,
    },
    "summary": {
        "entities_per_module": 8,
        "beat_sequence": ["teach", "recap"],
        "bloom_range": ["remember", "understand"],
        "depth": "minimal",
        "assessment": False,
    },
}

VALID_OUTPUT_FORMATS: set[str] = set(OUTPUT_FORMAT_PROFILES.keys())
BUILTIN_PROFILES: set[str] = set(OUTPUT_FORMAT_PROFILES.keys())
_REQUIRED_PROFILE_KEYS = {"entities_per_module", "beat_sequence", "bloom_range"}


def get_profile(output_format: str) -> dict:
    """Get the output format profile for a given format.

    Args:
        output_format: One of the valid output format strings.

    Returns:
        Profile dictionary with generation parameters.

    Raises:
        ValueError: If output_format is not valid.
    """
    if output_format not in OUTPUT_FORMAT_PROFILES:
        raise ValueError(
            f"Unknown output_format '{output_format}'. "
            f"Valid formats: {sorted(VALID_OUTPUT_FORMATS)}"
        )
    return OUTPUT_FORMAT_PROFILES[output_format]


def register_profile(name: str, profile: dict) -> None:
    """Register or overwrite an output profile at runtime."""
    if not name or not isinstance(name, str):
        raise ValueError("Profile name must be a non-empty string")
    if not isinstance(profile, dict):
        raise ValueError("Profile must be a dictionary")

    missing = sorted(_REQUIRED_PROFILE_KEYS - set(profile.keys()))
    if missing:
        raise ValueError(
            f"Profile '{name}' missing required keys: {missing}"
        )

    if name in OUTPUT_FORMAT_PROFILES:
        logger.warning("Overwriting existing output profile: %s", name)

    OUTPUT_FORMAT_PROFILES[name] = dict(profile)
    VALID_OUTPUT_FORMATS.add(name)


def unregister_profile(name: str) -> bool:
    """Unregister a custom runtime profile.

    Built-in profiles are immutable and cannot be removed.
    """
    if name in BUILTIN_PROFILES:
        return False
    if name not in OUTPUT_FORMAT_PROFILES:
        return False

    OUTPUT_FORMAT_PROFILES.pop(name, None)
    VALID_OUTPUT_FORMATS.discard(name)
    return True
