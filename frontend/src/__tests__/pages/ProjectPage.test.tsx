import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, it, expect, vi } from 'vitest';
import { apiClient } from '../../api/client';
import { createChatSession, getProject, getProjectChatSessions } from '../../api/projects';
import { ProjectPage } from '../../pages/ProjectPage';

const { getRoutes } = vi.hoisted(() => ({
  getRoutes: new Map<string, unknown>(),
}));

// Use the real router: the page reads the project id from the URL
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return actual;
});

vi.mock('../../api/projects.ts', () => ({
  getProject: vi.fn(),
  getProjectDocuments: vi.fn(),
  getProjectChatSessions: vi.fn(),
  createChatSession: vi.fn(),
  updateProject: vi.fn(),
}));

vi.mock('../../api/client.ts', () => ({
  apiClient: {
    get: vi.fn(async (url: string) => {
      if (!getRoutes.has(url)) throw new Error(`Unexpected GET ${url}`);
      return { data: getRoutes.get(url) };
    }),
    post: vi.fn(),
    put: vi.fn(),
  },
  getValidAccessToken: vi.fn().mockResolvedValue(''),
}));

const documents = [
  {
    id: 'doc-1',
    filename: 'doc-1.pdf',
    original_filename: 'manuale_haccp.pdf',
    status: 'ready',
    size_bytes: 1_200_000,
    page_count: 24,
    entity_count: 40,
    relation_count: 12,
  },
  {
    id: 'doc-2',
    filename: 'doc-2.pdf',
    original_filename: 'procedure_pulizia.pdf',
    status: 'processing',
    size_bytes: 300_000,
    page_count: 6,
    entity_count: 8,
    relation_count: 3,
  },
];

const proposedConfig = {
  material_type: 'course',
  course: { title: 'HACCP per operatori', description: 'Igiene e sicurezza alimentare' },
};

function renderProject() {
  return render(
    <MemoryRouter initialEntries={['/project/proj-1']}>
      <Routes>
        <Route path="/project/:id" element={<ProjectPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

async function renderLoaded() {
  renderProject();
  await screen.findByRole('heading', { name: 'Corso HACCP' });
}

describe('ProjectPage', () => {
  beforeEach(async () => {
    const projects = await import('../../api/projects');
    vi.mocked(projects.getProject).mockResolvedValue({
      id: 'proj-1',
      title: 'Corso HACCP',
      description: 'Formazione per il personale di cucina',
      cover_image_url: null,
      document_count: 2,
      material_count: 0,
      created_at: '2026-01-10T10:00:00Z',
      updated_at: '2026-01-12T10:00:00Z',
    });
    vi.mocked(projects.getProjectDocuments).mockResolvedValue(documents as never);
    vi.mocked(projects.getProjectChatSessions).mockResolvedValue([{ id: 'session-1' }] as never);
    vi.mocked(projects.createChatSession).mockResolvedValue({ id: 'session-new' } as never);

    getRoutes.clear();
    getRoutes.set('/chat/sessions/session-1/messages', [
      {
        id: 'msg-1',
        role: 'assistant',
        content: 'Ciao! Che materiale vuoi creare?',
        message_type: 'text',
        created_at: '2026-01-12T10:00:00Z',
      },
    ]);
    getRoutes.set('/chat/sessions/session-1', { id: 'session-1', config_status: 'collecting' });
  });

  it('loads the project and shows its title and description', async () => {
    await renderLoaded();
    expect(getProject).toHaveBeenCalledWith('proj-1');
    expect(screen.getByText('Formazione per il personale di cucina')).toBeInTheDocument();
  });

  it('lists the source documents with their knowledge graph counts', async () => {
    await renderLoaded();
    expect(screen.getByText('40 entità')).toBeInTheDocument();
    expect(screen.getByText('12 relazioni')).toBeInTheDocument();
    expect(screen.getByText('8 entità')).toBeInTheDocument();
    expect(screen.getAllByText('In elaborazione').length).toBeGreaterThan(0);
  });

  it('lets the user select only the documents that are ready', async () => {
    await renderLoaded();
    const ready = screen.getByRole('checkbox', { name: /manuale_haccp\.pdf/ });
    const processing = screen.getByRole('checkbox', { name: /procedure_pulizia\.pdf/ });
    expect(ready).toBeChecked();
    expect(ready).toBeEnabled();
    expect(processing).not.toBeChecked();
    expect(processing).toBeDisabled();
    expect(screen.getByText('1/1 selezionati')).toBeInTheDocument();
  });

  it('selects the ready documents and sums the graph statistics', async () => {
    await renderLoaded();
    const statValue = (label: string) =>
      screen.getByText(label).parentElement!.querySelector('.text-\\[28px\\]')!.textContent;
    expect(statValue('Documenti')).toBe('1');
    expect(statValue('Entità KG')).toBe('48');
    expect(statValue('Relazioni')).toBe('15');
  });

  it('shows the chat history and the message input', async () => {
    await renderLoaded();
    expect(await screen.findByText('Ciao! Che materiale vuoi creare?')).toBeInTheDocument();
    expect(screen.getByPlaceholderText('Scrivi la tua risposta...')).toBeInTheDocument();
  });

  it('creates a configuration session when the project has none', async () => {
    vi.mocked(getProjectChatSessions).mockResolvedValueOnce([]);
    getRoutes.set('/chat/sessions/session-new/messages', []);
    getRoutes.set('/chat/sessions/session-new', { id: 'session-new', config_status: 'collecting' });

    await renderLoaded();
    await waitFor(() => expect(createChatSession).toHaveBeenCalledWith('proj-1', 'configuration'));
    expect(await screen.findByText('Descrivi il materiale che vuoi creare')).toBeInTheDocument();
  });

  it('shows an error state when the project cannot be loaded', async () => {
    vi.mocked(getProject).mockRejectedValueOnce(new Error('not found'));
    vi.spyOn(console, 'error').mockImplementation(() => {});
    renderProject();
    expect(await screen.findByText('Si è verificato un errore')).toBeInTheDocument();
  });

  it('approves a proposed configuration and shows the proposed structure', async () => {
    const user = userEvent.setup();
    getRoutes.set('/chat/sessions/session-1/messages', [
      {
        id: 'msg-2',
        role: 'assistant',
        content: 'Ecco la configurazione.',
        message_type: 'config_proposal',
        metadata: { proposed_config: proposedConfig },
        created_at: '2026-01-12T10:05:00Z',
      },
    ]);
    getRoutes.set('/chat/sessions/session-1', { id: 'session-1', config_status: 'ready' });
    getRoutes.set('/materials/mat-1/structure', {
      modules: [{ title: 'Igiene degli alimenti', order_index: 0, duration_minutes: 20 }],
    });
    vi.mocked(apiClient.post).mockResolvedValueOnce({ data: { material_id: 'mat-1' } });

    await renderLoaded();
    expect(await screen.findByText('Configurazione Proposta')).toBeInTheDocument();
    expect(screen.getByText('HACCP per operatori')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Modifica/ })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Approva/ }));

    expect(apiClient.post).toHaveBeenCalledWith('/chat/sessions/session-1/config/approve', {
      document_ids: ['doc-1'],
    });
    expect(await screen.findByText('Igiene degli alimenti')).toBeInTheDocument();
    expect(screen.getByText('Ecco la struttura proposta basata sulla tua configurazione:')).toBeInTheDocument();
  });
});
