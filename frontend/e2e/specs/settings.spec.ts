import { test, expect } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';

test.describe('Settings', () => {
  test('shows the profile from the identity provider, read-only', async ({ authenticatedPage: page }) => {
    await mockApiRoutes(page);
    await page.goto('/settings');

    await expect(page.getByRole('heading', { level: 1, name: 'Impostazioni' })).toBeVisible();
    for (const [label, value] of [
      ['Nome', 'Test'],
      ['Cognome', 'User'],
      ['Email', 'test@vopa.io'],
      ['Azienda', 'Test Organization'],
    ]) {
      const field = page.getByLabel(label, { exact: true });
      await expect(field).toHaveValue(value);
      await expect(field).not.toBeEditable();
    }
  });
});
