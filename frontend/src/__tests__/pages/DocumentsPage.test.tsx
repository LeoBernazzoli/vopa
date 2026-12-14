import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { apiClient } from '../../api/client';
import { DocumentsPage } from '../../pages/DocumentsPage';

const { apiDocs } = vi.hoisted(() => ({
  apiDocs: [
    {
      id: 'doc-1',
      original_filename: 'Manuale_Procedure_HR_2025.pdf',
      mime_type: 'application/pdf',
      size_bytes: 2_400_000,
      status: 'ready',
      entity_count: 42,
      relation_count: 17,
      detected_language: 'it',
      uploaded_at: '2026-01-12T09:00:00Z',
    },
    {
      id: 'doc-2',
      original_filename: 'Onboarding Guide NewHires.docx',
      mime_type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      size_bytes: 512_000,
      status: 'ready',
      entity_count: 12,
      relation_count: 5,
      detected_language: 'en',
      uploaded_at: '2026-01-11T09:00:00Z',
    },
    {
      id: 'doc-3',
      original_filename: 'sicurezza_lavoro_normativa.html',
      mime_type: 'text/html',
      size_bytes: 80_000,
      status: 'error',
      error_message: 'Parsing failed',
      uploaded_at: '2026-01-10T09:00:00Z',
    },
  ],
}));

vi.mock('../../api/client.ts', () => ({
  apiClient: {
    get: vi.fn().mockResolvedValue({ data: apiDocs }),
    post: vi.fn(),
    delete: vi.fn(),
  },
}));

async function renderLoaded() {
  render(<DocumentsPage />);
  await screen.findByRole('heading', { name: 'Libreria Documenti' });
}

function statusChip(label: string): HTMLElement {
  return screen.getAllByText(label).find((el) => el.closest('button[aria-pressed]'))!.closest('button')!;
}

describe('DocumentsPage', () => {
  it('shows a loading state, then the page heading', async () => {
    render(<DocumentsPage />);
    expect(screen.getByText('Caricamento documenti...')).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Libreria Documenti' })).toBeInTheDocument();
    expect(apiClient.get).toHaveBeenCalledWith('/documents');
  });

  it('renders the document and ready counts', async () => {
    await renderLoaded();
    expect(screen.getByText(/3 documenti · 2 pronti/)).toBeInTheDocument();
  });

  it('renders the drag and drop zone', async () => {
    await renderLoaded();
    expect(screen.getByText('Trascina qui i tuoi file')).toBeInTheDocument();
  });

  it('renders sort buttons (Data, Nome, Stato)', async () => {
    await renderLoaded();
    expect(screen.getByRole('button', { name: 'Data' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Nome' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Stato' })).toBeInTheDocument();
  });

  it('renders status filter chips', async () => {
    await renderLoaded();
    for (const label of ['Pronto', 'Elaborazione', 'Caricato', 'Errore']) {
      expect(statusChip(label)).toHaveAttribute('aria-pressed', 'false');
    }
  });

  it('renders document cards', async () => {
    await renderLoaded();
    expect(screen.getByText('Manuale_Procedure_HR_2025.pdf')).toBeInTheDocument();
    expect(screen.getByText('Onboarding Guide NewHires.docx')).toBeInTheDocument();
    expect(screen.getByText('sicurezza_lavoro_normativa.html')).toBeInTheDocument();
  });

  it('renders type filter chips', async () => {
    await renderLoaded();
    expect(screen.getAllByText('PDF').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('DOCX').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('MD').length).toBeGreaterThanOrEqual(1);
  });

  it('filters documents by status and shows the filtered count', async () => {
    const user = userEvent.setup();
    await renderLoaded();
    await user.click(statusChip('Errore'));

    expect(statusChip('Errore')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('sicurezza_lavoro_normativa.html')).toBeInTheDocument();
    expect(screen.queryByText('Manuale_Procedure_HR_2025.pdf')).not.toBeInTheDocument();
    expect(screen.getByText('1 documenti trovati')).toBeInTheDocument();
  });

  it('clears the status filter when the chip is clicked again', async () => {
    const user = userEvent.setup();
    await renderLoaded();
    await user.click(statusChip('Errore'));
    await user.click(statusChip('Errore'));

    expect(screen.getByText('Manuale_Procedure_HR_2025.pdf')).toBeInTheDocument();
    expect(screen.queryByText('1 documenti trovati')).not.toBeInTheDocument();
  });

  it('renders preview and delete buttons on each document card', async () => {
    await renderLoaded();
    expect(screen.getAllByLabelText('Anteprima')).toHaveLength(apiDocs.length);
    expect(screen.getAllByLabelText('Elimina')).toHaveLength(apiDocs.length);
  });

  it('removes a document from the list when it is deleted', async () => {
    const user = userEvent.setup();
    await renderLoaded();

    const card = screen.getByText('sicurezza_lavoro_normativa.html').closest('.group') as HTMLElement;
    await user.click(within(card).getByLabelText('Elimina'));

    expect(apiClient.delete).toHaveBeenCalledWith('/documents/doc-3');
    expect(screen.queryByText('sicurezza_lavoro_normativa.html')).not.toBeInTheDocument();
  });
});
