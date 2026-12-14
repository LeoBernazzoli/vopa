import { test as base, type Page } from '@playwright/test';
import userData from './user.json' with { type: 'json' };

/**
 * OIDC storage key used by oidc-client-ts.
 * Format: oidc.user:{authority}:{client_id}
 *
 * In oidcConfig.ts the app reads from VITE_ZITADEL_AUTHORITY and
 * VITE_ZITADEL_CLIENT_ID. For E2E we use fixed test values so the
 * key is deterministic regardless of the real env vars.
 */
const OIDC_AUTHORITY = 'https://auth.vopa.io';
const OIDC_CLIENT_ID = 'e2e-test-client';
const OIDC_STORAGE_KEY = `oidc.user:${OIDC_AUTHORITY}:${OIDC_CLIENT_ID}`;

const mockOidcUser = {
  id_token: 'mock-id-token-e2e',
  session_state: null,
  access_token: 'mock-access-token-e2e-testing',
  refresh_token: 'mock-refresh-token-e2e',
  token_type: 'Bearer',
  scope: 'openid profile email offline_access',
  expires_at: Math.floor(Date.now() / 1000) + 3600 * 24, // 24 h from now
  profile: {
    sub: userData.sub,
    email: userData.email,
    given_name: userData.given_name,
    family_name: userData.family_name,
    name: userData.name,
    picture: userData.picture,
    'urn:zitadel:iam:org:id': userData['urn:zitadel:iam:org:id'],
    'urn:zitadel:iam:org:name': userData['urn:zitadel:iam:org:name'],
  },
};

/**
 * Intercept the Zitadel endpoints the app talks to, including the login
 * page, so no request leaves the test browser.
 */
export async function mockOidcProvider(page: Page) {
  // ── Intercept OIDC discovery ──────────────────────────────────
  await page.route('**/.well-known/openid-configuration', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        issuer: OIDC_AUTHORITY,
        authorization_endpoint: `${OIDC_AUTHORITY}/oauth/v2/authorize`,
        token_endpoint: `${OIDC_AUTHORITY}/oauth/v2/token`,
        userinfo_endpoint: `${OIDC_AUTHORITY}/oidc/v1/userinfo`,
        jwks_uri: `${OIDC_AUTHORITY}/.well-known/jwks.json`,
        end_session_endpoint: `${OIDC_AUTHORITY}/oidc/v1/end_session`,
        revocation_endpoint: `${OIDC_AUTHORITY}/oauth/v2/revoke`,
        response_types_supported: ['code'],
        grant_types_supported: ['authorization_code', 'refresh_token'],
        subject_types_supported: ['public'],
        id_token_signing_alg_values_supported: ['RS256'],
        scopes_supported: ['openid', 'profile', 'email', 'offline_access'],
      }),
    }),
  );

  // ── Intercept token endpoint ──────────────────────────────────
  await page.route('**/oauth/v2/token', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        access_token: mockOidcUser.access_token,
        token_type: 'Bearer',
        expires_in: 86400,
        refresh_token: mockOidcUser.refresh_token,
        scope: mockOidcUser.scope,
        id_token: mockOidcUser.id_token,
      }),
    }),
  );

  // ── Intercept userinfo endpoint ───────────────────────────────
  await page.route('**/oidc/v1/userinfo', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(mockOidcUser.profile),
    }),
  );

  // ── Intercept JWKS endpoint ───────────────────────────────────
  await page.route('**/.well-known/jwks.json', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ keys: [] }),
    }),
  );

  // ── Intercept silent-renew iframe ─────────────────────────────
  await page.route('**/silent-renew.html', (route) =>
    route.fulfill({ status: 200, contentType: 'text/html', body: '<html></html>' }),
  );

  // ── Intercept the hosted login page ───────────────────────────
  await page.route('**/oauth/v2/authorize**', (route) =>
    route.fulfill({ status: 200, contentType: 'text/html', body: '<html><body>Login</body></html>' }),
  );
}

/**
 * Inject mock OIDC state into sessionStorage so the app believes the user
 * is authenticated.
 */
export async function loginAsMockUser(page: Page) {
  await mockOidcProvider(page);

  // ── Inject OIDC user into sessionStorage before page loads ────
  await page.addInitScript(
    ({ key, user }) => {
      window.sessionStorage.setItem(key, JSON.stringify(user));
    },
    { key: OIDC_STORAGE_KEY, user: mockOidcUser },
  );
}

// ── Playwright fixture that provides an authenticated page ──────
export const test = base.extend<{ authenticatedPage: Page }>({
  authenticatedPage: async ({ page }, use) => {
    await loginAsMockUser(page);
    await use(page);
  },
});

export { expect } from '@playwright/test';
