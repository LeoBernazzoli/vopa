import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { Panel } from '../../components/ui/Panel';

describe('Panel', () => {
  it('renders children', () => {
    render(<Panel>Panel content</Panel>);
    expect(screen.getByText('Panel content')).toBeInTheDocument();
  });

  it('applies padded class by default', () => {
    const { container } = render(<Panel>Content</Panel>);
    const div = container.firstElementChild!;
    expect(div.className).toContain('px-20');
    expect(div.className).toContain('py-24');
  });

  it('removes padding when padded=false', () => {
    const { container } = render(<Panel padded={false}>Content</Panel>);
    const div = container.firstElementChild!;
    expect(div.className).not.toContain('px-20');
  });

  it('applies custom className', () => {
    const { container } = render(<Panel className="my-custom">Content</Panel>);
    expect(container.firstElementChild!.className).toContain('my-custom');
  });

  it('passes extra HTML attributes', () => {
    render(<Panel data-testid="panel">Content</Panel>);
    expect(screen.getByTestId('panel')).toBeInTheDocument();
  });
});
