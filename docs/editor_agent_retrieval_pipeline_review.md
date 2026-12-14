# Editor Agent, Retrieval, and Pipeline Review

## Scope

This note summarizes the current VOPA flow as implemented in the repository, with a focus on:

- how the runtime FalkorDB knowledge graphs are actually built
- which KG information is used to generate a course
- where the current retrieval pipeline is strong
- where the current pipeline is lossy or incomplete
- what this implies for a future agentic runtime with tool calling and SSE

The goal is not to compare frameworks in the abstract. The goal is to understand what retrieval must do if the agent is expected to:

- talk to the user about the uploaded documents
- plan course structure
- retrieve grounded evidence for course generation
- edit generated modules through chat

## User Journey Today

Current product flow:

1. User uploads one or more documents.
2. Ingestion analyzes the document and stores a knowledge graph in FalkorDB.
3. The user chats with the system while defining the training material.
4. Structure is proposed from KG data.
5. Content generation runs through a 3-agent pipeline:
   - Director
   - Researcher
   - Writer
6. The user can later edit the generated module manually or by telling the chat what to do.

Relevant code:

- upload and ingestion orchestration: `backend/routers/documents.py`, `backend/services/ingest.py`
- KG storage and retrieval helpers: `backend/services/falkordb.py`
- semantic graph QA: `backend/services/graphrag.py`
- structure builder: `backend/services/structure_builder.py`
- Director / Researcher / Writer pipeline: `backend/services/content_generator.py`
- editor chat routing: `backend/services/chat.py`

## Runtime KG: What Is Actually Stored

Each document gets a separate FalkorDB graph named `kg_{document_id}`.

Current persisted node types:

- `Entity`
- `Chunk`
- `Image`

Current persisted edge types:

- `(:Entity)-[:RELATES_TO {type, evidence_text, confidence}]->(:Entity)`
- `(:Image)-[:IMAGE_RELATES {type, confidence}]->(:Entity)`

Source: `backend/services/falkordb.py`

### Entity payload stored today

Current `Entity` properties:

- `name`
- `type`
- `definition`
- `aliases`
- `confidence`
- `importance_score`
- `chunk_ids`

Source: `backend/services/falkordb.py`

### Chunk payload stored today

Current `Chunk` properties:

- `chunk_id`
- `text`
- `page`
- `chapter_id`
- `section_id`

Source: `backend/services/falkordb.py`

### Image payload stored today

Current `Image` properties:

- `image_id`
- `description`
- `page`
- `storage_path`
- `ocr_text`
- `visual_type`
- `confidence`
- `decorative_candidate`

Source: `backend/services/falkordb.py`

## Important Gap: CKB in Docs vs Runtime Graph in Product Code

The docs describe a richer CKB than the runtime FalkorDB graph currently exposed by backend helpers.

The docs describe:

- entity provenance with exact spans
- definition span grounding
- typed relations as first-class semantics
- chunk embeddings
- richer structural metadata

Sources:

- `docs/ARCHITECTURE_V2.md`
- `docs/v15_2_architecture.md`

The runtime graph used by the backend is simpler:

- relation semantics are flattened into `RELATES_TO.type`
- entity grounding is reduced to `chunk_ids`
- there is no explicit `Chunk -> Entity` edge
- exact provenance spans are not persisted in the runtime graph helper layer
- GraphRAG-SDK is intentionally given a lean ontology that hides chunks and payload-heavy fields

This matters because "perfect retrieval" cannot rely on a single graph QA call. It has to recompose evidence from multiple stores already present in the graph.

## How Entity Grounding Is Built Today

The most important grounding step is in `_transfer_v15_result_to_falkordb()` inside `backend/services/ingest.py`.

Current behavior:

1. Chunks are inserted into FalkorDB.
2. A map `page -> [chunk_ids]` is built.
3. For each extracted entity, provenance entries are read.
4. For each provenance page, all chunk ids on that page are attached to the entity.

This means the runtime graph does not preserve exact span-level grounding. It preserves page-level chunk attachment.

Implication:

- retrieval is grounded enough to fetch nearby source text
- retrieval is not exact enough to claim every attached chunk is truly specific evidence for that entity

This is acceptable for broad context retrieval, but it is lossy for precise module generation and future agent tooling.

## What Information the Course Pipeline Actually Uses

### Structure Builder

The structure builder uses:

- entities
- definitions
- relation topology
- entity chunk ids

Specifically:

- `_load_kg_data()` loads entities and relations from FalkorDB
- `EntityNode.chunk_ids` comes from `e["chunk_ids"]`
- `focus_entity_ids` in `ModuleSpec` are actually chunk ids, not entity ids

Source: `backend/services/structure_builder.py`

Important note:

`focus_entity_ids` is a misleading name. In the current code it is a list of chunk ids used later for retrieval during generation.

### Director

The Director receives:

- module specs
- a summary of top entities
- a summary of top relations
- learner/profile config

It does not use raw chunks directly. It plans pedagogy from graph summaries.

Source: `_build_director_user_prompt()` in `backend/services/content_generator.py`

### Researcher

The Researcher is the place where retrieval is already multi-channel.

It fetches, in parallel:

- source chunks by chunk id
- relation evidence for the module entities
- image evidence for the module entities
- GraphRAG semantic insight

Source: `_research_module_data()` in `backend/services/content_generator.py`

This is the strongest sign that retrieval is not one thing. The generation pipeline already needs four evidence channels.

### Writer

The Writer needs:

- ordered concepts
- definitions
- relation context
- actual source text excerpts
- extra semantic context from GraphRAG
- continuity with previous modules

Source: `_build_writer_system_prompt()` in `backend/services/content_generator.py`

### Editor

The editor currently receives:

- `document_context` built on the frontend from the current module blocks
- `active_section`
- project KG summary

But it does not currently have tool-native access to:

- current module JSON as a first-class structured object
- targeted KG retrieval for the exact section being edited
- source chunks or image evidence specific to the edit intent

Source: `backend/services/chat.py`, `frontend/src/pages/ProjectPage.tsx`

## Retrieval Requirements by Product Phase

If the system is expected to perform well across planning, generation, and editing, retrieval should be modeled as a bundle of capabilities.

Minimum retrieval layers:

1. `Entity inventory`

- names
- types
- definitions
- aliases
- importance
- confidence

2. `Relation evidence`

- semantic relation type
- linked entities
- evidence text
- confidence

3. `Source text grounding`

- chunk text
- page
- chapter / section metadata

4. `Visual grounding`

- image description
- OCR text
- linked entities
- confidence

5. `Semantic graph exploration`

- an LLM-guided answer over the graph to discover deeper or less obvious connections

That means a future agent should not call one generic "ask the KG" tool. It should have separate retrieval tools.

## Pipeline Review Findings

### [P1] Multi-document GraphRAG retrieval stops at the first graph with any answer

File:

- `backend/services/graphrag.py`

Relevant code:

- `query_kg()` loops over `graph_names`
- it returns immediately on the first non-empty response

Impact:

- a project with multiple uploaded documents does not get a merged GraphRAG answer
- general chat can ignore later documents
- Researcher and legacy KG context can ignore later documents
- Director/Researcher quality drops exactly in the multi-document use case that should benefit most from graph retrieval

Why it matters:

The product premise is "one ingestion, many generations across uploaded material". Returning the first answer from the first responsive graph breaks that premise for semantic retrieval.

### [P1] Structure loading collapses same-named entities across documents without merging evidence

File:

- `backend/services/structure_builder.py`

Relevant code:

- `_load_kg_data()` keeps the first entity with a given `name`
- later entities with the same name are ignored

What is lost for later duplicates:

- additional `chunk_ids`
- alternative definitions
- aliases
- document-specific evidence coverage

Impact:

- multi-document projects lose grounding breadth during structure building
- module scopes become narrower than the actual project evidence base
- downstream generation gets fewer chunks than the project really contains

Why it matters:

The structure builder is the first step that decides what the course will even talk about. If it drops evidence at merge time, every later stage inherits that loss.

### [P1] Entity-to-chunk grounding is downgraded from provenance spans to page-level attachment

File:

- `backend/services/ingest.py`

Relevant code:

- `_transfer_v15_result_to_falkordb()` maps entity provenance to pages
- then attaches all chunk ids from those pages to the entity

Impact:

- entities inherit chunks that are merely co-located on the same page
- `focus_entity_ids` becomes noisier than intended
- Researcher chunk retrieval pulls broader context, not precise evidence
- Writer grounding is still useful, but weaker than the V15 extraction output originally provides

Why it matters:

The docs and extraction pipeline emphasize provenance and evidence-linked generation. This transfer step discards much of that precision before generation begins.

### [P2] Director entity ranking is effectively broken

Files:

- `backend/services/content_generator.py`
- `backend/services/falkordb.py`

Relevant code:

- Director prompt builder sorts entities by `relation_count`
- `get_entities()` never returns `relation_count`

Impact:

- the "top entities" list sent to Director is not actually ranked by graph centrality
- entity ordering falls back to input order from FalkorDB helper output
- pedagogical planning receives a weaker overview than intended

Why it matters:

Director is supposed to see the graph backbone first. Right now the ranking signal that the code claims to use is absent from the payload.

## Testing Gaps

The pure structure-builder logic is tested, but the integration risks above are not covered well enough.

Missing or weak coverage areas:

- multi-document `query_kg()` aggregation behavior
- multi-document entity merge behavior in `_load_kg_data()`
- provenance-to-chunk grounding fidelity in `_transfer_v15_result_to_falkordb()`
- Director ranking payload correctness

Current tests around `structure_builder` are mostly algorithmic unit tests and do not cover the FalkorDB-backed loading path.

## What This Means for an Agentic Runtime

GraphRAG-SDK is useful for semantic graph exploration, but it is not enough on its own for product-grade retrieval in this flow.

Reasons:

- it does not give tool calling on its own
- the current integration intentionally hides chunk payloads from the ontology
- generation quality depends on chunk text, relation evidence, and image evidence in addition to graph QA

The right mental model is:

- GraphRAG-SDK = one retrieval tool
- not the entire retrieval layer

## Retrieval Tool Inventory the Future Agent Should Have

Recommended retrieval tools:

1. `get_project_entities(project_id, filters)`

- returns entities across all selected document graphs

2. `get_project_relations(project_id, entity_names=None, relation_types=None)`

- returns typed relation evidence across all selected graphs

3. `get_chunks_for_entities(project_id, entity_names=None, chunk_ids=None)`

- returns source text excerpts and metadata

4. `get_image_evidence(project_id, entity_names)`

- returns image descriptions, OCR snippets, and linked entities

5. `ask_graph_semantically(project_id, question)`

- wraps GraphRAG-SDK or equivalent semantic graph QA

6. `get_module_context(material_id, module_id)`

- returns structured module JSON, section map, and local editing context

7. `get_section_context(material_id, module_id, section_title)`

- targeted retrieval for edit operations

Recommended action tools:

- `add_block(...)`
- `rewrite_section(...)`
- `regenerate_module(...)`

## Architectural Direction

The current evidence suggests a hybrid model:

- keep graph-specialized retrieval logic
- move orchestration, tool calling, state, and SSE streaming into an agent runtime

In practice this means:

- do not replace retrieval with one generic framework call
- expose retrieval as first-class tools
- let an orchestrator decide when to use semantic graph QA, raw chunk grounding, image evidence, or module-local context

## Immediate Practical Conclusions

1. Retrieval for course generation already depends on four parallel evidence channels. That should be made explicit in any redesign.
2. The current multi-document behavior is weaker than the product promise, mainly because GraphRAG answers are not aggregated and same-named entities are not merged carefully.
3. The runtime FalkorDB graph is useful, but it is a simplified serving graph, not the full richness of the V15 CKB.
4. If the next step is a tool-calling agent, the first design object should be the retrieval tool inventory, not the model choice.

## Architectural Review: V15 Complete vs Product Backend

The repository currently contains two different systems that share concepts but do not form a single production architecture.

System A:

- the complete V15 knowledge-first pipeline in `src/vopa/v14`
- CKB-centric
- synchronous/library-oriented
- blueprint/review/package architecture

System B:

- the FastAPI product backend in `backend/`
- Postgres + FalkorDB + Redis + MinIO
- chat-driven
- Director / Researcher / Writer path
- ad hoc editor actions

This split is currently the main architectural problem.

### [P0] There are two pipelines, not one

Evidence:

- the complete course pipeline exists in `src/vopa/v14/generation/pipeline.py`
- the app worker does not use it
- the worker calls `backend.services.content_generator.generate_material()` instead

Impact:

- business logic is duplicated
- retrieval semantics differ depending on which path is used
- fixes in one pipeline do not automatically improve the other
- demo behavior risks feeling inconsistent across upload, generation, and editing

Why it matters:

If the demo story is "upload documents, build knowledge, discuss with the agent, generate, then edit", the audience expects one coherent system. Right now the codebase implements that story through two partially independent engines.

### [P0] There is no single source of truth

Current truth layers:

- V15 CKB in memory / SQLite blob
- FalkorDB serving graph
- Postgres material/module state
- frontend-local editor state during chat-applied edits

Impact:

- retrieval during generation and retrieval during chat are not guaranteed to see the same knowledge representation
- entity IDs in the CKB do not map cleanly to the serving graph, which uses names as lookup keys
- provenance and package validation happen in the CKB world, while chat/editing happens in the FalkorDB/material world

Why it matters:

Any serious agentic runtime needs stable object identity and stable retrieval semantics. Today those are split across multiple stores and adapters.

### [P0] The backend "V15.3" ingestion path is actually a reduced V15 path

Evidence:

- `_run_v15_extraction_sync()` instantiates `IngestionPipeline` directly
- it wires only parser + LLM entity extractor + LLM relation extractor
- it does not use the full production factory configuration by default
- features like K-voting, embeddings, normalization, and ontology processing are not part of that path as currently wired

Impact:

- the product backend benefits from the V15 codebase name and some of its components, but not from the full configured pipeline described in the docs
- "we use the full V15 pipeline" would currently be an overstatement for the app path

Why it matters:

For the demo, you need to decide whether you are demonstrating the full CKB architecture or the current app-serving approximation. Right now the codebase supports both narratives, but the implementation is mixed.

### [P0] The bridge from CKB to FalkorDB is lossy by design

Evidence:

- `backend/services/ingest.py` builds a full in-memory CKB
- then `_transfer_ckb_to_falkordb()` flattens it into simple nodes and edges

Information lost or downgraded in the bridge:

- exact entity IDs
- source tracking richness
- exact provenance spans
- hierarchy semantics as first-class structure
- chunk embeddings
- serving-policy or ontology-validation metadata
- richer runtime package references that depend on CKB identity

Impact:

- chat retrieval is based on a serving graph that is easier to query but weaker than the original CKB
- generation/editing parity becomes hard to maintain

### [P1] Editing architecture is split across three paradigms

Current edit paradigms:

- V15 structured edit operations + impact analysis + selective regeneration
- backend chat prompt actions (`add_block`, `rewrite_block`)
- frontend-side direct application of `executed_actions`

Impact:

- there is no unified edit model
- review state machine from V15 is not the same as material/module state in the backend
- future tool calling would have to choose between package-level edits and document-block edits

Why it matters:

The user experience you described requires editing to feel like a continuation of the agent conversation. Today editing is the least unified part of the stack.

### [P1] Multi-document knowledge is a first-class concept in V15 but only partially realized in the app

V15 design:

- one CKB across documents
- reconciliation across sources
- scope resolution over a unified KB

Current app path:

- one FalkorDB graph per document
- semantic retrieval loops through graphs
- some loaders collapse same-named entities without proper merge

Impact:

- the "company knowledge base" concept is weakened in the product path
- cross-document strength is more theoretical than guaranteed in runtime behavior

### [P1] Synchronous library architecture and async SaaS architecture are not aligned

V15 characteristics:

- synchronous pipeline objects
- in-memory CKB
- SQLite blob persistence via `SQLiteCKBStore`

Product backend characteristics:

- async API
- ARQ worker model
- Redis pub/sub for SSE
- Postgres + FalkorDB + MinIO

Impact:

- V15 is excellent as a domain engine, but not yet a drop-in production runtime for the current app
- integration needs an application-layer adapter, not a direct import

### [P2] Versioning and naming are confusing enough to create execution risk

Examples:

- code lives under `src/vopa/v14` but several files describe it as V15
- some docs describe runtime packages with agent/voice fields
- package assembly code says V15 now has no agent fields
- backend paths use their own material/module/editor model entirely

Impact:

- technical discussions can drift
- wrong assumptions get encoded into integration work
- demo preparation wastes time because the team may think two artifacts are equivalent when they are not

## Architecture Pain Points for a 5-Day Demo

The key question is not "what should the long-term architecture be?".
The key question is "what can be made coherent enough to demo credibly in 5 days?".

### Must solve for the demo

1. One primary narrative

Pick one truth for the demo:

- either "app backend path" is the demo engine
- or "V15 complete pipeline" is the demo engine

Do not mix explanations casually.

2. One retrieval story

The demo must explain clearly:

- what store the agent reads from
- how it gets source text
- how it gets semantic graph insight
- how it edits generated content

3. One edit model

For the demo, choose one:

- structured package edits with selective regeneration
- or current document-block edits in the app

Trying to demo both will feel incoherent.

### Recommended demo strategy

Use the current app backend as the demo shell, but tighten it around a clear architecture story:

- ingestion builds a knowledge representation from uploaded docs
- serving retrieval is done from FalkorDB + chunk/image evidence + GraphRAG
- generation uses Director / Researcher / Writer
- editing is chat-driven with server-side actions

This is the shortest path because:

- SSE already exists
- frontend already exists
- auth/material/project flows already exist
- editor chat is already visible to the user

Do not try in 5 days to fully replace the app path with the complete V15 package architecture unless the demo is purely offline or CLI-driven.

## Pain Points by User Journey Phase

This breakdown is more useful for demo planning than a purely technical layering view.

### 1. Upload document

The upload phase currently has a contract mismatch between product surface, runtime backend, and legacy engine capabilities.

Main pain points:

- Frontend and backend do not expose the same format matrix.
  - `frontend/src/pages/DocumentsPage.tsx` accepts `.pdf`, `.docx`, `.doc`, `.md`, `.html`, `.htm`, `.txt`
  - `backend/routers/documents.py` accepts PDF, DOCX, Markdown, HTML
  - it does not accept `text/plain`
  - it also does not accept PPTX, even though the broader repo, tests, and legacy pipeline talk about PPTX support
- The runtime ingestion path is strongly PDF-first.
  - `backend/services/ingest.py` builds page-level chunks only for PDF
  - for non-PDF it falls back to `_build_text_chunks_fallback()`
  - that fallback only produces chunks for `.txt`, `.md`, `.html`, `.htm`
  - so a `docx` upload is accepted by the API, but does not get equivalent chunk grounding in the current runtime path
- Image extraction is also PDF-only in the serving path.
  - canonical image persistence runs only when the uploaded file is PDF
  - non-PDF documents can therefore enter the system with much weaker visual evidence support
- Upload preview is format-dependent and weaker than the product story.
  - `frontend/src/components/ui/DocumentPreview.tsx` previews PDF and `text/*` files (plain text, HTML, Markdown)
  - DOCX/PPTX do not get a real preview there
- The ingestion SSE progress is useful for UX, but it does not explain fidelity class.
  - the user sees progress
  - the user does not see whether the document got full page/image grounding, text fallback grounding, or effectively no chunk grounding

What this means for the demo:

- The demo should present a very explicit supported-format contract.
- If retrieval quality must look strong, PDF should be the primary demo format unless the non-PDF path is hardened first.

### 2. Preconfiguration generation + course generation

This phase already contains the strongest product logic, but the architecture is still split across partially different systems.

Main pain points:

- The conversation and the generation engine are not one runtime.
  - chat/configuration lives in `backend/services/chat.py`
  - structure lives in `backend/services/structure_builder.py`
  - generation lives in `backend/services/content_generator.py`
  - the complete V15 pipeline still lives separately in `src/vopa/v14/generation/pipeline.py`
- Retrieval quality is not truly project-wide yet.
  - `backend/services/graphrag.py` returns the first non-empty graph answer instead of aggregating project knowledge
  - `backend/services/structure_builder.py` drops later same-name entities instead of merging their evidence
  - this weakens the exact multi-document story the product wants to tell
- Grounding is downgraded before generation starts.
  - the V15 extraction output contains richer provenance than the serving graph
  - `backend/services/ingest.py` converts that into page-level chunk attachment
  - Director, Researcher, and Writer still work, but on weaker grounding than the extraction pipeline originally produced
- The runtime backend is not the same as the full V15 architecture.
  - the app path uses a reduced serving-oriented flow
  - the complete V15 knowledge-first pipeline is not the engine of truth for the SaaS product path
- Format-specific generation exists, but is still shallow at runtime.
  - `backend/services/chat.py` has format-specific required fields for `slides`, `quiz`, `flashcards`, `map`, `checklist`
  - `backend/services/structure_builder.py` also has format-specific fallback labels such as `slides -> Presentation`
  - but the downstream generation model is still primarily module/content oriented rather than truly format-native

What this means for the demo:

- The strongest narrative is still: KG-informed consultation -> structure proposal -> Director/Researcher/Writer generation.
- The weakest narrative is: "all uploaded documents become one perfectly unified company knowledge layer" because the current multi-document serving path is not there yet.
- If multiple formats are in scope, the demo should distinguish clearly between:
  - generation format intent
  - editing model
  - export format

### 3. Course editing

This is currently the most architecture-sensitive phase, because the UI feels ahead of the backend contract.

Main pain points:

- Editing is not yet fully server-owned.
  - the backend chat emits `executed_actions`
  - the frontend in `frontend/src/pages/ProjectPage.tsx` still applies part of those actions locally
  - `rewrite_block` still falls back to a separate regenerate-section API roundtrip
- The editor retrieval context is too thin.
  - the frontend sends `document_context` built from the current module JSON
  - the backend does not yet fetch structured module context, targeted KG evidence, and source chunks as first-class tools for the edit intent
- The runtime document model is generic, not truly format-native.
  - `backend/models/material.py` stores `content_md`, `content_html`, `content_json`
  - `frontend/src/types/documentJson.ts` defines one generic `DocumentJson` model for all edited materials
  - this is flexible, but it is not the same thing as having a slide-native, quiz-native, or SCORM-native editing contract
- The editor can create richer blocks than the backend can serialize canonically.
  - the frontend supports `doc_image`, `ai_image`, `video`, `columns`, and several quiz block types
  - `backend/services/document_converter.py` only serializes `heading`, `paragraph`, `callout`, and `figure`
  - `backend/routers/materials.py` converts `content_json` back to `content_html` using that limited converter
  - exports in `backend/services/assembler.py` do the same
- This creates a dangerous illusion:
  - `LivePreview` can render rich blocks from `content_json`
  - but the backend HTML/export path can silently flatten or drop those blocks

What this means for the demo:

- Editing should be demoed on a narrow block set unless round-trip serialization is fixed first.
- If the story is "chat edits the course", the safest claim is server-assisted document editing, not yet full format-native agentic editing.

### Slides / PPTX note

There is already meaningful `slides/PPTX` scaffolding in the repo, but it is not yet a complete slide-native runtime.

What already exists:

- `backend/services/chat.py` has a dedicated `slides` configuration branch
- `backend/services/structure_builder.py` has slide-aware fallback handling
- `frontend/src/components/studio/EditorHeader.tsx` and `frontend/src/pages/ProjectPage.tsx` expose `slides` / `pptx` in the studio
- `backend/services/assembler.py` exports PPTX from material modules
- `src/vopa/v14/rendering/slide_exporter.py` provides a more explicit slide exporter in the V15 rendering layer

What is still missing architecturally:

- there is no separate slide-native runtime content schema in the product backend
- the studio editor still works on the same generic `DocumentJson`
- current PPTX export in `backend/services/assembler.py` is heuristic Markdown-to-slide rendering, not editing of a real slide model
- speaker notes are only attached through `module.notes_md`, and in the current app exporter they are written to the current slide object at the end of module processing, which is not a true per-slide notes workflow
- advanced blocks created in the editor do not currently have a reliable serialization path into exported PPTX

Practical conclusion:

- You can credibly demo `slides/PPTX` as a format-aware path with dedicated config and export.
- You should not yet position it as a fully native slide editor unless the runtime model and serialization path are tightened first.

## 5-Day Priorities

### Day 1

- freeze the demo narrative
- choose the engine of truth
- explicitly document which pieces of V15 are in and out of the demo

### Day 2

- fix multi-document retrieval correctness issues
- remove obvious retrieval inconsistencies between structure/generation/chat

### Day 3

- harden editor chat so actions are executed server-side as much as possible
- make retrieval tools explicit even if still implemented as normal functions

### Day 4

- improve SSE progress and explainability
- show what the agent is doing: researching, generating, editing

### Day 5

- rehearse one end-to-end scenario
- verify that uploaded knowledge, generated modules, and chat edits all tell the same story

## Suggested Next Steps

1. Fix the four pipeline issues above before or while introducing an agent runtime.
2. Rename `focus_entity_ids` to reflect reality, for example `focus_chunk_ids`.
3. Add integration tests for:
   - multi-document GraphRAG retrieval
   - entity merge across graphs
   - provenance-to-chunk transfer
   - Director ranking payload
4. Design the future agent around retrieval tools plus edit tools, not around one monolithic chat endpoint.
