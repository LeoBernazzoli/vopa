import '@testing-library/jest-dom';
import { afterEach, vi } from 'vitest';

/* ── Mock oidc-client-ts ── */
vi.mock('oidc-client-ts', () => {
  class MockUserManager {
    getUser = vi.fn().mockResolvedValue(null);
    signinRedirect = vi.fn().mockResolvedValue(undefined);
    signinRedirectCallback = vi.fn().mockResolvedValue({
      profile: { sub: 'test-user', email: 'test@test.com', name: 'Test User' },
      access_token: 'mock-token',
      expired: false,
    });
    signinSilent = vi.fn().mockResolvedValue(null);
    signoutRedirect = vi.fn().mockResolvedValue(undefined);
    events = {
      addAccessTokenExpired: vi.fn(),
      addUserLoaded: vi.fn(),
      removeAccessTokenExpired: vi.fn(),
      removeUserLoaded: vi.fn(),
    };
  }

  class MockWebStorageStateStore {}

  return {
    UserManager: MockUserManager,
    WebStorageStateStore: MockWebStorageStateStore,
  };
});

/* ── Mock react-router-dom (partial) ── */
const mockNavigate = vi.fn();
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return {
    ...actual,
    useNavigate: () => mockNavigate,
    useParams: () => ({ id: 'test-id' }),
    useLocation: () => ({ pathname: '/', search: '', hash: '', state: null, key: 'default' }),
  };
});

/* ── Mock window.matchMedia ── */
Object.defineProperty(window, 'matchMedia', {
  writable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

/* ── Mock IntersectionObserver ── */
class MockIntersectionObserver {
  readonly root: Element | null = null;
  readonly rootMargin: string = '';
  readonly thresholds: ReadonlyArray<number> = [];
  observe = vi.fn();
  unobserve = vi.fn();
  disconnect = vi.fn();
  takeRecords = vi.fn().mockReturnValue([]);
}

Object.defineProperty(window, 'IntersectionObserver', {
  writable: true,
  value: MockIntersectionObserver,
});

/* ── Mock navigator.platform ── */
Object.defineProperty(navigator, 'platform', {
  value: 'MacIntel',
  writable: true,
});

/* ── Mock localStorage ── */
const localStorageMock = (() => {
  let store: Record<string, string> = {};
  return {
    getItem: (key: string) => store[key] ?? null,
    setItem: (key: string, value: string) => { store[key] = value; },
    removeItem: (key: string) => { delete store[key]; },
    clear: () => { store = {}; },
    get length() { return Object.keys(store).length; },
    key: (index: number) => Object.keys(store)[index] ?? null,
  };
})();

Object.defineProperty(window, 'localStorage', {
  value: localStorageMock,
});

/* ── Mock requestAnimationFrame ── */
vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) => {
  cb(0);
  return 0;
});

/* ── Reset mocks between tests ── */
afterEach(() => {
  vi.clearAllMocks();
  localStorageMock.clear();
});
