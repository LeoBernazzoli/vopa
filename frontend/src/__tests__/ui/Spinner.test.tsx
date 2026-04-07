import { render } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { Spinner } from '../../components/ui/Spinner';

describe('Spinner', () => {
  it('renders an SVG element', () => {
    const { container } = render(<Spinner />);
    const svg = container.querySelector('svg');
    expect(svg).toBeInTheDocument();
  });

  it('applies default size of 20', () => {
    const { container } = render(<Spinner />);
    const svg = container.querySelector('svg')!;
    expect(svg.getAttribute('width')).toBe('20');
    expect(svg.getAttribute('height')).toBe('20');
  });

  it('applies custom size', () => {
    const { container } = render(<Spinner size={40} />);
    const svg = container.querySelector('svg')!;
    expect(svg.getAttribute('width')).toBe('40');
    expect(svg.getAttribute('height')).toBe('40');
  });

  it('has spinning animation', () => {
    const { container } = render(<Spinner />);
    const svg = container.querySelector('svg')!;
    expect(svg.style.animation).toContain('spin');
  });

  it('applies custom className', () => {
    const { container } = render(<Spinner className="text-red-500" />);
    expect(container.querySelector('svg')!.className.baseVal).toContain('text-red-500');
  });
});
