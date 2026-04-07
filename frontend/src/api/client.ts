import axios from 'axios';
import { getApiBaseUrl } from './base.ts';
import { useAuthStore } from '../store/authStore.ts';
import { userManager } from '../auth/oidcConfig.ts';
import { isLocalPublicRuntimeEnabled } from '../runtime/publicRuntime.ts';

const API_BASE_URL = getApiBaseUrl();

export const apiClient = axios.create({
  baseURL: `${API_BASE_URL}/api/v1`,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request interceptor — attach Bearer token
apiClient.interceptors.request.use(
  async (config) => {
    if (isLocalPublicRuntimeEnabled()) {
      return config;
    }
    let token = useAuthStore.getState().accessToken;
    if (!token) {
      // Token not in store yet — try reading from oidc-client-ts cache
      const cachedUser = await userManager.getUser();
      if (cachedUser && !cachedUser.expired) {
        useAuthStore.getState().setFromOidcUser(cachedUser);
        token = cachedUser.access_token;
      }
    }
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error),
);

// Response interceptor — 401 → silent refresh → retry
apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;

    if (isLocalPublicRuntimeEnabled()) {
      return Promise.reject(error);
    }

    if (error.response?.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true;

      try {
        const user = await userManager.signinSilent();
        if (user) {
          useAuthStore.getState().setFromOidcUser(user);
          originalRequest.headers.Authorization = `Bearer ${user.access_token}`;
          return apiClient(originalRequest);
        }
      } catch {
        // Silent refresh failed — redirect to login
        useAuthStore.setState({
          isAuthenticated: false,
          accessToken: null,
          user: null,
        });
      }
    }

    return Promise.reject(error);
  },
);

/**
 * Get a valid access token, refreshing silently if needed.
 * Use this for raw fetch() calls that bypass apiClient (e.g. SSE streams).
 */
export async function getValidAccessToken(): Promise<string> {
  if (isLocalPublicRuntimeEnabled()) {
    return '';
  }

  // 1. Check zustand store
  const storeToken = useAuthStore.getState().accessToken;
  if (storeToken) return storeToken;

  // 2. Check if oidc-client-ts has a cached user (sessionStorage)
  const cachedUser = await userManager.getUser();
  if (cachedUser && !cachedUser.expired) {
    useAuthStore.getState().setFromOidcUser(cachedUser);
    return cachedUser.access_token;
  }

  // 3. Try silent refresh via iframe
  try {
    const refreshed = await userManager.signinSilent();
    if (refreshed) {
      useAuthStore.getState().setFromOidcUser(refreshed);
      return refreshed.access_token;
    }
  } catch {
    // silent refresh failed
  }

  throw new Error('No valid access token — user must re-authenticate');
}

export default apiClient;
