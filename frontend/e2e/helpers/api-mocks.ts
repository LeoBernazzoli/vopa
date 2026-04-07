import type { Page } from '@playwright/test';
import userData from '../fixtures/user.json' with { type: 'json' };
import projectsData from '../fixtures/projects.json' with { type: 'json' };
import documentsData from '../fixtures/documents.json' with { type: 'json' };
import materialsData from '../fixtures/materials.json' with { type: 'json' };

/**
 * Intercept all backend API calls and return deterministic mock data.
 *
 * Route prefixes:
 *   /api/v1/*  — REST resources via Axios (apiClient)
 *   /api/*     — SSE / non-versioned endpoints (chat, ingest, generate, ckbs)
 */
export async function mockApiRoutes(page: Page) {
  // ── /api/v1 routes (Axios apiClient) ──────────────────────────

  // GET /api/v1/users/me — current authenticated user
  await page.route('**/api/v1/users/me', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: userData.sub,
        email: userData.email,
        name: userData.given_name,
        surname: userData.family_name,
        company: userData['urn:zitadel:iam:org:name'],
        orgId: userData['urn:zitadel:iam:org:id'],
        role: 'user',
      }),
    }),
  );

  // GET /api/v1/documents — list documents
  await page.route('**/api/v1/documents', (route) => {
    if (route.request().method() === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(documentsData),
      });
    }
    // POST /api/v1/documents — upload (return mock task)
    if (route.request().method() === 'POST') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          task_id: 'mock-task-001',
          status: 'PENDING',
          message: 'Document upload started',
        }),
      });
    }
    return route.continue();
  });

  // GET /api/v1/documents/:id
  await page.route(/\/api\/v1\/documents\/[\w-]+$/, (route) => {
    const url = route.request().url();
    const id = url.split('/').pop()!;
    const doc = documentsData.find((d: { id: string }) => d.id === id) ?? documentsData[0];
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(doc),
    });
  });

  // POST /api/v1/documents/pipeline
  await page.route('**/api/v1/documents/pipeline', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        task_id: 'mock-task-002',
        status: 'PENDING',
        message: 'Pipeline started',
      }),
    }),
  );

  // GET /api/v1/tasks/:id — task status polling
  await page.route(/\/api\/v1\/tasks\/[\w-]+$/, (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        task_id: 'mock-task-001',
        status: 'SUCCESS',
        progress: 100,
        message: 'Pipeline completed',
        result: {
          document: documentsData[0],
        },
      }),
    }),
  );

  // GET /api/v1/graphs/:id — knowledge graph
  await page.route(/\/api\/v1\/graphs\/[\w-]+$/, (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 'graph-001',
        document_id: 'doc-001',
        concepts: [
          {
            id: 'c-001',
            name: 'Sicurezza sul Lavoro',
            definition: 'Insieme di misure preventive per la tutela della salute dei lavoratori',
            bloom_level: 2,
            importance: 0.95,
            keywords: ['sicurezza', 'prevenzione', 'lavoro'],
          },
          {
            id: 'c-002',
            name: 'DPI',
            definition: 'Dispositivi di Protezione Individuale',
            bloom_level: 1,
            importance: 0.88,
            keywords: ['DPI', 'protezione', 'dispositivi'],
          },
        ],
        relationships: [
          { source_id: 'c-001', target_id: 'c-002', relationship_type: 'requires', confidence: 0.9 },
        ],
      }),
    }),
  );

  // GET /api/v1/curriculum/:id
  await page.route(/\/api\/v1\/curriculum\/[\w-]+$/, (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 'curr-001',
        graph_id: 'graph-001',
        title: 'Curriculum Sicurezza Lavoro',
        description: 'Percorso formativo sulla sicurezza nei luoghi di lavoro',
        total_duration_minutes: 120,
        created_at: '2025-12-10T10:00:00Z',
        modules: [
          {
            id: 'mod-001',
            title: 'Introduzione alla Sicurezza',
            description: 'Concetti base e quadro normativo',
            sequence_number: 0,
            concepts: ['c-001'],
            learning_objectives: ['Comprendere il quadro normativo D.Lgs 81/2008'],
            prerequisites: [],
            difficulty_level: 'beginner',
            estimated_duration_minutes: 30,
          },
          {
            id: 'mod-002',
            title: 'Dispositivi di Protezione',
            description: 'Tipologie e utilizzo corretto dei DPI',
            sequence_number: 1,
            concepts: ['c-002'],
            learning_objectives: ['Identificare i DPI necessari per ogni attività'],
            prerequisites: ['mod-001'],
            difficulty_level: 'intermediate',
            estimated_duration_minutes: 45,
          },
        ],
      }),
    }),
  );

  // ── /api routes (non-versioned — SSE endpoints) ───────────────

  // GET /api/ckbs — list CKBs
  await page.route('**/api/ckbs', (route) => {
    if (route.request().method() === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([
          {
            ckb_id: 'ckb-001',
            name: 'Sicurezza Lavoro KB',
            created_at: '2025-12-01T10:12:00Z',
            source_filename: 'manuale-sicurezza.pdf',
            n_entities: 42,
            n_relations: 67,
            n_chunks: 128,
            n_entity_types: 8,
            parser_used: 'docling',
            extraction_model: 'claude-sonnet',
            ingestion_time_seconds: 45.2,
            entity_types: { concept: 20, process: 10, regulation: 8, equipment: 4 },
          },
        ]),
      });
    }
    return route.continue();
  });

  // GET /api/ckbs/:id
  await page.route(/\/api\/ckbs\/[\w-]+$/, (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        ckb_id: 'ckb-001',
        name: 'Sicurezza Lavoro KB',
        created_at: '2025-12-01T10:12:00Z',
        source_filename: 'manuale-sicurezza.pdf',
        n_entities: 42,
        n_relations: 67,
        n_chunks: 128,
        n_entity_types: 8,
        parser_used: 'docling',
        extraction_model: 'claude-sonnet',
        ingestion_time_seconds: 45.2,
        entity_types: { concept: 20, process: 10, regulation: 8, equipment: 4 },
        pipeline_version: '0.14',
        source_file_hash: 'abc123def456',
        page_range: null,
        avg_chunk_size: 512,
      }),
    }),
  );

  // POST /api/chat — SSE streaming (return simple text event)
  await page.route('**/api/chat', (route) => {
    if (route.request().method() === 'POST') {
      return route.fulfill({
        status: 200,
        contentType: 'text/event-stream',
        body: [
          'event: ai_streaming',
          'data: {"token":"Ciao! "}',
          '',
          'event: ai_streaming',
          'data: {"token":"Come posso aiutarti?"}',
          '',
          'event: ai_text',
          'data: {"content":"Ciao! Come posso aiutarti?"}',
          '',
        ].join('\n'),
      });
    }
    return route.continue();
  });

  // POST /api/ingest — SSE streaming
  await page.route('**/api/ingest', (route) => {
    if (route.request().method() === 'POST') {
      return route.fulfill({
        status: 200,
        contentType: 'text/event-stream',
        body: [
          'event: ingest_progress',
          'data: {"stage":"parsing","progress":50,"message":"Parsing document..."}',
          '',
          'event: ingest_progress',
          'data: {"stage":"extracting","progress":100,"message":"Extraction complete"}',
          '',
          'event: ckb_summary',
          `data: ${JSON.stringify({ ckb_id: 'ckb-001', name: 'Test KB', n_entities: 42, n_relations: 67, n_chunks: 128 })}`,
          '',
        ].join('\n'),
      });
    }
    return route.continue();
  });

  // POST /api/generate/blueprint — SSE streaming
  await page.route('**/api/generate/blueprint', (route) => {
    if (route.request().method() === 'POST') {
      return route.fulfill({
        status: 200,
        contentType: 'text/event-stream',
        body: [
          'event: blueprint',
          `data: ${JSON.stringify({
            id: 'bp-001',
            course_config_id: 'cfg-001',
            generated_at: '2025-12-10T10:00:00Z',
            status: 'ready',
            estimated_duration_minutes: 60,
            modules: [
              {
                id: 'bp-mod-001',
                sequence_order: 0,
                title: 'Introduzione',
                entity_ids: ['c-001'],
                objectives: [{ id: 'obj-001', statement: 'Comprendere i concetti base', bloom_level: 'understand', source_entity_ids: ['c-001'] }],
                estimated_duration_minutes: 20,
              },
            ],
            course_arc: { opening_hook: 'La sicurezza prima di tutto', course_goal: 'Formazione completa', closing_message: 'Congratulazioni!' },
          })}`,
          '',
        ].join('\n'),
      });
    }
    return route.continue();
  });

  // POST /api/generate — SSE streaming
  await page.route('**/api/generate', (route) => {
    if (route.request().method() === 'POST') {
      return route.fulfill({
        status: 200,
        contentType: 'text/event-stream',
        body: [
          'event: generation_progress',
          'data: {"stage":"generating","progress":100,"message":"Generation complete"}',
          '',
        ].join('\n'),
      });
    }
    return route.continue();
  });

  // ── Batch routes (/api/v1/batch) ──────────────────────────────

  await page.route('**/api/v1/batch', (route) => {
    if (route.request().method() === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([]),
      });
    }
    return route.continue();
  });

  // ── Catch-all for unmatched /api routes — return 200 empty ────
  // This prevents tests from failing on unexpected API calls.
  await page.route('**/api/**', (route) => {
    // Only intercept if no previous route matched (Playwright routes are LIFO)
    // This is registered last so it has lowest priority.
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({}),
    });
  });
}
