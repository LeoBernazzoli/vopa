import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { AppLayout } from '../../layouts/AppLayout';

// Need real router for this test
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return actual;
});

// Mock uiStore
vi.mock('../../store/uiStore.ts', () => ({
  useUIStore: (selector: (s: { searchOpen: boolean; setSearchOpen: (v: boolean) => void }) => unknown) =>
    selector({ searchOpen: false, setSearchOpen: vi.fn() }),
}));

function renderAppLayout(path = '/') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route element={<AppLayout />}>
          <Route path="/" element={<div>Dashboard Content</div>} />
          <Route path="/documents" element={<div>Documents Content</div>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

describe('AppLayout', () => {
  it('renders without crashing', () => {
    renderAppLayout();
    expect(screen.getByText('Dashboard Content')).toBeInTheDocument();
  });

  it('renders the sidebar navigation', () => {
    renderAppLayout();
    expect(screen.getByRole('navigation', { name: 'Navigazione principale' })).toBeInTheDocument();
  });

  it('renders the topbar with search on inner pages', () => {
    renderAppLayout('/documents');
    expect(screen.getByLabelText('Cerca (Cmd+K)')).toBeInTheDocument();
  });

  it('hides the topbar on the dashboard home', () => {
    renderAppLayout();
    expect(screen.queryByLabelText('Cerca (Cmd+K)')).not.toBeInTheDocument();
  });

  it('renders the skip-to-content link', () => {
    renderAppLayout();
    expect(screen.getByText('Vai al contenuto principale')).toBeInTheDocument();
  });

  it('renders main content area with id', () => {
    renderAppLayout();
    expect(document.getElementById('main-content')).toBeInTheDocument();
  });

  it('renders all nav items (Dashboard, Documenti, Materiali, Impostazioni)', () => {
    renderAppLayout();
    expect(screen.getByLabelText('Dashboard')).toBeInTheDocument();
    expect(screen.getByLabelText('Documenti')).toBeInTheDocument();
    expect(screen.getByLabelText('Materiali')).toBeInTheDocument();
    expect(screen.getByLabelText('Impostazioni')).toBeInTheDocument();
  });
});
