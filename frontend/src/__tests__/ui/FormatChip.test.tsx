import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { FormatChip } from '../../components/ui/FormatChip';

describe('FormatChip', () => {
  it('renders label text', () => {
    render(<FormatChip label="Course" />);
    expect(screen.getByText('Course')).toBeInTheDocument();
  });

  it('renders as a button', () => {
    render(<FormatChip label="Course" />);
    expect(screen.getByRole('button')).toBeInTheDocument();
  });

  it('has aria-pressed=false when not selected', () => {
    render(<FormatChip label="Course" />);
    expect(screen.getByRole('button')).toHaveAttribute('aria-pressed', 'false');
  });

  it('has aria-pressed=true when selected', () => {
    render(<FormatChip label="Course" selected />);
    expect(screen.getByRole('button')).toHaveAttribute('aria-pressed', 'true');
  });

  it('applies selected styles when selected', () => {
    render(<FormatChip label="Selected" selected />);
    expect(screen.getByRole('button').className).toContain('bg-ink-900');
  });

  it('calls onClick when clicked', async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(<FormatChip label="Click me" onClick={onClick} />);
    await user.click(screen.getByRole('button'));
    expect(onClick).toHaveBeenCalledOnce();
  });

  it('renders icon when provided', () => {
    render(<FormatChip label="With Icon" icon={<span data-testid="chip-icon">📄</span>} />);
    expect(screen.getByTestId('chip-icon')).toBeInTheDocument();
  });
});
