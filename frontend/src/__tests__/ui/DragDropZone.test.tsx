import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { DragDropZone } from '../../components/ui/DragDropZone';

describe('DragDropZone', () => {
  it('renders with default label and sublabel', () => {
    render(<DragDropZone onFiles={vi.fn()} />);
    expect(screen.getByText('Trascina qui i tuoi file')).toBeInTheDocument();
    expect(screen.getByText('oppure clicca per sfogliare')).toBeInTheDocument();
  });

  it('renders with custom label and sublabel', () => {
    render(
      <DragDropZone onFiles={vi.fn()} label="Drop files" sublabel="or click" />,
    );
    expect(screen.getByText('Drop files')).toBeInTheDocument();
    expect(screen.getByText('or click')).toBeInTheDocument();
  });

  it('has role="button" and is focusable', () => {
    render(<DragDropZone onFiles={vi.fn()} />);
    const zone = screen.getByRole('button', { name: 'Trascina qui i tuoi file' });
    expect(zone).toHaveAttribute('tabindex', '0');
  });

  it('has aria-label matching the label prop', () => {
    render(<DragDropZone onFiles={vi.fn()} label="Upload zone" />);
    expect(screen.getByRole('button', { name: 'Upload zone' })).toBeInTheDocument();
  });

  it('contains a hidden file input', () => {
    const { container } = render(<DragDropZone onFiles={vi.fn()} />);
    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    expect(input).toBeInTheDocument();
    expect(input.className).toContain('hidden');
  });

  it('passes accept prop to file input', () => {
    const { container } = render(<DragDropZone onFiles={vi.fn()} accept=".pdf" />);
    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    expect(input.getAttribute('accept')).toBe('.pdf');
  });
});
