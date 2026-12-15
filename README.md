# VOPA

[![CI](https://github.com/LeoBernazzoli/vopa/actions/workflows/ci.yml/badge.svg)](https://github.com/LeoBernazzoli/vopa/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

VOPA turns a company's own documents into training courses. It builds a knowledge graph from the files, lets the user shape the course in a chat, and generates lessons and quizzes grounded in those sources, with quality gates from retrieval to export.

![The course editor: the setup chat and its source documents on the left, the generated module on the right](docs/images/vopa-editor.png)

<sub>The screenshots use made-up data. The interface is in Italian.</sub>

## The problem

Companies have manuals and internal procedures, but turning them into courses takes weeks, and a general-purpose LLM drifts away from the source. VOPA generates the course anchored to those documents, with checks all the way to export.

## What it does

1. **Builds a knowledge layer.** Each uploaded document (PDF, DOCX, Markdown or HTML) goes through the V15 extractor, which uses an LLM to pull out entities, relations and image descriptions. They are stored in a FalkorDB graph per document, next to the source chunks they came from, and merged into a knowledge base for the whole project.
2. **Configures the course in a chat.** The user picks documents and describes the course. The assistant works from a summary of the project's graph, asks the questions an instructional designer would ask, and proposes a configuration to approve. The API also offers a general chat that answers questions about the material with GraphRAG-SDK queries on the graph.
3. **Plans, then writes.** VOPA orders the concepts by their prerequisite relations and groups them into modules. Once the user approves that structure, a background job generates every module and its assessments from the project knowledge base.
4. **Checks the result.** A validator scores each generated course package from 0 to 100. At 70 or more the package passes. From 40 to 69 it goes through up to three critique-and-repair rounds. A package that scores below 40, or still has blocking problems after repair, stops the run and is flagged for human review. A separate coverage check scores how well the graph covers the topics the course asks for.
5. **Lets the user edit.** Modules open in a block editor, with the chat beside it for changes such as adding an exercise.
6. **Exports.** PDF, DOCX, HTML5, PPTX, SCORM 1.2 and SCORM 2004. PPTX and SCORM are built from the canonical course package when the material has one, and the export gate refuses them while editor changes have not reached that package. Export is deterministic: it never calls an LLM.

![The document library: upload area, filters and the processed documents](docs/images/vopa-documents.png)

## How it works

```mermaid
flowchart TD
    upload["Upload<br/>PDF, DOCX, MD, HTML"] --> files[("Object storage")]
    files --> extract["ARQ worker: V15 extractor<br/>entities, relations, images<br/>(LLM through OpenRouter)"]
    extract --> kg[("FalkorDB<br/>one graph per document")]
    extract --> ckb[("Project knowledge base")]
    kg --> chat["Course setup chat<br/>graph summary as context"]
    chat --> structure["Module structure<br/>in prerequisite order"]
    kg --> structure
    structure -->|user approves| generate["ARQ worker: V14 generation<br/>modules and assessments"]
    ckb --> generate
    generate --> gate{"Quality gate<br/>score 0-100"}
    gate -->|40 to 69| repair["Critique and repair<br/>up to 3 rounds"]
    repair --> gate
    gate -->|below 40 or still blocking| review["Run stops,<br/>flagged for review"]
    gate -->|70 or more| package[("Canonical course package")]
    package --> editor["Block editor and chat"]
    editor --> exportgate{"Export gate"}
    package --> exportgate
    exportgate --> output["PDF, DOCX, HTML5,<br/>PPTX, SCORM"]
```

The backend owns the product state: users, projects, documents, chat sessions, materials, jobs and exports. The domain core in `src/vopa/v14` owns the knowledge base, generation, the quality gate and the canonical exporters. Long-running work (ingestion, generation, single-module regeneration) runs in an ARQ worker and reports progress to the browser over server-sent events.

| Layer | Technology |
|---|---|
| API and jobs | Python 3.12, FastAPI, SQLAlchemy (async), Alembic, ARQ on Redis |
| Knowledge | FalkorDB, GraphRAG-SDK, networkx, RDF with SHACL validation (rdflib, pySHACL) |
| Storage | PostgreSQL, S3-compatible object storage through the MinIO client (a folder in the local app) |
| LLMs | OpenRouter, with a model setting per task (`VOPA_MODEL_*` in `.env.example`) |
| Export | WeasyPrint for PDF, python-pptx, python-docx, SCORM 1.2 and 2004 packaging |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, Zustand, TipTap |
| Sign-in | Zitadel over OpenID Connect with PKCE |

## Quickstart

These steps need no external services: the backend tests run against SQLite and fakes, and the end-to-end tests drive the real frontend against a mocked API.

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/) and Node.js 22.12 or newer.

```bash
git clone https://github.com/LeoBernazzoli/vopa.git
cd vopa

# Backend and domain core
uv sync --locked --extra dev
uv run ruff check .
uv run pytest

# Frontend
cd frontend
npm ci
npm run lint
npm run build
npx vitest run
npx playwright install chromium
npm run e2e
```

### Running the full application

The application needs PostgreSQL, Redis, object storage, FalkorDB and an OpenRouter API key. Sign-in goes through Zitadel; with `LOCAL_PUBLIC_RUNTIME=true` and `VITE_LOCAL_PUBLIC_RUNTIME=true` the app skips it and uses a local user. There are two ways to run it, on the same code, schema and migrations: as a local app or with Docker.

#### As a local app, without Docker

`vopa-local` runs every service on your computer as an ordinary process:

- PostgreSQL 17, and redis-server with the FalkorDB module, come from Python wheels (`pgembed` and `falkordblite`, in the `local` extra), so nothing is installed system-wide.
- That one redis-server holds the knowledge graphs and also serves as the job queue and the progress channel.
- Uploads and exports are kept in a folder instead of S3. The API serves them through signed, expiring URLs, as S3 does.
- The API serves the web app itself, listens on 127.0.0.1 only and runs with sign-in off and one local user.

Requirements: macOS 15 or later on Apple Silicon, or Linux with glibc 2.39 or later; [uv](https://docs.astral.sh/uv/), which installs Python 3.12 if it is missing; Node.js 22.12 or newer, to build the web app on the first start. PDF export also needs Pango (`brew install pango` on macOS); the other export formats do not.

```bash
cp .env.example .env              # then put your OpenRouter key in OPENROUTER_API_KEY
uv run --extra local vopa-local   # builds the web app once, then opens http://127.0.0.1:8765
```

Press Ctrl+C to stop it. The data stays in `~/Library/Application Support/VOPA` on macOS and in `~/.local/share/vopa` on Linux; `--data-dir` picks another folder, and `--help` lists the other options. On a Mac, `scripts/local/build_mac_app.sh` puts `VOPA.app` in `~/Applications`: a double-click starts VOPA in a Terminal window, and closing the window stops it.

`uv run --extra local vopa-local --check` starts every service on a temporary folder, uploads a document, downloads it again through its signed URL, waits for the worker to reach the model call, and stops everything. CI runs it on every pull request.

#### With Docker

```bash
cp .env.example .env   # then put your OpenRouter key in OPENROUTER_API_KEY
docker compose up -d --build
```

The app is then on http://localhost:3000 and the API on http://localhost:8001. A one-shot `migrate` service creates the tables before the API and the worker start. Object storage runs on [RustFS](https://github.com/rustfs/rustfs), an S3-compatible server, because MinIO no longer publishes container images; the backend reaches it through the same MinIO client. The backend and the worker reach it as `minio:9000`. The links they give the browser to stored files (previews, downloads, images, exports) are signed for http://localhost:9000; set `MINIO_PUBLIC_URL` if browsers reach the storage at another address. Zitadel starts only with the `auth` profile.

To run the services some other way, `.env.example` lists every setting and `uv run alembic upgrade v2@head` creates the tables.

## Tests

| Suite | Covers | Command |
|---|---|---|
| Backend and core: pytest, about 2,000 tests | API routes on an in-memory SQLite database, structure building, the coverage check, image handling, export assembly, the V14 generation pipeline and its quality gate, ontology validation, the SCORM and slide exporters | `uv run pytest` |
| Frontend unit: Vitest, about 180 tests | Pages, components, hooks, stores, the API client and the sign-in flow | `npx vitest run` |
| End to end: Playwright, 22 tests | Sign-in redirect, navigation, dashboard, document library, materials, editor, export, search and settings in Chromium, against a mocked API | `npm run e2e` |

[CI](.github/workflows/ci.yml) runs all three on every pull request, along with ruff (lint and format), ESLint, the TypeScript build, checks for broken documentation links and hard-coded paths, and the local app's `--check` run.

## Limitations

- The interface is in Italian and designed for desktop screens.
- Grounding is strongest for PDFs. Page-level source chunks and image extraction exist only for PDFs; Markdown and HTML files get plain text chunks, and DOCX files get entities and relations without source chunks.
- The upload dialog also offers `.txt` and `.doc` files, but the API accepts only PDF, DOCX, Markdown and HTML and answers 415 Unsupported Media Type for the others.
- In the editor chat, the "rewrite this section" action sends the section title while the endpoint expects the section's Markdown, so the backend rejects it. The endpoint also returns the rewritten text without saving it.
- Some endpoints return placeholders: the project-level knowledge, graph and search endpoints return empty results, and the document knowledge summary has no chapter list. Deleting a document leaves its FalkorDB graph in place.
- The coverage check runs on request and does not block generation. Usage quotas are modelled and tested, but no route enforces them.
- `backend/services/langchain_tools.py` and `backend/services/quality_validator.py` belong to the target architecture described in `docs/` and are not connected to any route.
- mypy still reports type errors, so CI does not run it.
- Without an OpenRouter key, neither the local app nor the Docker stack has been run past the start of extraction. Both have been checked from an empty database through upload, storage, the job queue, and the worker up to the first model call. The local app has also been used through its web interface on macOS: the document library and preview, a restart that keeps the data, and a clean stop, even after its launcher was killed. CI runs its `--check` on Linux. Extraction, the course chat, generation and export need the key and have not been run in either.
- `VOPA.app` is a launcher for the Mac that built it: it is not signed, it opens the checkout it was built from, and it needs uv and the `local` extra there.
- `migrations/` has a second root (`c2e845d0072a` to `v14_002`) with the earlier prototype's tables and the v14 core's own. The backend uses none of them, and they cannot be applied on top of its chain, because both create a `documents` table: upgrade to `v2@head`, not `heads`.

## Repository layout

| Path | Contents |
|---|---|
| `backend/` | FastAPI application: routers, services, SQLAlchemy models and the ARQ worker |
| `src/vopa/v14/` | Domain core: knowledge base, ontology mapping and SHACL validation, generation pipeline, quality gate, exporters and the `vopa-core` CLI |
| `scripts/experiments/vopa15/` | The V15 knowledge-graph extractor that ingestion runs |
| `backend/local/`, `scripts/local/` | The local app: the `vopa-local` launcher, and the scripts behind `VOPA.app` |
| `frontend/` | React application with its Vitest and Playwright suites |
| `migrations/` | Alembic migrations |
| `tests/` | Backend and domain core tests |
| `evaluation/` | Extraction benchmark: corpus, golden sets, gate scripts and reports |
| `docs/` | Architecture, quality definition, design system and research notes |

## Documentation

[docs/README.md](docs/README.md) is the index. The main documents:

- [Production target architecture](docs/production_target_architecture.md): which component owns what, and the three canonical forms (knowledge, course, editor).
- [Quality result definition](docs/quality_result_definition.md): the five gates (knowledge, retrieval, generation, editing, export) a result has to pass.
- [V15 and backend integration blueprint](docs/v15_langchain_backend_integration_blueprint.md): ownership and runtime contracts between the core, the backend, the tool-calling layer and FalkorDB.
- [Editor and retrieval pipeline review](docs/editor_agent_retrieval_pipeline_review.md): where the runtime graph is leaner than the extraction output.

Some background documents are in Italian.

## License

[MIT](LICENSE) © Leo Bernazzoli

One test fixture keeps its own license: [`tests/test_v14/fixtures/doc_fotosintesi.md`](tests/test_v14/fixtures/doc_fotosintesi.md) is adapted from the Italian Wikipedia article [*Fotosintesi clorofilliana*](https://it.wikipedia.org/wiki/Fotosintesi_clorofilliana) (its text only), by Wikipedia contributors, and is available under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
