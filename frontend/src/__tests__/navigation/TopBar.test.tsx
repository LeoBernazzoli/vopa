import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { TopBar } from '../../components/navigation/TopBar';

describe('TopBar', () => {
  it('renders the search trigger button', () => {
    render(<TopBar />);
    expect(screen.getByLabelText('Cerca (Cmd+K)')).toBeInTheDocument();
  });

  it('renders Cerca... text', () => {
    render(<TopBar />);
    expect(screen.getByText('Cerca...')).toBeInTheDocument();
  });

  it('calls onSearchOpen when search button is clicked', async () => {
    const user = userEvent.setup();
    const onSearchOpen = vi.fn();
    render(<TopBar onSearchOpen={onSearchOpen} />);
    await user.click(screen.getByLabelText('Cerca (Cmd+K)'));
    expect(onSearchOpen).toHaveBeenCalledOnce();
  });

  it('renders trailing content when provided', () => {
    render(<TopBar trailing={<span data-testid="trailing">User</span>} />);
    expect(screen.getByTestId('trailing')).toBeInTheDocument();
  });

  it('renders as a header element', () => {
    render(<TopBar />);
    expect(screen.getByRole('banner')).toBeInTheDocument();
  });
});
