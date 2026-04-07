import { test as baseTest, expect } from '@playwright/test';
import { test } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';

baseTest.describe('Authentication — Unauthenticated', () => {
  baseTest('shows redirect message when not authenticated', async ({ page }) => {
    // No mock auth — ProtectedRoute should trigger login redirect
    await page.goto('/');
    // ProtectedRoute renders "Reindirizzamento al login..." when !isAuthenticated && !isLoading
    await expect(page.getByText('Reindirizzamento al login...')).toBeVisible();
  });

  baseTest('callback page renders without crashing', async ({ page }) => {
    // /callback is outside ProtectedRoute — it should render the CallbackPage spinner
    await page.goto('/callback');
    // CallbackPage always renders a spinner (loading state)
    await expect(page.locator('.animate-spin')).toBeVisible();
  });
});

test.describe('Authentication — Authenticated', () => {
  test('authenticated user can access dashboard', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    await authenticatedPage.goto('/');
    await authenticatedPage.waitForLoadState('networkidle');
    // Should NOT see the redirect message
    await expect(authenticatedPage.getByText('Reindirizzamento al login...')).not.toBeVisible();
    // Should see the main content area (AppLayout renders #main-content)
    await expect(authenticatedPage.locator('#main-content')).toBeVisible();
  });

  test('authenticated user can access all protected routes', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);

    const routes = ['/', '/documents', '/materials', '/settings'];
    for (const route of routes) {
      await authenticatedPage.goto(route);
      await authenticatedPage.waitForLoadState('networkidle');
      // Should never see the redirect text on any protected route
      await expect(authenticatedPage.getByText('Reindirizzamento al login...')).not.toBeVisible();
      // AppLayout should be rendered
      await expect(authenticatedPage.locator('#main-content')).toBeVisible();
    }
  });

  test('authenticated user sees sidebar navigation', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    await authenticatedPage.goto('/');
    await authenticatedPage.waitForLoadState('networkidle');
    // Sidebar nav should be visible
    await expect(
      authenticatedPage.getByRole('navigation', { name: 'Navigazione principale' }),
    ).toBeVisible();
  });
});
