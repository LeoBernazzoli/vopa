import { test, expect } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';
import { BasePage } from '../pages/BasePage';

test.describe('Search', () => {
  test.beforeEach(async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    await authenticatedPage.goto('/documents');
    await expect(new BasePage(authenticatedPage).heading('Libreria Documenti')).toBeVisible();
  });

  test('the keyboard shortcut opens search with the input focused', async ({ authenticatedPage: page }) => {
    const layout = new BasePage(page);
    await page.keyboard.press('ControlOrMeta+k');

    await expect(layout.searchDialog).toBeVisible();
    await expect(layout.searchInput).toBeFocused();

    await page.keyboard.press('Escape');
    await expect(layout.searchDialog).toBeHidden();
  });

  test('shows documents and materials that match the query', async ({ authenticatedPage: page }) => {
    const layout = new BasePage(page);
    await layout.searchButton.click();

    const searchRequest = page.waitForRequest((request) => request.url().includes('/api/v1/search'));
    await layout.searchInput.fill('haccp');

    expect(new URL((await searchRequest).url()).searchParams.get('q')).toBe('haccp');
    const results = layout.searchDialog.getByRole('listbox', { name: 'Risultati ricerca' });
    await expect(results).toContainText('manuale_haccp_aziendale.pdf');
    await expect(results).toContainText('Corso HACCP per addetti di cucina');
  });
});
