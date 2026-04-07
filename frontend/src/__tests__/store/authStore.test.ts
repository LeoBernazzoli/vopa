import { beforeEach, describe, expect, it, vi } from 'vitest';

const { mockUserManager, localRuntimeState } = vi.hoisted(() => ({
  mockUserManager: {
    getUser: vi.fn(),
    signinSilent: vi.fn(),
    signinRedirect: vi.fn(),
    signoutRedirect: vi.fn(),
    signinRedirectCallback: vi.fn(),
    events: {
      addAccessTokenExpired: vi.fn(),
      addUserLoaded: vi.fn(),
    },
  },
  localRuntimeState: {
    enabled: false,
  },
}));

vi.mock('../../auth/oidcConfig.ts', () => ({
  userManager: mockUserManager,
}));

vi.mock('../../runtime/publicRuntime.ts', () => ({
  isLocalPublicRuntimeEnabled: () => localRuntimeState.enabled,
}));

import { useAuthStore } from '../../store/authStore';

describe('authStore', () => {
  beforeEach(() => {
    localRuntimeState.enabled = false;
    vi.clearAllMocks();
    useAuthStore.setState({
      user: null,
      accessToken: null,
      isAuthenticated: false,
      isLoading: true,
      error: null,
    });
  });

  it('has correct initial state', () => {
    const state = useAuthStore.getState();
    expect(state.user).toBeNull();
    expect(state.accessToken).toBeNull();
    expect(state.isAuthenticated).toBe(false);
    expect(state.isLoading).toBe(true);
    expect(state.error).toBeNull();
  });

  it('initialize sets isLoading to false when no user', async () => {
    mockUserManager.getUser.mockResolvedValue(null);
    mockUserManager.signinSilent.mockRejectedValue(new Error('no session'));

    await useAuthStore.getState().initialize();
    const state = useAuthStore.getState();
    expect(state.isLoading).toBe(false);
    expect(state.isAuthenticated).toBe(false);
  });

  it('initialize skips oidc and authenticates local public runtime', async () => {
    localRuntimeState.enabled = true;

    await useAuthStore.getState().initialize();

    const state = useAuthStore.getState();
    expect(mockUserManager.getUser).not.toHaveBeenCalled();
    expect(mockUserManager.signinSilent).not.toHaveBeenCalled();
    expect(state.isLoading).toBe(false);
    expect(state.isAuthenticated).toBe(true);
    expect(state.accessToken).toBeNull();
    expect(state.user).toEqual({
      id: 'local-public-runtime',
      email: '',
      name: 'Local',
      surname: 'Runtime',
      company: undefined,
      avatarUrl: undefined,
      orgId: undefined,
      role: 'user',
    });
  });

  it('setFromOidcUser sets user and token', () => {
    const mockOidcUser = {
      profile: {
        sub: 'user-123',
        email: 'test@example.com',
        given_name: 'Test',
        family_name: 'User',
        name: 'Test User',
      },
      access_token: 'mock-access-token',
      expired: false,
    };

    useAuthStore.getState().setFromOidcUser(mockOidcUser as never);
    const state = useAuthStore.getState();

    expect(state.isAuthenticated).toBe(true);
    expect(state.accessToken).toBe('mock-access-token');
    expect(state.user).toEqual({
      id: 'user-123',
      email: 'test@example.com',
      name: 'Test',
      surname: 'User',
      company: undefined,
      avatarUrl: undefined,
      orgId: undefined,
      role: 'user',
    });
  });

  it('logout resets state', async () => {
    useAuthStore.setState({
      user: { id: '1', email: 'a@b.com', name: 'A', surname: 'B', role: 'user' },
      accessToken: 'token',
      isAuthenticated: true,
      isLoading: false,
      error: null,
    });

    await useAuthStore.getState().logout();
    const state = useAuthStore.getState();
    expect(state.isAuthenticated).toBe(false);
    expect(state.user).toBeNull();
    expect(state.accessToken).toBeNull();
  });
});
