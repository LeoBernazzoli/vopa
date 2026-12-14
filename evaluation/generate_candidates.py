#!/usr/bin/env python3
"""Generate candidate relation set for WS5 Phase 1 golden set annotation.

This script:
1. Loads the 3 Italian fixture documents
2. Creates simple chunks from the text
3. Uses OntologyMappingClient to extract triples
4. Saves candidate relations to JSON for manual annotation

Usage:
    PYTHONPATH=src python evaluation/generate_candidates.py
"""

import json
import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

import openai

from vopa.v14.llm.claude_provider import ClaudeLLMProvider
from vopa.v14.ontology.mapping_client import OntologyMappingClient
from vopa.v14.prompts import PromptManager

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


# OpenRouter adapter (from scripts/manual/run_textbook_pipeline.py)
@dataclass
class _TextBlock:
    text: str


@dataclass
class _AnthropicLikeResponse:
    content: list


class _OpenRouterMessages:
    """Translates Anthropic client.messages.create() to OpenAI chat completions via OpenRouter."""

    def __init__(self, openai_client: openai.OpenAI):
        self._client = openai_client

    def create(
        self, *, model: str, max_tokens: int, temperature: float, system: str, messages: list
    ) -> _AnthropicLikeResponse:
        oai_messages = [{"role": "system", "content": system}]
        for msg in messages:
            oai_messages.append({"role": msg["role"], "content": msg["content"]})

        response = self._client.chat.completions.create(
            model=model,
            temperature=temperature,
            messages=oai_messages,
        )
        text = response.choices[0].message.content or ""
        return _AnthropicLikeResponse(content=[_TextBlock(text=text)])


class OpenRouterAdapter:
    """Drop-in replacement for anthropic.Anthropic that routes through OpenRouter."""

    def __init__(self, api_key: str, timeout: float = 60.0):
        self._openai = openai.OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
            timeout=timeout,
        )
        self.messages = _OpenRouterMessages(self._openai)


FIXTURES_DIR = Path("tests/test_v14/fixtures")
OUTPUT_FILE = Path("evaluation/candidate_relations.json")


def load_fixture_docs():
    """Load the 3 Italian fixture documents."""
    docs = []
    for file in ["doc_haccp.md", "doc_qualita.md", "doc_sicurezza.md"]:
        path = FIXTURES_DIR / file
        with open(path, encoding="utf-8") as f:
            content = f.read()
        docs.append(
            {"id": file, "title": file.replace("_", " ").replace(".md", ""), "content": content}
        )
    return docs


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 100):
    """Simple chunking — split text into overlapping chunks."""
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(chunk)
        start += chunk_size - overlap
    return chunks


def main():
    """Generate candidate relation set using OntologyMappingClient."""

    # Check API key
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        logger.error("OPENROUTER_API_KEY not set in .env")
        sys.exit(1)

    # Initialize LLM and mapping client
    logger.info("Initializing OntologyMappingClient...")
    or_adapter = OpenRouterAdapter(api_key=api_key)
    llm = ClaudeLLMProvider(client=or_adapter, model="deepseek/deepseek-v3.2")
    prompt_manager = PromptManager()
    mapping_client = OntologyMappingClient(llm=llm, prompt_manager=prompt_manager)

    # Load fixture documents
    logger.info("Loading fixture documents...")
    docs = load_fixture_docs()
    logger.info(f"Loaded {len(docs)} documents")

    # Extract triples from each document
    all_candidates = []
    for doc in docs:
        logger.info(f"Processing {doc['id']}...")
        chunks = chunk_text(doc["content"])
        logger.info(f"  Created {len(chunks)} chunks")

        for i, chunk_content in enumerate(chunks):
            chunk_id = f"{doc['id']}_chunk_{i}"
            logger.info(f"  Mapping chunk {i + 1}/{len(chunks)}...")

            result = mapping_client.map_chunk_to_triples(
                chunk_id=chunk_id,
                chunk_text=chunk_content,
                context={"document_id": doc["id"], "document_title": doc["title"]},
            )

            if result and result.metrics.final_result.value == "success":
                for triple in result.triples:
                    candidate = {
                        "relation_id": f"{chunk_id}_rel_{len(all_candidates)}",
                        "subject": {
                            "id": triple.subject,
                            "label": triple.subject,
                            "type": triple.subject_class.value,
                        },
                        "predicate": triple.predicate.value,
                        "object": {
                            "id": triple.object,
                            "label": triple.object,
                            "type": triple.object_class.value,
                        },
                        "evidence_span": {
                            "document_id": doc["id"],
                            "chunk_id": triple.evidence_span.chunk_id,
                            "start_offset": triple.evidence_span.start_offset,
                            "end_offset": triple.evidence_span.end_offset,
                            "text_snippet": triple.evidence_span.text_snippet,
                        },
                        "confidence": triple.confidence,
                        "source": "ontology_mapping_client",
                    }
                    all_candidates.append(candidate)
                logger.info(f"  Extracted {len(result.triples)} triples from chunk {i + 1}")
            else:
                logger.warning(
                    f"  Mapping failed for chunk {i + 1}: {result.metrics.final_result.value if result else 'no result'}"
                )

    # Save candidates
    logger.info(f"Extracted {len(all_candidates)} total candidate relations")
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(
            {"candidates": all_candidates, "total": len(all_candidates)},
            f,
            indent=2,
            ensure_ascii=False,
        )

    logger.info(f"Saved candidates to {OUTPUT_FILE}")

    # Summary stats
    predicate_counts = {}
    for cand in all_candidates:
        pred = cand["predicate"]
        predicate_counts[pred] = predicate_counts.get(pred, 0) + 1

    logger.info("\nPredicate distribution:")
    for pred, count in sorted(predicate_counts.items(), key=lambda x: -x[1]):
        logger.info(f"  {pred}: {count}")

    # Check critical relation coverage
    critical_relations = ["hasDomain", "requiresSkill", "assessedBy", "atLevel", "partOf"]
    logger.info("\nCritical relation coverage (need ≥8 each):")
    for rel in critical_relations:
        count = predicate_counts.get(rel, 0)
        status = "✅" if count >= 8 else "❌"
        logger.info(f"  {status} {rel}: {count}")

    if len(all_candidates) >= 150:
        logger.info(f"\n✅ SUCCESS: {len(all_candidates)} candidates (target: ≥150)")
    else:
        logger.warning(f"\n⚠️  WARNING: {len(all_candidates)} candidates (target: ≥150)")


if __name__ == "__main__":
    main()
