import { render, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ConfigChatPage } from '../../pages/ConfigChatPage';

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

vi.mock('../../api/client.ts', () => ({
  apiClient: {
    get: vi.fn(),
    post: vi.fn(),
  },
}));

vi.mock('../../store/authStore.ts', () => ({
  useAuthStore: vi.fn((selector) => selector({ accessToken: null })),
}));

describe('ConfigChatPage bootstrap', () => {
  beforeEach(() => {
    localRuntimeState.enabled = false;
    paramsState.params = {};
    navigateMock.mockReset();
    Element.prototype.scrollIntoView = vi.fn();
  });

  it('redirects to the bootstrapped project chat when local public runtime has no route context', async () => {
    localRuntimeState.enabled = true;

    render(<ConfigChatPage />);

    await waitFor(() => {
      expect(navigateMock).toHaveBeenCalledWith('/project/dev-project-001/chat/dev-session-001', {
        replace: true,
      });
    });
  });
});
