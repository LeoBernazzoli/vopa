import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { ProjectPage } from '../../pages/ProjectPage';

// Mock useParams
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return {
    ...actual,
    useParams: () => ({ id: 'proj-1' }),
    useNavigate: () => vi.fn(),
  };
});

describe('ProjectPage', () => {
  it('renders without crashing', () => {
    render(<ProjectPage />);
    expect(screen.getByText('Evacuazione Strutturale — Corso Sicurezza')).toBeInTheDocument();
  });

  it('renders the VOPA Engine chat header', () => {
    render(<ProjectPage />);
    expect(screen.getByText('VOPA Engine')).toBeInTheDocument();
  });

  it('renders the chat input', () => {
    render(<ProjectPage />);
    expect(screen.getByPlaceholderText('Scrivi un messaggio...')).toBeInTheDocument();
  });

  it('renders config status badge', () => {
    render(<ProjectPage />);
    expect(screen.getByText('Config pronta')).toBeInTheDocument();
  });

  it('renders document selector section', () => {
    render(<ProjectPage />);
    expect(screen.getByText('Documenti sorgente')).toBeInTheDocument();
  });

  it('renders mock documents in the selector', () => {
    render(<ProjectPage />);
    expect(screen.getByText('Manuale_Procedure_HR_2025.pdf')).toBeInTheDocument();
    expect(screen.getByText('Policy_Antincendio_Rev3.pdf')).toBeInTheDocument();
  });

  it('renders chat messages', () => {
    render(<ProjectPage />);
    expect(screen.getByText(/Ho analizzato i 3 documenti selezionati/)).toBeInTheDocument();
  });

  it('renders the config proposal card', () => {
    render(<ProjectPage />);
    expect(screen.getByText('Configurazione Proposta')).toBeInTheDocument();
  });

  it('renders canvas panel with project description', () => {
    render(<ProjectPage />);
    expect(screen.getByText(/Corso completo sulle procedure di evacuazione/)).toBeInTheDocument();
  });

  it('renders stats cards on canvas', () => {
    render(<ProjectPage />);
    expect(screen.getByText('847')).toBeInTheDocument();
    expect(screen.getByText('1,203')).toBeInTheDocument();
  });

  it('renders Approve/Modify buttons on config proposal', () => {
    render(<ProjectPage />);
    const approveBtn = screen.getByRole('button', { name: /Approva/ });
    expect(approveBtn).toBeInTheDocument();
    const modifyBtn = screen.getByRole('button', { name: /Modifica/ });
    expect(modifyBtn).toBeInTheDocument();
  });
});
