import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { DocumentsPage } from '../../pages/DocumentsPage';

describe('DocumentsPage', () => {
  it('renders the page heading', () => {
    render(<DocumentsPage />);
    expect(screen.getByText('Libreria Documenti')).toBeInTheDocument();
  });

  it('renders the document count', () => {
    render(<DocumentsPage />);
    expect(screen.getByText(/8 documenti/)).toBeInTheDocument();
  });

  it('renders the drag and drop zone', () => {
    render(<DocumentsPage />);
    expect(screen.getByText('Trascina qui i tuoi file')).toBeInTheDocument();
  });

  it('renders sort buttons (Data, Nome, Stato)', () => {
    render(<DocumentsPage />);
    expect(screen.getByText('Data')).toBeInTheDocument();
    expect(screen.getByText('Nome')).toBeInTheDocument();
    expect(screen.getByText('Stato')).toBeInTheDocument();
  });

  it('renders status filter chips', () => {
    render(<DocumentsPage />);
    // Status labels appear both in filter chips (buttons with aria-pressed) and in document badge
    // Use getAllByText and verify at least one exists for each
    expect(screen.getAllByText('Caricamento').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Elaborazione').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Pronto').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Errore').length).toBeGreaterThanOrEqual(1);
  });

  it('renders document cards', () => {
    render(<DocumentsPage />);
    expect(screen.getByText('Manuale_Procedure_HR_2025.pdf')).toBeInTheDocument();
    expect(screen.getByText('Onboarding Guide NewHires.docx')).toBeInTheDocument();
  });

  it('renders type filter chips', () => {
    render(<DocumentsPage />);
    expect(screen.getAllByText('PDF').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('DOCX').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('MD').length).toBeGreaterThanOrEqual(1);
  });

  it('filters documents by status', async () => {
    const user = userEvent.setup();
    render(<DocumentsPage />);
    // Find the "Errore" filter chip (the button with aria-pressed)
    const errorChips = screen.getAllByText('Errore');
    const filterChip = errorChips.find((el) => el.closest('button[aria-pressed]'))!.closest('button')!;
    await user.click(filterChip);
    // Should show only the error document
    expect(screen.getByText('sicurezza_lavoro_normativa.html')).toBeInTheDocument();
    // Other ready docs should be filtered out
    expect(screen.queryByText('Manuale_Procedure_HR_2025.pdf')).not.toBeInTheDocument();
  });

  it('shows Reset button when filters are active', async () => {
    const user = userEvent.setup();
    render(<DocumentsPage />);
    const errorChips = screen.getAllByText('Errore');
    const filterChip = errorChips.find((el) => el.closest('button[aria-pressed]'))!.closest('button')!;
    await user.click(filterChip);
    expect(screen.getByText('Reset')).toBeInTheDocument();
  });

  it('renders preview and delete buttons on document cards', () => {
    render(<DocumentsPage />);
    const previewBtns = screen.getAllByLabelText('Anteprima');
    const deleteBtns = screen.getAllByLabelText('Elimina');
    expect(previewBtns.length).toBeGreaterThan(0);
    expect(deleteBtns.length).toBeGreaterThan(0);
  });
});
