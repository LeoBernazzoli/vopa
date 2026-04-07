import { render } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { CallbackPage } from '../../auth/CallbackPage';

const mockNavigate = vi.fn();

// Use real router but override useNavigate
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  };
});

const mockHandleCallback = vi.fn();

vi.mock('../../store/authStore.ts', () => ({
  useAuthStore: (selector: (s: { handleCallback: () => Promise<void>; isAuthenticated: boolean }) => unknown) =>
    selector({ handleCallback: mockHandleCallback, isAuthenticated: false }),
}));

describe('CallbackPage', () => {
  it('renders a spinner while processing callback', () => {
    const { container } = render(
      <MemoryRouter>
        <CallbackPage />
      </MemoryRouter>,
    );
    const svg = container.querySelector('svg');
    expect(svg).toBeInTheDocument();
  });

  it('calls handleCallback on mount', () => {
    render(
      <MemoryRouter>
        <CallbackPage />
      </MemoryRouter>,
    );
    expect(mockHandleCallback).toHaveBeenCalled();
  });
});
