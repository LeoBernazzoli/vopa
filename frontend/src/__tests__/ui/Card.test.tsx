import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { Card } from '../../components/ui/Card';

describe('Card', () => {
  it('renders children', () => {
    render(<Card>Card content</Card>);
    expect(screen.getByText('Card content')).toBeInTheDocument();
  });

  it('applies interactive styles when interactive=true', () => {
    const { container } = render(<Card interactive>Interactive</Card>);
    expect(container.firstElementChild!.className).toContain('cursor-pointer');
  });

  it('does not apply interactive styles by default', () => {
    const { container } = render(<Card>Default</Card>);
    expect(container.firstElementChild!.className).not.toContain('cursor-pointer');
  });

  it('handles click events', async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(<Card interactive onClick={onClick}>Clickable</Card>);
    await user.click(screen.getByText('Clickable'));
    expect(onClick).toHaveBeenCalledOnce();
  });

  it('applies custom className', () => {
    const { container } = render(<Card className="p-4">Content</Card>);
    expect(container.firstElementChild!.className).toContain('p-4');
  });
});
