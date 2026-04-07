import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { ProtectedRoute } from '../../auth/ProtectedRoute';

// Use real router
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return actual;
});

// We'll control authStore via a mutable object
const mockAuthState = {
  isAuthenticated: false,
  isLoading: true,
  login: vi.fn(),
};

vi.mock('../../store/authStore.ts', () => ({
  useAuthStore: (selector: (s: typeof mockAuthState) => unknown) => selector(mockAuthState),
}));

function renderProtectedRoute() {
  return render(
    <MemoryRouter initialEntries={['/']}>
      <Routes>
        <Route element={<ProtectedRoute />}>
          <Route path="/" element={<div>Protected content</div>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

describe('ProtectedRoute', () => {
  beforeEach(() => {
    mockAuthState.isAuthenticated = false;
    mockAuthState.isLoading = true;
    mockAuthState.login.mockClear();
  });

  it('renders spinner when loading', () => {
    mockAuthState.isLoading = true;
    mockAuthState.isAuthenticated = false;
    const { container } = renderProtectedRoute();
    const svg = container.querySelector('svg');
    expect(svg).toBeInTheDocument();
  });

  it('renders redirect text when not authenticated and not loading', () => {
    mockAuthState.isLoading = false;
    mockAuthState.isAuthenticated = false;
    renderProtectedRoute();
    expect(screen.getByText(/Reindirizzamento al login/)).toBeInTheDocument();
  });

  it('calls login when not authenticated and not loading', () => {
    mockAuthState.isLoading = false;
    mockAuthState.isAuthenticated = false;
    renderProtectedRoute();
    expect(mockAuthState.login).toHaveBeenCalled();
  });

  it('renders children when authenticated', () => {
    mockAuthState.isLoading = false;
    mockAuthState.isAuthenticated = true;
    renderProtectedRoute();
    expect(screen.getByText('Protected content')).toBeInTheDocument();
  });

  it('does not call login when authenticated', () => {
    mockAuthState.isLoading = false;
    mockAuthState.isAuthenticated = true;
    renderProtectedRoute();
    expect(mockAuthState.login).not.toHaveBeenCalled();
  });
});
