import { test, expect, mockOidcProvider } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';

test.describe('Authentication', () => {
  test('sends unauthenticated visitors to the identity provider', async ({ page }) => {
    await mockOidcProvider(page);
    await mockApiRoutes(page);

    const authorizeRequest = page.waitForRequest('**/oauth/v2/authorize**');
    await page.goto('/documents');

    const authorizeUrl = new URL((await authorizeRequest).url());
    expect(authorizeUrl.origin).toBe('https://auth.vopa.io');
    expect(authorizeUrl.searchParams.get('client_id')).toBe('e2e-test-client');
    expect(authorizeUrl.searchParams.get('response_type')).toBe('code');
    expect(authorizeUrl.searchParams.get('code_challenge_method')).toBe('S256');
  });

  test('lets an authenticated user into the app', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    await authenticatedPage.goto('/');

    await expect(authenticatedPage.getByRole('heading', { level: 1, name: /Test\./ })).toBeVisible();
    await expect(authenticatedPage.getByRole('navigation', { name: 'Navigazione principale' })).toBeVisible();
  });
});
