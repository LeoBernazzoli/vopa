/**
 * Fake backend data for the e2e suite. Shapes follow the FastAPI responses
 * (backend/schemas) that the pages read.
 */

const CREATED_AT = '2026-01-12T09:30:00Z';
const UPDATED_AT = '2026-01-14T16:05:00Z';

export const projects = [
  {
    id: 'proj-haccp',
    title: 'Sicurezza alimentare in cucina',
    description: 'Corso base sul piano HACCP per il personale di cucina',
    cover_image_url: null,
    document_count: 2,
    material_count: 1,
    created_at: CREATED_AT,
    updated_at: UPDATED_AT,
  },
  {
    id: 'proj-onboarding',
    title: 'Onboarding magazzino',
    description: 'Procedure di ricevimento merci e stoccaggio',
    cover_image_url: null,
    document_count: 1,
    material_count: 1,
    created_at: CREATED_AT,
    updated_at: CREATED_AT,
  },
];

export const documents = [
  {
    id: 'doc-haccp',
    filename: 'doc-haccp.pdf',
    original_filename: 'manuale_haccp_aziendale.pdf',
    mime_type: 'application/pdf',
    size_bytes: 2_480_000,
    status: 'ready',
    entity_count: 186,
    relation_count: 412,
    detected_language: 'it',
    pipeline_version: '15.3',
    error_message: null,
    uploaded_at: '2026-01-12T09:31:00Z',
  },
  {
    id: 'doc-pulizia',
    filename: 'doc-pulizia.pdf',
    original_filename: 'procedure_pulizia_sanificazione.pdf',
    mime_type: 'application/pdf',
    size_bytes: 940_000,
    status: 'ready',
    entity_count: 94,
    relation_count: 201,
    detected_language: 'it',
    pipeline_version: '15.3',
    error_message: null,
    uploaded_at: '2026-01-12T09:33:00Z',
  },
  {
    id: 'doc-magazzino',
    filename: 'doc-magazzino.docx',
    original_filename: 'ricevimento_merci.docx',
    mime_type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    size_bytes: 310_000,
    status: 'processing',
    entity_count: 0,
    relation_count: 0,
    detected_language: 'it',
    pipeline_version: '15.3',
    error_message: null,
    uploaded_at: '2026-01-14T15:58:00Z',
  },
];

export const materials = [
  {
    id: 'mat-haccp',
    project_id: 'proj-haccp',
    title: 'Corso HACCP per addetti di cucina',
    material_type: 'course',
    status: 'ready',
    module_count: 2,
    created_at: UPDATED_AT,
  },
  {
    id: 'mat-magazzino',
    project_id: 'proj-onboarding',
    title: 'Quiz ricevimento merci',
    material_type: 'quiz',
    status: 'generating',
    module_count: 1,
    created_at: UPDATED_AT,
  },
];

export const chatSession = {
  id: 'session-haccp',
  project_id: 'proj-haccp',
  session_type: 'configuration',
  config_status: 'approved',
  material_id: 'mat-haccp',
  message_count: 2,
  created_at: CREATED_AT,
  updated_at: UPDATED_AT,
};

export const chatMessages = [
  {
    id: 'msg-1',
    role: 'user',
    content: 'Vorrei un corso base sul piano HACCP per i nuovi addetti di cucina.',
    message_type: 'text',
    created_at: CREATED_AT,
  },
  {
    id: 'msg-2',
    role: 'assistant',
    content: 'Il corso è pronto: due moduli basati sul manuale HACCP aziendale.',
    message_type: 'text',
    created_at: UPDATED_AT,
  },
];

const principlesModule = {
  version: 1,
  blocks: [
    { id: 'b-1', type: 'heading', level: 1, text: 'I principi del sistema HACCP' },
    {
      id: 'b-2',
      type: 'paragraph',
      outerTag: 'p',
      html: '<p>Un punto critico di controllo è la fase in cui un controllo è indispensabile per eliminare un pericolo.</p>',
    },
    {
      id: 'b-3',
      type: 'quiz_mc',
      question: 'Che cosa indica un limite critico?',
      options: [
        { text: 'Il valore che separa un prodotto sicuro da uno non sicuro', correct: true },
        { text: 'Il numero massimo di controlli giornalieri', correct: false },
      ],
      explanation: 'Il limite critico è un criterio misurabile, come una temperatura.',
    },
  ],
};

const coldChainModule = {
  version: 1,
  blocks: [
    { id: 'c-1', type: 'heading', level: 1, text: 'Catena del freddo' },
    {
      id: 'c-2',
      type: 'paragraph',
      outerTag: 'p',
      html: '<p>Gli alimenti refrigerati vanno conservati tra 0 e 4 °C.</p>',
    },
  ],
};

export const modules = [
  {
    id: 'mod-1',
    title: 'I principi del sistema HACCP',
    content_json: principlesModule,
    content_html: '<h1>I principi del sistema HACCP</h1>\n<p>Un punto critico di controllo è la fase in cui un controllo è indispensabile per eliminare un pericolo.</p>',
  },
  {
    id: 'mod-2',
    title: 'Catena del freddo',
    content_json: coldChainModule,
    content_html: '<h1>Catena del freddo</h1>\n<p>Gli alimenti refrigerati vanno conservati tra 0 e 4 °C.</p>',
  },
].map((module, index) => ({
  ...module,
  material_id: 'mat-haccp',
  order_index: index,
  content_md: null,
  bloom_level: 'understand',
  duration_minutes: 20,
  status: 'ready',
}));

export const searchResults = {
  documents: [
    { id: 'doc-haccp', original_filename: 'manuale_haccp_aziendale.pdf', snippet: 'punti critici di controllo' },
  ],
  materials: [{ id: 'mat-haccp', title: 'Corso HACCP per addetti di cucina', description: 'Due moduli' }],
};

/** POST /materials/{id}/export answers once the file is in object storage. */
export const exportResult = {
  export_id: 'export-haccp',
  download_url: 'http://localhost:9000/vopa-exports/corso-haccp.pdf',
  file_size: 182_340,
  format: 'pdf',
  status: 'ready',
  source: 'canonical_package',
};
