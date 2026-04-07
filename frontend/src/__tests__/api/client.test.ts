import { beforeEach, describe, expect, it, vi } from 'vitest';

const { mockUserManager, localRuntimeState } = vi.hoisted(() => ({
  mockUserManager: {
    getUser: vi.fn(),
    signinSilent: vi.fn(),
  },
  localRuntimeState: {
    enabled: false,
  },
}));

vi.mock('../../auth/oidcConfig.ts', () => ({
  userManager: {
    ...mockUserManager,
    signinRedirect: vi.fn(),
    signoutRedirect: vi.fn(),
    signinRedirectCallback: vi.fn(),
    events: {
      addAccessTokenExpired: vi.fn(),
      addUserLoaded: vi.fn(),
    },
  },
}));

vi.mock('../../runtime/publicRuntime.ts', () => ({
  isLocalPublicRuntimeEnabled: () => localRuntimeState.enabled,
}));

vi.mock('../../store/authStore.ts', () => ({
  useAuthStore: {
    getState: () => ({
      accessToken: null,
      setFromOidcUser: vi.fn(),
    }),
    setState: vi.fn(),
  },
}));

describe('api client auth helpers', () => {
  beforeEach(() => {
    localRuntimeState.enabled = false;
    vi.clearAllMocks();
  });

  it('getValidAccessToken returns empty token in local public runtime', async () => {
    localRuntimeState.enabled = true;
    const { getValidAccessToken } = await import('../../api/client.ts');

    await expect(getValidAccessToken()).resolves.toBe('');
    expect(mockUserManager.getUser).not.toHaveBeenCalled();
    expect(mockUserManager.signinSilent).not.toHaveBeenCalled();
  });
});
