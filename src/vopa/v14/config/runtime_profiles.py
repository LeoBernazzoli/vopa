"""Load model and concurrency profiles from YAML with env overrides."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

_ROOT = Path(__file__).parent
_MODELS_YAML = _ROOT / "models.yaml"
_CONCURRENCY_YAML = _ROOT / "concurrency.yaml"


@dataclass(frozen=True)
class ModelRoutingProfile:
    chat_setup: str
    chat_default: str
    ingestion_entity_extraction: str
    ingestion_relation_extraction: str
    ontology_mapping: str
    ontology_verification: str
    ontology_repair: str
    generation_default: str
    generation_quality: str


@dataclass(frozen=True)
class ConcurrencyProfile:
    entity_extraction_workers: int
    relation_extraction_workers: int
    ontology_mapping_workers: int
    predicate_verification_workers: int
    adaptive_enabled: bool
    adaptive_min_workers: int
    adaptive_max_workers: int
    adaptive_error_rate_high: float
    adaptive_throttle_factor: float
    adaptive_recovery_factor: float


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Invalid YAML structure in {path}")
    return data


def _env(name: str, default: str) -> str:
    return os.getenv(name, default)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def load_model_routing_profile() -> ModelRoutingProfile:
    data = _load_yaml(_MODELS_YAML)
    chat = data.get("chat", {})
    ingestion = data.get("ingestion", {})
    ontology = data.get("ontology", {})
    generation = data.get("generation", {})

    return ModelRoutingProfile(
        chat_setup=_env("VOPA_MODEL_CHAT_SETUP", str(chat.get("setup", "minimax/minimax-m2.5"))),
        chat_default=_env(
            "VOPA_MODEL_CHAT_DEFAULT", str(chat.get("default", "minimax/minimax-m2.5"))
        ),
        ingestion_entity_extraction=_env(
            "VOPA_MODEL_ENTITY_EXTRACTION",
            str(ingestion.get("entity_extraction", "qwen/qwen3-30b-a3b-instruct-2507")),
        ),
        ingestion_relation_extraction=_env(
            "VOPA_MODEL_RELATION_EXTRACTION",
            str(ingestion.get("relation_extraction", "qwen/qwen3-30b-a3b-instruct-2507")),
        ),
        ontology_mapping=_env(
            "VOPA_MODEL_ONTOLOGY_MAPPING",
            str(ontology.get("mapping", "qwen/qwen3-30b-a3b-instruct-2507")),
        ),
        ontology_verification=_env(
            "VOPA_MODEL_ONTOLOGY_VERIFICATION",
            str(ontology.get("verification", "deepseek/deepseek-v3.2")),
        ),
        ontology_repair=_env(
            "VOPA_MODEL_ONTOLOGY_REPAIR",
            str(ontology.get("repair", "deepseek/deepseek-v3.2")),
        ),
        generation_default=_env(
            "VOPA_MODEL_GENERATION_DEFAULT",
            str(generation.get("default", "qwen/qwen3-30b-a3b-instruct-2507")),
        ),
        generation_quality=_env(
            "VOPA_MODEL_GENERATION_QUALITY",
            str(generation.get("quality", "deepseek/deepseek-v3.2")),
        ),
    )


def load_concurrency_profile() -> ConcurrencyProfile:
    data = _load_yaml(_CONCURRENCY_YAML)
    stages = data.get("stages", {})
    adaptive = data.get("adaptive", {})

    return ConcurrencyProfile(
        entity_extraction_workers=_env_int(
            "VOPA_MAX_WORKERS_ENTITY_EXTRACTION", int(stages.get("entity_extraction", 64))
        ),
        relation_extraction_workers=_env_int(
            "VOPA_MAX_WORKERS_RELATION_EXTRACTION", int(stages.get("relation_extraction", 64))
        ),
        ontology_mapping_workers=_env_int(
            "VOPA_MAX_WORKERS_ONTOLOGY_MAPPING", int(stages.get("ontology_mapping", 128))
        ),
        predicate_verification_workers=_env_int(
            "VOPA_MAX_WORKERS_PREDICATE_VERIFICATION",
            int(stages.get("predicate_verification", 64)),
        ),
        adaptive_enabled=_env_bool(
            "VOPA_ADAPTIVE_CONCURRENCY_ENABLED", bool(adaptive.get("enabled", True))
        ),
        adaptive_min_workers=_env_int(
            "VOPA_ADAPTIVE_MIN_WORKERS", int(adaptive.get("min_workers", 8))
        ),
        adaptive_max_workers=_env_int(
            "VOPA_ADAPTIVE_MAX_WORKERS", int(adaptive.get("max_workers", 256))
        ),
        adaptive_error_rate_high=_env_float(
            "VOPA_ADAPTIVE_ERROR_RATE_HIGH", float(adaptive.get("error_rate_high", 0.08))
        ),
        adaptive_throttle_factor=_env_float(
            "VOPA_ADAPTIVE_THROTTLE_FACTOR", float(adaptive.get("throttle_factor", 0.75))
        ),
        adaptive_recovery_factor=_env_float(
            "VOPA_ADAPTIVE_RECOVERY_FACTOR", float(adaptive.get("recovery_factor", 1.10))
        ),
    )
