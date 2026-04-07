import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { DashboardPage } from '../../pages/DashboardPage';

// Use real router
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return actual;
});

// Mock chatStore
vi.mock('../../store/chatStore.ts', () => ({
  useChatStore: (selector: (s: { createConversation: () => string }) => unknown) =>
    selector({ createConversation: () => 'conv-123' }),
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

  it('renders project section', () => {
    renderDashboard();
    expect(screen.getByText('I tuoi Progetti')).toBeInTheDocument();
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
