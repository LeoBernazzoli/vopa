import { create } from 'zustand';
import type { User } from 'oidc-client-ts';
import { userManager } from '../auth/oidcConfig.ts';
import { isLocalPublicRuntimeEnabled } from '../runtime/publicRuntime.ts';

interface UserInfo {
  id: string;
  email: string;
  name: string;
  surname: string;
  company?: string;
  avatarUrl?: string;
  orgId?: string;
  role: string;
}

interface AuthState {
  user: UserInfo | null;
  accessToken: string | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  error: string | null;

  initialize: () => Promise<void>;
  login: () => Promise<void>;
  logout: () => Promise<void>;
  handleCallback: () => Promise<void>;
  setFromOidcUser: (oidcUser: User) => void;
}

function extractUserInfo(oidcUser: User): UserInfo {
  const profile = oidcUser.profile;
  return {
    id: profile.sub,
    email: (profile.email as string) ?? '',
    name: (profile.given_name as string) ?? (profile.name as string) ?? '',
    surname: (profile.family_name as string) ?? '',
    company: profile['urn:zitadel:iam:org:name'] as string | undefined,
    avatarUrl: profile.picture as string | undefined,
    orgId: profile['urn:zitadel:iam:org:id'] as string | undefined,
    role: 'user',
  };
}

function createLocalPublicRuntimeUser(): UserInfo {
  return {
    id: 'local-public-runtime',
    email: '',
    name: 'Local',
    surname: 'Runtime',
    company: undefined,
    avatarUrl: undefined,
    orgId: undefined,
    role: 'user',
  };
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  accessToken: null,
  isAuthenticated: false,
  isLoading: true,
  error: null,

  initialize: async () => {
    set({ isLoading: true, error: null });
    if (isLocalPublicRuntimeEnabled()) {
      set({
        user: createLocalPublicRuntimeUser(),
        accessToken: null,
        isAuthenticated: true,
        isLoading: false,
      });
      return;
    }
    try {
      const oidcUser = await userManager.getUser();
      if (oidcUser && !oidcUser.expired) {
        set({
          user: extractUserInfo(oidcUser),
          accessToken: oidcUser.access_token,
          isAuthenticated: true,
          isLoading: false,
        });
      } else {
        // Try silent renew
        try {
          const renewed = await userManager.signinSilent();
          if (renewed) {
            set({
              user: extractUserInfo(renewed),
              accessToken: renewed.access_token,
              isAuthenticated: true,
              isLoading: false,
            });
            return;
          }
        } catch {
          // Silent renew failed — user needs to log in
        }
        set({ isLoading: false, isAuthenticated: false });
      }
    } catch {
      set({ isLoading: false, isAuthenticated: false, error: 'Failed to initialize auth' });
    }
  },

  login: async () => {
    if (isLocalPublicRuntimeEnabled()) {
      set({
        user: createLocalPublicRuntimeUser(),
        accessToken: null,
        isAuthenticated: true,
        isLoading: false,
        error: null,
      });
      return;
    }
    await userManager.signinRedirect();
  },

  logout: async () => {
    if (isLocalPublicRuntimeEnabled()) {
      set({ user: null, accessToken: null, isAuthenticated: false, isLoading: false });
      return;
    }
    await userManager.signoutRedirect();
    set({ user: null, accessToken: null, isAuthenticated: false });
  },

  handleCallback: async () => {
    set({ isLoading: true });
    if (isLocalPublicRuntimeEnabled()) {
      set({
        user: createLocalPublicRuntimeUser(),
        accessToken: null,
        isAuthenticated: true,
        isLoading: false,
        error: null,
      });
      return;
    }
    try {
      const oidcUser = await userManager.signinRedirectCallback();
      set({
        user: extractUserInfo(oidcUser),
        accessToken: oidcUser.access_token,
        isAuthenticated: true,
        isLoading: false,
      });
    } catch {
      set({ isLoading: false, error: 'Login callback failed' });
    }
  },

  setFromOidcUser: (oidcUser: User) => {
    set({
      user: extractUserInfo(oidcUser),
      accessToken: oidcUser.access_token,
      isAuthenticated: true,
    });
  },
}));

// Listen for token renewal events
userManager.events.addAccessTokenExpired(() => {
  if (isLocalPublicRuntimeEnabled()) {
    return;
  }
  void userManager.signinSilent().then((user) => {
    if (user) {
      useAuthStore.getState().setFromOidcUser(user);
    }
  }).catch(() => {
    useAuthStore.setState({ isAuthenticated: false, accessToken: null, user: null });
  });
});

userManager.events.addUserLoaded((user) => {
  if (isLocalPublicRuntimeEnabled()) {
    return;
  }
  useAuthStore.getState().setFromOidcUser(user);
});
