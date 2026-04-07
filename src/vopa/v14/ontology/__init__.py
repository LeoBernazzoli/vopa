"""WS5 Ontology Layer for VOPA V14.

This module implements the Phase 1 ontology mapping and validation pipeline:

Components:
- constants: Ontology vocabulary (classes, predicates)
- schema: JSON schema definitions for LLM output
- mapping_client: Schema-locked LLM client with retry/reject protocol
- shacl_validator: SHACL validation engine
- cycle_validator: Cycle detection for prerequisiteOf/partOf
- grounding_scorer: Evidence-based grounding score
- consensus_scorer: Multi-pass consensus detection
- confidence_calculator: Unified confidence formula
- contradiction_detector: Asymmetric inverse and type mismatch detection
- territory_classifier: Known vs unknown chunk routing
- repair_loop: SHACL repair with max 3 attempts
- run_metadata: Pipeline run versioning and tracking

Phase 1 Serving Policy:
- Serve ONLY: known territory + SHACL-validated triples
- Unknown/candidate: log-only, excluded from serving
"""

__all__ = [
    "constants",
    "schema",
    "mapping_client",
    "shacl_validator",
    "cycle_validator",
    "repair_loop",
]
