import { render, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { DashboardPage } from '../../pages/DashboardPage';

const { navigateMock, localRuntimeState } = vi.hoisted(() => ({
  navigateMock: vi.fn(),
  localRuntimeState: { enabled: false },
}));

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return {
    ...actual,
    useNavigate: () => navigateMock,
  };
});

vi.mock('../../runtime/publicRuntime.ts', () => ({
  isLocalPublicRuntimeEnabled: () => localRuntimeState.enabled,
}));

vi.mock('../../api/dev.ts', () => ({
  getLocalPublicRuntimeBootstrap: vi.fn().mockResolvedValue({
    project: { id: 'dev-project-001', title: 'VOPA Public Demo' },
    configuration_session: { id: 'dev-session-001' },
  }),
}));

vi.mock('../../api/projects.ts', () => ({
  listProjects: vi.fn().mockResolvedValue([]),
  createProject: vi.fn(),
}));

vi.mock('../../api/client.ts', () => ({
  apiClient: {
    get: vi.fn().mockResolvedValue({ data: [] }),
  },
}));

vi.mock('../../store/uiStore.ts', () => ({
  useUIStore: (selector: (s: { setSearchOpen: (open: boolean) => void }) => unknown) =>
    selector({ setSearchOpen: vi.fn() }),
}));

vi.mock('../../store/authStore.ts', () => ({
  useAuthStore: (selector: (s: { user: { name: string } | null }) => unknown) =>
    selector({ user: { name: 'Local' } }),
}));

describe('DashboardPage local public runtime bootstrap', () => {
  beforeEach(() => {
    localRuntimeState.enabled = false;
    navigateMock.mockReset();
  });

  it('redirects to the bootstrapped dev project in local public runtime', async () => {
    localRuntimeState.enabled = true;

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(navigateMock).toHaveBeenCalledWith('/project/dev-project-001');
    });
  });
});
