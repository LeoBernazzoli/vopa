import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { listProjects } from '../../api/projects';
import { DashboardPage } from '../../pages/DashboardPage';

const { sampleProject } = vi.hoisted(() => ({
  sampleProject: {
    id: 'project-1',
    title: 'Corso HACCP',
    description: null,
    cover_image_url: null,
    document_count: 2,
    material_count: 1,
    created_at: '2026-01-10T10:00:00Z',
    updated_at: '2026-01-12T10:00:00Z',
  },
}));

// Use real router
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return actual;
});

// Mock the API: one project, no documents
vi.mock('../../api/projects.ts', () => ({
  listProjects: vi.fn().mockResolvedValue([sampleProject]),
  createProject: vi.fn(),
}));

vi.mock('../../api/client.ts', () => ({
  apiClient: {
    get: vi.fn().mockResolvedValue({ data: [] }),
    post: vi.fn(),
  },
}));

// Mock authStore
vi.mock('../../store/authStore.ts', () => ({
  useAuthStore: (selector: (s: { user: { name: string } | null }) => unknown) =>
    selector({ user: { name: 'Leo' } }),
}));

function renderDashboard(props: { initialView?: 'home' | 'projects' | 'documents' } = {}) {
  return render(
    <MemoryRouter>
      <DashboardPage {...props} />
    </MemoryRouter>,
  );
}

describe('DashboardPage', () => {
  it('renders greeting with user name', () => {
    renderDashboard();
    expect(screen.getByText(/Buongiorno, Leo/)).toBeInTheDocument();
  });

  it('renders the creation prompt text', () => {
    renderDashboard();
    expect(screen.getByText(/Cosa creiamo oggi/)).toBeInTheDocument();
  });

  it('renders format chips', () => {
    renderDashboard();
    expect(screen.getByText('Corso Completo')).toBeInTheDocument();
    expect(screen.getByText('Copione Podcast')).toBeInTheDocument();
    expect(screen.getByText('Set di Flashcard')).toBeInTheDocument();
    expect(screen.getByText('Schede di Verifica')).toBeInTheDocument();
  });

  it('renders the creation textarea', () => {
    renderDashboard();
    expect(screen.getByPlaceholderText(/Scegli un formato/)).toBeInTheDocument();
  });

  it('renders project section with the projects from the API', async () => {
    renderDashboard();
    expect(await screen.findByText('I tuoi Progetti')).toBeInTheDocument();
    expect(screen.getByText('Corso HACCP')).toBeInTheDocument();
    expect(screen.getByText('Vedi tutti (1)')).toBeInTheDocument();
  });

  it('hides project section when there are no projects', async () => {
    vi.mocked(listProjects).mockResolvedValueOnce([]);
    renderDashboard();
    await waitFor(() => expect(listProjects).toHaveBeenCalled());
    expect(screen.queryByText('I tuoi Progetti')).not.toBeInTheDocument();
  });

  it('renders documents section', () => {
    renderDashboard();
    expect(screen.getByText('La tua Libreria Documenti')).toBeInTheDocument();
  });

  it('renders the submit button', () => {
    renderDashboard();
    expect(screen.getByLabelText('Crea materiale')).toBeInTheDocument();
  });

  it('renders the attach button', () => {
    renderDashboard();
    expect(screen.getByLabelText('Allega dalla Libreria')).toBeInTheDocument();
  });

  it('toggles format chip selection', async () => {
    const user = userEvent.setup();
    renderDashboard();
    const chip = screen.getByText('Corso Completo').closest('button')!;
    expect(chip).toHaveAttribute('aria-pressed', 'false');
    await user.click(chip);
    expect(chip).toHaveAttribute('aria-pressed', 'true');
  });

  it('shows projects table when initialView=projects', () => {
    renderDashboard({ initialView: 'projects' });
    expect(screen.getByText('Tutti i Progetti')).toBeInTheDocument();
    expect(screen.getByRole('table', { name: 'Tutti i progetti' })).toBeInTheDocument();
  });

  it('shows documents table when initialView=documents', () => {
    renderDashboard({ initialView: 'documents' });
    expect(screen.getByText('Libreria Documenti')).toBeInTheDocument();
    expect(screen.getByRole('table', { name: 'Libreria documenti' })).toBeInTheDocument();
  });
});
