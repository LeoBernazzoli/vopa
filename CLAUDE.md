# VOPA v2 — Istruzioni per Claude

## Priorita Operativa Corrente

Usa `AGENTS.md` in root come memoria operativa principale del progetto.

Per questa fase, le fonti correnti di verita operativa sono:

1. `docs/production_target_architecture.md`
2. `docs/quality_result_definition.md`
3. `docs/architecture_problems_and_fix_plan_demo_week.md`
4. `docs/editor_agent_retrieval_pipeline_review.md`
5. `docs/v15_langchain_backend_integration_blueprint.md`

`docs/ARCHITECTURE_V2.md` resta fondamentale come base architetturale e storico delle decisioni, ma non va interpretato da solo come unica fonte di verita per le decisioni correnti.

## Cosa è VOPA

VOPA trasforma documenti aziendali e scolastici in **materiale didattico completo** attraverso AI.
Upload documenti → Knowledge Graph → Configurazione via chat → Generazione materiale → Editing → Export.

## Architettura (fonte di verità)

La direzione corrente e:

- `V15 complete` come domain core
- `backend/` come product application layer
- `LangChain` come orchestration e tool-calling layer
- `FalkorDB + GraphRAG` come retrieval projection

Documenti da leggere prima di fare cambi architetturali:

- `AGENTS.md`
- `docs/production_target_architecture.md`
- `docs/quality_result_definition.md`
- `docs/architecture_problems_and_fix_plan_demo_week.md`
- `docs/v15_langchain_backend_integration_blueprint.md`
- `docs/ARCHITECTURE_V2.md`

## Stack

- **Frontend:** React 19 + Vite + TypeScript + Tailwind v4 + Zustand
- **Backend:** FastAPI + SQLAlchemy async + Pydantic v2
- **Database:** PostgreSQL 16 (relazionale) + FalkorDB (KG + vector search) + Redis 7 (queue + pub/sub)
- **Storage:** MinIO (file)
- **Auth:** Zitadel self-hosted (OIDC/SAML/LDAP)
- **AI:** Claude Sonnet 4.6 via OpenRouter (generazione), Haiku 4.5 (analisi/quality check)
- **Deploy:** Docker Compose, VPS Ubuntu 24.04 (8 core, 62GB RAM), GitHub Actions auto-deploy

## Struttura Repository

```
backend/           → FastAPI app (API /api/v1/)
frontend/          → React app (Vite)
docs/              → ARCHITECTURE_V2.md (fonte di verità) + research files
config/            → generation/ (pedagogical_rules.yaml, tone_profiles.yaml, quality_rubric.yaml, prompts/)
migrations/        → Alembic (PostgreSQL)
scripts/           → utility scripts
tests/             → test suites
workbench/         → UI prototypes (hr_ui_peak_premium.html = design reference)
.github/workflows/ → deploy.yml (auto-deploy su VPS)
```

## Regole

1. **Production-first.** Non introdurre hack da demo che allontanano il sistema dal target di produzione.
2. **V15 è il core di dominio.** Se c'è conflitto tra logica ad hoc del backend e logica V15, la direzione corretta è convergere verso V15, non stratificare un terzo sistema.
3. **LangChain orchestration, non knowledge replacement.** Usalo per tool calling e routing, non per sostituire CKB, FalkorDB o GraphRAG.
4. **SCORM e PPTX sono first-class.** Non trattarli come export secondari.
5. **Qualita = 5 gate.** Knowledge, retrieval, generation, editing, export. Se uno fallisce, il risultato non e production-grade.
6. **Editing server-owned.** Il frontend puo aiutare la UX, ma non deve restare il vero esecutore delle modifiche agentiche.
7. **docs/ARCHITECTURE_V2.md e importante, ma non e piu l'unica fonte di verita.** Leggilo insieme ai documenti nuovi.
8. **Design system Peak Premium** — font Newsreader per contenuto, Inter per UI. Mai mescolare. Stile editoriale, non SaaS.
9. **Generazione corso è SEQUENZIALE** — ogni modulo riceve il summary dei precedenti. Mai parallelo per i corsi.
10. **L'utente configura via CHAT**, non via form. L'AI fa da instructional designer.
11. **Immagini sempre manuali** — AI suggerisce placeholder, utente sceglie.
12. **Export è deterministico** — nessun LLM nell'Assembler.
13. **Ogni modulo salvato subito in DB** — pipeline resiliente, nulla si perde.
14. **Desktop-only** — nessun supporto mobile.
15. **Lingua comunicazione:** italiano. **Lingua codice:** inglese.

## VPS

- IP: <omesso>
- SSH: `ssh vopa` (porta SSH non standard, utente dedicato)
- Docker: 29.2.1 + Compose v5.1.0
- Sicurezza: UFW (80/443/SSH), fail2ban, CrowdSec
- Repo: `/home/deploy/vopa/`
- Auto-deploy: push su main → GitHub Actions → ssh → docker compose up

## File di Ricerca L&D (in docs/research/)

5871 righe totali di ricerca sulla scienza della formazione:
1. `learning-science-retention.md` — Cognitive Load, Mayer, Spaced Repetition
2. `instructional-design-frameworks.md` — ADDIE, Gagné, Merrill, Bloom's
3. `enterprise-ld-assessment.md` — Corporate L&D, SCORM, Accessibility
4. `educational-copywriting.md` — Writing style, Tone, Anti-AI-slop
5. `llm-prompt-patterns-education.md` — System prompts, Templates, Quality Judge
