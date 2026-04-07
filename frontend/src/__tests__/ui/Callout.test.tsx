import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { Callout } from '../../components/ui/Callout';

describe('Callout', () => {
  it('renders children text', () => {
    render(<Callout>Important note</Callout>);
    expect(screen.getByText('Important note')).toBeInTheDocument();
  });

  it('uses editorial font styling', () => {
    const { container } = render(<Callout>Styled note</Callout>);
    const inner = container.querySelector('.font-editorial');
    expect(inner).toBeInTheDocument();
    expect(inner?.className).toContain('italic');
  });

  it('applies custom className', () => {
    const { container } = render(<Callout className="mt-4">Content</Callout>);
    expect(container.firstElementChild!.className).toContain('mt-4');
  });
});
