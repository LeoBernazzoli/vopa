"""Shared fixtures for V14 tests."""

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from vopa.v14.models.config import (
    Audience,
    CourseAssessment,
    CourseConfig,
    ModuleFormat,
    Scope,
    ScopeDocument,
    Structure,
    VoiceConfig,
)
from vopa.v14.models.enums import (
    AssessmentStyle,
    CheckFrequency,
    CourseDifficulty,
    DocumentPriority,
    InteractionLevel,
    MisconceptionCategory,
    Seniority,
    Tone,
    VoiceFlexibility,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


class MockLLMProvider:
    """Deterministic mock LLM for testing.

    Returns predictable responses that are structurally valid
    for all pipeline phases.
    """

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
        temperature: float = 0.3,
    ) -> str:
        # Return contextual responses based on prompt content
        if "domanda di valutazione" in system_prompt.lower() or "question" in system_prompt.lower():
            return "Quali sono i principi fondamentali di questo concetto e come si applicano?"
        if "module_prompt" in system_prompt.lower() or "instructional designer" in system_prompt.lower():
            return (
                "## Prompt per Voice Agent\n\n"
                "Questo modulo copre i concetti fondamentali. "
                "Usa un tono professionale e interattivo. "
                "Verifica la comprensione ogni 60 secondi. "
                "Anticipa le misconcezioni comuni tra terminologia simile."
            )
        return "Risposta generata dal mock LLM per il contesto fornito."

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
        temperature: float = 0.1,
    ) -> dict[str, Any] | list:
        # Wrong answers
        if "risposte errate" in system_prompt.lower() or "wrong" in system_prompt.lower():
            return [
                {
                    "pattern": "Confonde il concetto con un termine simile",
                    "misconception_type": "terminology_confusion",
                    "correction_hint": "Attenzione alla differenza specifica.",
                },
                {
                    "pattern": "Descrizione troppo generica",
                    "misconception_type": "oversimplification",
                    "correction_hint": "Considera tutti gli aspetti del concetto.",
                },
                {
                    "pattern": "Applica conoscenze pregresse errate",
                    "misconception_type": "prior_knowledge_interference",
                    "correction_hint": "Questo contesto ha regole specifiche.",
                },
            ]

        # Conversational criteria
        if "indicatori" in system_prompt.lower() or "criteria" in system_prompt.lower():
            return {
                "indicators": [
                    "Usa la terminologia corretta",
                    "Distingue tra concetti correlati",
                    "Applica il concetto a scenari pratici",
                ],
                "minimum_for_pass": 2,
            }

        # Misconceptions
        if "misconcezioni" in system_prompt.lower():
            return {
                "items": [
                    {
                        "category": "terminology_confusion",
                        "description": "Confusione tra termini simili",
                        "trigger_phrases": ["è la stessa cosa", "sono uguali"],
                        "entity_index": 0,
                        "correction_approach": "Chiarire le differenze specifiche",
                    },
                    {
                        "category": "oversimplification",
                        "description": "Visione troppo semplificata",
                        "trigger_phrases": ["basta fare", "è semplice"],
                        "entity_index": 1,
                        "correction_approach": "Approfondire i dettagli",
                    },
                ]
            }

        # Directives (skeleton)
        if "directive" in system_prompt.lower():
            return {
                "hook": "Apri con uno scenario reale del settore.",
                "practice": "Proponi un caso pratico integrativo.",
                "practice_prompt": "Come gestiresti questa situazione?",
                "recap": "Riassumi i punti chiave discussi.",
            }

        return {"result": "mock response"}


class MockEmbeddingProvider:
    """Mock embedding provider that returns deterministic vectors."""

    def __init__(self, dimension: int = 16):
        self.dimension = dimension
        self._cache: dict[str, list[float]] = {}

    def embed(self, text: str) -> list[float]:
        if text in self._cache:
            return self._cache[text]
        # Generate a deterministic vector from text hash
        import hashlib
        h = hashlib.sha256(text.encode()).hexdigest()
        vec = [int(h[i:i+2], 16) / 255.0 for i in range(0, self.dimension * 2, 2)]
        self._cache[text] = vec
        return vec


@pytest.fixture
def mock_llm():
    """Mock LLM provider for testing."""
    return MockLLMProvider()


@pytest.fixture
def mock_embeddings():
    """Mock embedding provider for testing."""
    return MockEmbeddingProvider()


@pytest.fixture
def sample_multidoc_config():
    """Config factory for multi-document scenarios."""
    def _make(doc_ids: list[str]) -> CourseConfig:
        return CourseConfig(
            title="Corso Sicurezza e Qualità",
            language="it",
            audience=Audience(
                role="responsabile qualità",
                seniority=Seniority.MID,
                department="Qualità e Sicurezza",
                learning_context="Formazione obbligatoria",
            ),
            scope=Scope(
                source_documents=[
                    ScopeDocument(document_id=did, priority=DocumentPriority.PRIMARY)
                    for did in doc_ids
                ],
            ),
            structure=Structure(
                target_duration_minutes=45,
                max_modules=5,
                difficulty=CourseDifficulty.INTERMEDIATE,
                module_format=ModuleFormat(
                    include_hook=True,
                    include_practice=True,
                    include_recap=True,
                    check_frequency=CheckFrequency.PER_CONCEPT,
                ),
            ),
            voice=VoiceConfig(
                tone=Tone.PROFESSIONAL,
                interaction_level=InteractionLevel.HIGH,
                flexibility=VoiceFlexibility.BALANCED,
            ),
            assessment=CourseAssessment(
                assessment_style=AssessmentStyle.MIXED,
                passing_score=0.7,
            ),
        )
    return _make
