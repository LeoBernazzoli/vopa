import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { Sidebar } from '../../components/navigation/Sidebar';

// We need to un-mock useNavigate and useLocation for this test since we use MemoryRouter
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return actual;
});

const NAV_ITEMS = [
  { path: '/', label: 'Dashboard', icon: <span>D</span> },
  { path: '/documents', label: 'Documenti', icon: <span>F</span> },
  { path: '/materials', label: 'Materiali', icon: <span>M</span> },
];

function renderSidebar(initialPath = '/') {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <Sidebar items={NAV_ITEMS} />
    </MemoryRouter>,
  );
}

describe('Sidebar', () => {
  it('renders all nav items', () => {
    renderSidebar();
    expect(screen.getByLabelText('Dashboard')).toBeInTheDocument();
    expect(screen.getByLabelText('Documenti')).toBeInTheDocument();
    expect(screen.getByLabelText('Materiali')).toBeInTheDocument();
  });

  it('renders the VOPA Home logo button', () => {
    renderSidebar();
    expect(screen.getByLabelText('VOPA Home')).toBeInTheDocument();
  });

  it('has navigation landmark', () => {
    renderSidebar();
    expect(screen.getByRole('navigation', { name: 'Navigazione principale' })).toBeInTheDocument();
  });

  it('marks active item with aria-current', () => {
    renderSidebar('/');
    expect(screen.getByLabelText('Dashboard')).toHaveAttribute('aria-current', 'page');
    expect(screen.getByLabelText('Documenti')).not.toHaveAttribute('aria-current');
  });

  it('renders footer when provided', () => {
    render(
      <MemoryRouter>
        <Sidebar items={NAV_ITEMS} footer={<div data-testid="footer">Footer</div>} />
      </MemoryRouter>,
    );
    expect(screen.getByTestId('footer')).toBeInTheDocument();
  });

  it('navigates on item click', async () => {
    const user = userEvent.setup();
    renderSidebar('/');
    await user.click(screen.getByLabelText('Documenti'));
    // After clicking Documenti, it should now be the active page
    expect(screen.getByLabelText('Documenti')).toHaveAttribute('aria-current', 'page');
  });
});
