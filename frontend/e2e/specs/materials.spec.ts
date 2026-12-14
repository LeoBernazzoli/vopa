import { test, expect } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';

test.describe('Materials', () => {
  test.beforeEach(async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    await authenticatedPage.goto('/materials');
  });

  test('collects the materials of every project', async ({ authenticatedPage: page }) => {
    await expect(page.getByText('2 materiali · 1 pronti')).toBeVisible();
    await expect(page.getByRole('heading', { level: 3 })).toHaveText([
      'Corso HACCP per addetti di cucina',
      'Quiz ricevimento merci',
    ]);
  });

  test('filters by type', async ({ authenticatedPage: page }) => {
    await page.getByRole('button', { name: 'Quiz', exact: true }).click();
    await expect(page.getByRole('heading', { level: 3 })).toHaveText(['Quiz ricevimento merci']);
  });

  test('opens the project of a material', async ({ authenticatedPage: page }) => {
    await page.getByRole('heading', { name: 'Corso HACCP per addetti di cucina' }).click();
    await expect(page).toHaveURL(/\/project\/proj-haccp$/);
  });
});
