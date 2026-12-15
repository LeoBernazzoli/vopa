import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { SearchDialog } from '../../components/search/SearchDialog';

// Mock useSearch hook
vi.mock('../../hooks/useSearch', () => ({
  useSearch: () => ({
    query: '',
    setQuery: vi.fn(),
    results: [],
    isLoading: false,
    recentSearches: [],
    addRecentSearch: vi.fn(),
    clearRecentSearches: vi.fn(),
  }),
}));

describe('SearchDialog', () => {
  it('renders nothing when open=false', () => {
    const { container } = render(<SearchDialog open={false} onClose={vi.fn()} />);
    expect(container.innerHTML).toBe('');
  });

  it('renders dialog when open=true', () => {
    render(<SearchDialog open={true} onClose={vi.fn()} />);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('has aria-modal and aria-label', () => {
    render(<SearchDialog open={true} onClose={vi.fn()} />);
    const dialog = screen.getByRole('dialog');
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(dialog).toHaveAttribute('aria-label', 'Cerca');
  });

  it('renders the search input with combobox role', () => {
    render(<SearchDialog open={true} onClose={vi.fn()} />);
    expect(screen.getByRole('combobox')).toBeInTheDocument();
  });

  it('renders the search input with placeholder', () => {
    render(<SearchDialog open={true} onClose={vi.fn()} />);
    expect(screen.getByPlaceholderText('Cerca documenti, materiali, progetti...')).toBeInTheDocument();
  });

  it('renders the Esc keyboard hint', () => {
    render(<SearchDialog open={true} onClose={vi.fn()} />);
    expect(screen.getByText('Esc')).toBeInTheDocument();
  });

  it('shows empty state when no query and no recent searches', () => {
    render(<SearchDialog open={true} onClose={vi.fn()} />);
    expect(screen.getByText('Cerca documenti, materiali e progetti')).toBeInTheDocument();
  });

  it('calls onClose when backdrop is clicked', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(<SearchDialog open={true} onClose={onClose} />);
    const backdrop = document.querySelector('.bg-ink-900\\/10') as HTMLElement;
    await user.click(backdrop);
    expect(onClose).toHaveBeenCalledOnce();
  });

  it('has listbox role for results area', () => {
    render(<SearchDialog open={true} onClose={vi.fn()} />);
    expect(screen.getByRole('listbox', { name: 'Risultati ricerca' })).toBeInTheDocument();
  });
});
