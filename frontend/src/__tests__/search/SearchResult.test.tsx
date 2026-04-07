import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { SearchResult } from '../../components/search/SearchResult';
import type { SearchResultItem } from '../../hooks/useSearch';

const mockItem: SearchResultItem = {
  id: '1',
  type: 'document',
  title: 'Test Document',
  subtitle: 'PDF · 10 pages',
  url: '/documents',
};

describe('SearchResult', () => {
  it('renders the item title', () => {
    render(
      <SearchResult item={mockItem} isActive={false} query="" id="sr-0" onClick={vi.fn()} />,
    );
    expect(screen.getByText('Test Document')).toBeInTheDocument();
  });

  it('renders the item subtitle', () => {
    render(
      <SearchResult item={mockItem} isActive={false} query="" id="sr-0" onClick={vi.fn()} />,
    );
    expect(screen.getByText('PDF · 10 pages')).toBeInTheDocument();
  });

  it('renders the type badge', () => {
    render(
      <SearchResult item={mockItem} isActive={false} query="" id="sr-0" onClick={vi.fn()} />,
    );
    expect(screen.getByText('Documento')).toBeInTheDocument();
  });

  it('has role="option" with aria-selected', () => {
    render(
      <SearchResult item={mockItem} isActive={true} query="" id="sr-0" onClick={vi.fn()} />,
    );
    const option = screen.getByRole('option');
    expect(option).toHaveAttribute('aria-selected', 'true');
  });

  it('calls onClick when clicked', async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(
      <SearchResult item={mockItem} isActive={false} query="" id="sr-0" onClick={onClick} />,
    );
    await user.click(screen.getByRole('option'));
    expect(onClick).toHaveBeenCalledOnce();
  });

  it('highlights matching text when query matches', () => {
    render(
      <SearchResult item={mockItem} isActive={false} query="Test" id="sr-0" onClick={vi.fn()} />,
    );
    expect(document.querySelector('mark')).toBeInTheDocument();
    expect(document.querySelector('mark')?.textContent).toBe('Test');
  });
});
