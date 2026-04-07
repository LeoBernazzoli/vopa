import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { SplitLayout } from '../../layouts/SplitLayout';

describe('SplitLayout', () => {
  it('renders left and right panels', () => {
    render(
      <SplitLayout
        left={<div>Left panel</div>}
        right={<div>Right panel</div>}
      />,
    );
    expect(screen.getByText('Left panel')).toBeInTheDocument();
    expect(screen.getByText('Right panel')).toBeInTheDocument();
  });

  it('applies default left width', () => {
    const { container } = render(
      <SplitLayout
        left={<div>Left</div>}
        right={<div>Right</div>}
      />,
    );
    const leftPanel = container.querySelector('[style*="width"]') as HTMLElement;
    expect(leftPanel.style.width).toBe('400px');
  });

  it('applies custom defaultLeftWidth', () => {
    const { container } = render(
      <SplitLayout
        left={<div>Left</div>}
        right={<div>Right</div>}
        defaultLeftWidth={500}
      />,
    );
    const leftPanel = container.querySelector('[style*="width"]') as HTMLElement;
    expect(leftPanel.style.width).toBe('500px');
  });

  it('renders the resize handle', () => {
    const { container } = render(
      <SplitLayout
        left={<div>Left</div>}
        right={<div>Right</div>}
      />,
    );
    const handle = container.querySelector('.cursor-col-resize');
    expect(handle).toBeInTheDocument();
  });
});
