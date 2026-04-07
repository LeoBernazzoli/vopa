import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { ProgressBar } from '../../components/ui/ProgressBar';

describe('ProgressBar', () => {
  it('renders without crashing', () => {
    const { container } = render(<ProgressBar value={50} />);
    expect(container.firstElementChild).toBeInTheDocument();
  });

  it('renders label when provided', () => {
    render(<ProgressBar value={75} label="Loading" />);
    expect(screen.getByText('Loading')).toBeInTheDocument();
  });

  it('displays percentage when label is provided', () => {
    render(<ProgressBar value={75} label="Progress" />);
    expect(screen.getByText('75%')).toBeInTheDocument();
  });

  it('clamps value to 0-100 range', () => {
    render(<ProgressBar value={150} label="Over" />);
    expect(screen.getByText('100%')).toBeInTheDocument();
  });

  it('clamps negative values to 0', () => {
    render(<ProgressBar value={-10} label="Under" />);
    expect(screen.getByText('0%')).toBeInTheDocument();
  });

  it('supports custom max value', () => {
    render(<ProgressBar value={5} max={10} label="Half" />);
    expect(screen.getByText('50%')).toBeInTheDocument();
  });

  it('sets width style based on percentage', () => {
    const { container } = render(<ProgressBar value={60} />);
    const bar = container.querySelector('.bg-ink-900') as HTMLElement;
    expect(bar.style.width).toBe('60%');
  });
});
