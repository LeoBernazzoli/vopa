import { render, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ProjectPage } from '../../pages/ProjectPage';

const { navigateMock, localRuntimeState, paramsState } = vi.hoisted(() => ({
  navigateMock: vi.fn(),
  localRuntimeState: { enabled: false },
  paramsState: { params: {} as Record<string, string | undefined> },
}));

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return {
    ...actual,
    useParams: () => paramsState.params,
    useSearchParams: () => [new URLSearchParams()],
    useNavigate: () => navigateMock,
  };
});

vi.mock('../../runtime/publicRuntime.ts', () => ({
  isLocalPublicRuntimeEnabled: () => localRuntimeState.enabled,
}));

vi.mock('../../api/dev.ts', () => ({
  getLocalPublicRuntimeBootstrap: vi.fn().mockResolvedValue({
    project: { id: 'dev-project-001' },
    configuration_session: { id: 'dev-session-001' },
  }),
}));

vi.mock('../../api/projects.ts', () => ({
  getProject: vi.fn(),
  getProjectDocuments: vi.fn(),
  getProjectChatSessions: vi.fn(),
  createChatSession: vi.fn(),
  updateProject: vi.fn(),
}));

vi.mock('../../api/client.ts', () => ({
  apiClient: {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
  },
  getValidAccessToken: vi.fn().mockResolvedValue(''),
}));

describe('ProjectPage bootstrap', () => {
  beforeEach(() => {
    localRuntimeState.enabled = false;
    paramsState.params = {};
    navigateMock.mockReset();
  });

  it('redirects to the bootstrapped project when local public runtime has no project id', async () => {
    localRuntimeState.enabled = true;

    render(<ProjectPage />);

    await waitFor(() => {
      expect(navigateMock).toHaveBeenCalledWith('/project/dev-project-001', { replace: true });
    });
  });
});
