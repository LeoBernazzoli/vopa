import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { Dialog } from '../../components/ui/Dialog';

describe('Dialog', () => {
  it('renders nothing when open=false', () => {
    const { container } = render(
      <Dialog open={false} onClose={vi.fn()}>Content</Dialog>,
    );
    expect(container.innerHTML).toBe('');
  });

  it('renders children when open=true', () => {
    render(
      <Dialog open={true} onClose={vi.fn()}>Dialog content</Dialog>,
    );
    expect(screen.getByText('Dialog content')).toBeInTheDocument();
  });

  it('renders title when provided', () => {
    render(
      <Dialog open={true} onClose={vi.fn()} title="My Dialog">Body</Dialog>,
    );
    expect(screen.getByText('My Dialog')).toBeInTheDocument();
  });

  it('has role="dialog" and aria-modal', () => {
    render(
      <Dialog open={true} onClose={vi.fn()} title="Test">Content</Dialog>,
    );
    const dialog = screen.getByRole('dialog');
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(dialog).toHaveAttribute('aria-label', 'Test');
  });

  it('calls onClose when close button is clicked', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(
      <Dialog open={true} onClose={onClose}>Content</Dialog>,
    );
    const closeBtn = screen.getByLabelText('Chiudi');
    await user.click(closeBtn);
    expect(onClose).toHaveBeenCalledOnce();
  });

  it('calls onClose when backdrop is clicked', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(
      <Dialog open={true} onClose={onClose}>Content</Dialog>,
    );
    // The backdrop is the first absolute inset-0 div
    const backdrop = document.querySelector('.bg-black\\/20') as HTMLElement;
    await user.click(backdrop);
    expect(onClose).toHaveBeenCalledOnce();
  });

  it('calls onClose when Escape key is pressed', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(
      <Dialog open={true} onClose={onClose}>Content</Dialog>,
    );
    await user.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalledOnce();
  });
});
