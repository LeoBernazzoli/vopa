# V15 + LangChain + Backend Integration Blueprint

## Purpose

This document closes the remaining open integration questions:

1. how `V15 complete` enters the runtime backend without creating duplication
2. what the concrete canonical course object is
3. how to bridge `V15 CoursePackage -> backend materials/modules/editor`
4. which LangChain tools should exist first
5. how to make `SCORM` and `PPTX` reliable after editing
6. which current backend components stay transitional and which become final

This is the execution blueprint for the production target architecture.

## Final Decision Summary

The production system should converge to this stack:

- `V15 complete` is the domain engine
- `backend/` is the application shell
- `LangChain` is the orchestration and tool-calling runtime
- `FalkorDB + GraphRAG` are the retrieval projection layer

The key design choice is:

- do **not** make the editor the canonical course state
- do **not** make the serving graph the canonical knowledge state

Canonical state must live in:

- V15 CKB for knowledge
- V15 CoursePackage for course intelligence

Everything else is a projection, cache, adapter, or runtime interface.

## 1. Component Ownership

### V15 owns

- ingestion intelligence
- CKB structure
- course configuration semantics
- scope resolution
- module clustering
- blueprint generation
- skeleton generation
- assessment generation
- package assembly
- selective regeneration
- review state machine
- canonical SCORM and slide export logic

### Backend owns

- users / orgs / auth
- projects
- document upload lifecycle
- job orchestration
- SSE progress
- chat session persistence
- materials as product-facing objects
- editor APIs
- export records and download lifecycle

### LangChain owns

- intent routing
- tool calling
- editor agent orchestration
- retrieval composition
- future planner/multi-step agent behavior

### FalkorDB / GraphRAG own

- runtime graph retrieval projection
- semantic graph querying
- serving-time evidence access

## 2. Canonical Runtime Contracts

The system must use three explicit runtime contracts.

## 2.1 Knowledge Canonical Form

Owner:

- V15 CKB

Unit of ownership:

- `project-level CKB`, not just document-level fragments

Reason:

- the product promise is a project/company knowledge layer
- V15 is strongest on cross-document knowledge
- current per-document serving graphs are one reason multi-document retrieval is weak

### Required fields

- entities with stable IDs
- relations with evidence
- chunks with provenance
- hierarchy / clustering context
- ingestion metadata and quality stats

### Persistence decision

Do **not** make FalkorDB the only durable truth.

Production persistence should be:

- canonical CKB artifact persisted per project
- serving projection pushed into FalkorDB

### Recommended persistence shape

Use:

- DB metadata row
- blob storage for canonical serialized CKB artifact

Recommended backend entity:

- `ProjectKnowledgeBase`

Recommended fields:

- `id`
- `project_id`
- `ckb_id`
- `status`
- `version`
- `storage_path`
- `metadata_json`
- `document_ids`
- `graph_name`
- `ingestion_stats_json`
- `created_at`
- `updated_at`

## 2.2 Course Canonical Form

Owner:

- V15 `CoursePackage`

This is the production source for:

- learning structure
- module sequencing
- objectives
- beats
- assessments
- review state
- selective regeneration
- SCORM/PPTX export source data

### Required fields

Already present in `src/vopa/v14/models/runtime.py`:

- metadata
- learner_context
- glossary
- course_opening
- course_closing
- modules
- generation_metadata
- output_format
- admin_instructions

### Persistence decision

This object must be persisted as a first-class product artifact.

Recommended backend entity:

- `MaterialCanonicalState`

Recommended fields:

- `material_id`
- `ckb_id`
- `course_config_json`
- `blueprint_json`
- `package_json`
- `package_id`
- `blueprint_id`
- `review_state`
- `generation_engine`
- `package_version`
- `created_at`
- `updated_at`

Reason for a dedicated canonical state record:

- `Material` should remain the product-facing aggregate
- but the V15 package should not be hidden inside ad hoc module rows only

## 2.3 Editor Canonical Form

Owner:

- backend editor projection derived from `CoursePackage`

This is the critical design choice:

- the editor should not directly become the course truth
- the editor should be a deterministic projection of the course package, plus controlled overlays

### Final model

For each module, maintain:

1. `base_projection_json`
   - deterministic projection from `CourseModule`
2. `overlay_ops_json`
   - user/AI presentation edits that do not rewrite course semantics
3. `resolved_content_json`
   - merged view used by studio rendering

### Why this is necessary

Reverse-mapping arbitrary rich editor blocks back into:

- objectives
- beats
- retrieval context
- assessments

is not reliable enough for production.

A projection + overlay architecture solves that.

## 3. Edit Types: explicit separation

This is the most important runtime rule.

The system must separate edit types.

## 3.1 Semantic course edits

These change the course intelligence.

Examples:

- rename module
- split module
- merge modules
- move concept/entity
- change Bloom target
- force include/exclude topic
- regenerate module

These should map to:

- V15 `EditOperation`
- V15 `ReviewStateMachine`
- V15 selective regeneration

## 3.2 Presentation edits

These change the rendered/editorial presentation, not the semantic package structure.

Examples:

- rephrase a paragraph
- add a callout
- add an image placeholder
- insert a table/columns block
- tighten wording
- update speaker notes wording

These should map to:

- `overlay_ops_json`

They should **not** immediately mutate the canonical `CoursePackage` unless explicitly promoted.

## 3.3 Mixed edits

Examples:

- "split this module into two and rewrite the first half for entry-level learners"
- "move this concept to module 3 and add a scenario exercise"

These should be decomposed by the agent into:

- semantic package edit(s)
- regeneration
- overlay edits if needed

## 4. Bridge: V15 CoursePackage -> backend Material / MaterialModule

We need a deterministic bridge service.

Recommended new service:

- `backend/services/package_projection.py`

Responsibilities:

- convert V15 `CoursePackage` into backend-facing material/module projections
- populate editor payloads
- preserve stable module identity mapping

## 4.1 Projection rules

### Material-level mapping

Map from `CoursePackage` to `Material`:

- `title` <- package.metadata.title
- `description` <- derived from opening/overview/config
- `module_count` <- len(package.modules)
- `total_duration_minutes` <- package.metadata.estimated_duration_minutes
- `status` <- based on package/review/export lifecycle
- `config` <- source course config, not derived editor content

### MaterialCanonicalState mapping

Map from:

- `CourseConfig`
- `CourseBlueprint`
- `CoursePackage`

to one persisted canonical row.

### Module-level mapping

Map from `CourseModule` to `MaterialModule`:

- `title` <- module.title
- `order_index` <- module.sequence_order
- `duration_minutes` <- module.estimated_duration_minutes
- `bloom_level` <- dominant objective/teach beat Bloom
- `source_entity_ids` <- retrieval_context.primary_entity_ids
- `source_chunk_ids` <- retrieval_context.primary_chunk_ids
- `assessment` <- rendered assessment projection
- `content_json` <- resolved editor projection
- `content_html` <- resolved HTML projection
- `content_md` <- optional convenience cache only

### Required module identity field

Add:

- `canonical_module_id`

to `MaterialModule`, mapped from `CourseModule.id`.

Without this, regeneration and overlays will drift.

## 4.2 Base projection format

Recommended new deterministic renderer:

- `CourseModule -> DocumentJson`

This renderer should not go through "generate markdown and parse back".
It should construct `DocumentJson` directly from:

- module title
- objectives
- beat sequence
- assessment
- transitions
- selected notes

Recommended sections in base projection:

1. module title
2. objectives
3. hook / intro
4. concept explanation blocks from TEACH/EXAMPLE beats
5. practice/check blocks
6. recap / transfer
7. assessment summary or linked check blocks

### Important rule

`content_md` becomes a convenience projection, not the canonical editable representation.

## 4.3 Overlay operations

Recommended operation classes:

- `replace_block_content`
- `insert_block_after`
- `delete_block`
- `move_block`
- `update_media`
- `update_notes`
- `replace_text_span`

Recommended new field on `MaterialModule`:

- `overlay_ops_json`

Optional derived field:

- `base_content_json`

Resolved content:

- `resolved_content_json`

If schema changes must stay minimal, `content_json` can be the resolved view and `overlay_ops_json` + `canonical_module_id` can be added first.

## 5. CourseConfig bridge

The current product config is backend-driven and partially heuristic.
V15 expects a real `CourseConfig`.

Recommended new service:

- `backend/services/course_config_adapter.py`

Responsibilities:

- map `Material.config` to V15 `CourseConfig`
- validate the result
- make format intent explicit

## 5.1 Mapping rules

### Source documents

Map:

- `Material.source_document_ids`

to:

- `CourseConfig.scope.source_documents`

These should point to the project-level canonical CKB scope, not ad hoc graph names only.

### Audience

Map:

- `audience`, `role`, `level`, `seniority`, `department`

to:

- `CourseConfig.audience`

### Structure

Map:

- `module_count`
- `total_duration_minutes`
- `difficulty`
- `max_bloom_level`
- module format preferences

to:

- `CourseConfig.structure`

### Output format

Important distinction:

- `output_format` in V15 is a generation profile
- `export_format` in backend is delivery packaging

Do not collapse them.

Recommended internal split:

- `generation_profile`
- `preferred_export_formats`

## 6. Upload and knowledge flow

### Final flow

1. user uploads document(s)
2. backend stores raw file
3. backend calls V15 ingestion service
4. V15 produces/updates project CKB
5. project CKB is persisted canonically
6. serving projection is updated in FalkorDB
7. GraphRAG-facing graph is refreshed

### Required change from current backend

Current backend is too document-centric at serving time.

Production target:

- build toward one project CKB and one project retrieval view

Recommended serving graph naming:

- `kg_project_{project_id}`

Document-specific metadata should remain queryable inside that graph or in side metadata.

### Transitional allowance

Document graphs may continue to exist temporarily, but project-level retrieval should become the preferred path.

## 7. Generation flow

### Final flow

1. user configures material through chat
2. backend stores `Material`
3. `course_config_adapter` builds V15 `CourseConfig`
4. backend loads canonical project CKB
5. V15 `GenerationService` generates blueprint/package
6. canonical package state is persisted
7. package is projected into material/modules/editor rows
8. progress and status are published through SSE

### New service

- `backend/services/material_generation_runtime.py`

Responsibilities:

- orchestrate V15 generation for a backend material
- persist canonical state
- project to material/module rows
- publish progress events

### Worker integration

`backend/worker.py` should eventually call this service instead of the current ad hoc `backend.services.content_generator.generate_material`.

## 8. Editing flow

### Final flow

1. user issues edit in chat or UI
2. LangChain editor agent loads:
   - package
   - module projection
   - retrieval evidence if needed
3. agent classifies the edit:
   - semantic
   - presentation
   - mixed
4. backend executes the correct path
5. canonical state or overlay state is updated
6. module projection is rebuilt
7. editor receives refreshed resolved module payload

### Required new services

- `backend/services/editor_runtime.py`
- `backend/services/editor_projection_merge.py`
- `backend/services/langchain_editor_agent.py`

### Semantic edit path

Implementation:

- translate request to V15 `EditOperation`
- call `GenerationService.apply_edit(...)`
- persist updated package
- rebuild affected module projections

### Presentation edit path

Implementation:

- create overlay operations
- apply them over the deterministic base projection
- persist resolved view

### Mixed path

Implementation:

- break request into multiple operations
- execute semantic path first
- rebuild base projection
- reapply overlays

## 9. LangChain tool inventory

LangChain should wrap real backend/domain services.

## 9.1 Retrieval tools

- `get_project_knowledge_summary(project_id)`
- `get_project_entities(project_id, filters=None)`
- `get_project_relations(project_id, filters=None)`
- `get_source_chunks(project_id, entity_ids=None, chunk_ids=None)`
- `get_image_evidence(project_id, entity_ids=None)`
- `ask_graph_semantically(project_id, question)`
- `get_material_canonical_state(material_id)`
- `get_module_projection(material_id, module_id)`
- `get_section_projection(material_id, module_id, locator)`

## 9.2 Action tools

- `apply_course_edit(material_id, operation_type, params, reason)`
- `regenerate_module(material_id, module_id, reason=None)`
- `apply_presentation_patch(material_id, module_id, patch_ops)`
- `rewrite_section(material_id, module_id, locator, instructions)`
- `add_block(material_id, module_id, after_locator, block_spec)`
- `export_material(material_id, format)`

## 9.3 First LangChain implementation priority

The first tools to implement should be:

1. `get_module_projection`
2. `get_material_canonical_state`
3. `ask_graph_semantically`
4. `get_source_chunks`
5. `apply_course_edit`
6. `apply_presentation_patch`

This is enough to make the editor agent real.

## 10. Export architecture

## 10.1 SCORM

Production export should prefer:

- canonical package -> export renderer

not:

- editor markdown/html as source of truth

Reason:

- SCORM correctness depends on stable course structure, module identity, and assessment alignment

### Export path

Recommended new service:

- `backend/services/export_runtime.py`

For SCORM:

1. load canonical package
2. apply active presentation overlays to projection-aware content where appropriate
3. render/export through V15 SCORM exporter when possible
4. validate package with SCORM validator
5. store export record and artifact

## 10.2 PPTX

PPTX should also prefer canonical package export.

Use:

- canonical module sequence
- beat structure
- notes / overlays
- deterministic slide renderer

The current backend assembler can remain transitional, but the long-term source should be package-driven export.

## 10.3 Transitional export rule

Until V15 package-driven export is fully wired into backend:

- SCORM and PPTX exports should be explicitly routed by engine
- avoid silently mixing package-driven and markdown-driven exports without metadata

Recommended export metadata:

- `export_engine`: `v15` | `backend_assembler`

## 11. Current components: final vs transitional

## 11.1 Final or near-final

- `backend/routers/*` as API shell
- `backend/models/material.py` as product-facing material aggregate
- `backend/services/sse.py`
- `backend/services/graphrag.py` as semantic retrieval tool
- V15 generation models and services
- V15 selective regeneration and review state machine

## 11.2 Transitional

- `backend/services/content_generator.py` as primary generation engine
- `backend/services/document_converter.py` as the main bridge for all editor/export semantics
- frontend-owned execution of chat edit actions
- document-level only serving graph logic

## 11.3 To replace or wrap

- `backend.worker.generate_material` should route to V15 generation runtime
- `backend.services.chat` editor logic should be wrapped/replaced by LangChain-driven editor runtime
- `backend/services/assembler.py` should become an engine router, not the universal export truth

## 12. Concrete schema changes

Recommended minimal schema additions:

### `materials`

Add:

- `generation_engine` (`v15` / transitional variants)
- `canonical_state_version`
- `review_state`
- `ckb_id`
- `blueprint_id`
- `package_id`

### New table: `material_canonical_states`

Fields:

- `material_id` unique FK
- `course_config_json`
- `blueprint_json`
- `package_json`
- `package_hash`
- `created_at`
- `updated_at`

### `material_modules`

Add:

- `canonical_module_id`
- `base_content_json`
- `overlay_ops_json`
- `projection_version`

### New table: `material_canonical_versions`

Fields:

- `material_id`
- `version_number`
- `source` (`generation`, `semantic_edit`, `presentation_edit`, `restore`)
- `package_json`
- `reason`
- `created_at`

Reason:

- current `module_versions` are useful but too module-local for canonical package versioning

## 13. Recommended file-level implementation map

### New backend services

- `backend/services/course_config_adapter.py`
- `backend/services/material_generation_runtime.py`
- `backend/services/material_canonical_store.py`
- `backend/services/package_projection.py`
- `backend/services/editor_runtime.py`
- `backend/services/editor_projection_merge.py`
- `backend/services/export_runtime.py`
- `backend/services/langchain_tools.py`
- `backend/services/langchain_editor_agent.py`

### Existing files to refactor

- `backend/worker.py`
- `backend/services/chat.py`
- `backend/services/ingest.py`
- `backend/routers/materials.py`
- `backend/models/material.py`
- `backend/schemas/chat.py`
- `backend/schemas/material.py`

## 14. Order of implementation

### Step 1

Implement canonical persistence and config bridge:

- `course_config_adapter`
- `material_canonical_store`
- schema fields for `ckb_id`, `package_id`, `canonical_module_id`

### Step 2

Implement V15 generation runtime behind backend:

- worker path delegates to V15 generation service
- canonical state persisted
- projection service writes material/modules

### Step 3

Implement package-driven editor projection:

- `CourseModule -> DocumentJson`
- overlay ops model
- resolved module payload generation

### Step 4

Implement LangChain editor runtime:

- tool wrappers
- intent classification
- semantic vs presentation edit routing

### Step 5

Move SCORM and PPTX export to canonical package source:

- engine routing
- validation
- export metadata

## 15. Done criteria

The integration is successful only when all of these are true:

1. upload updates a project-level canonical knowledge asset
2. generation runs from V15 and persists a canonical package
3. backend materials/modules are projections of that package
4. editor actions are server-owned
5. semantic edits use V15 edit/regeneration
6. presentation edits survive save/reload/export through overlays
7. SCORM export comes from canonical package state
8. PPTX export comes from canonical package state
9. LangChain tools operate on real services, not prompt-only hacks

## Final Statement

The missing integration components are now defined.

The decisive production rule is:

- `CKB` is the canonical knowledge truth
- `CoursePackage` is the canonical course truth
- `editor content` is a projection plus overlays

If we keep that rule, V15, backend, LangChain, SCORM, PPTX, and editing can fit into one production system without creating a third architecture.
