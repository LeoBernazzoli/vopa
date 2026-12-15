import { test, expect } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';
import { BasePage } from '../pages/BasePage';

test.describe('Navigation', () => {
  test.beforeEach(async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
  });

  test('the sidebar reaches every section', async ({ authenticatedPage: page }) => {
    const layout = new BasePage(page);
    await page.goto('/');

    await layout.sidebarItem('Documenti').click();
    await expect(page).toHaveURL(/\/documents$/);
    await expect(layout.heading('Libreria Documenti')).toBeVisible();

    await layout.sidebarItem('Materiali').click();
    await expect(page).toHaveURL(/\/materials$/);
    await expect(layout.heading('Materiali')).toBeVisible();

    await layout.sidebarItem('Impostazioni').click();
    await expect(page).toHaveURL(/\/settings$/);
    await expect(layout.heading('Impostazioni')).toBeVisible();

    await layout.sidebarItem('Dashboard').click();
    await expect(page).toHaveURL(/\/$/);
  });

  test('marks the current section in the sidebar', async ({ authenticatedPage: page }) => {
    const layout = new BasePage(page);
    await page.goto('/materials');

    await expect(layout.sidebarItem('Materiali')).toHaveAttribute('aria-current', 'page');
    await expect(layout.sidebarItem('Documenti')).not.toHaveAttribute('aria-current', 'page');
  });

  test('browser history moves between sections', async ({ authenticatedPage: page }) => {
    const layout = new BasePage(page);
    await page.goto('/documents');
    await expect(layout.heading('Libreria Documenti')).toBeVisible();
    await layout.sidebarItem('Materiali').click();
    await expect(layout.heading('Materiali')).toBeVisible();

    await page.goBack();
    await expect(page).toHaveURL(/\/documents$/);
    await page.goForward();
    await expect(page).toHaveURL(/\/materials$/);
  });

  test('the skip link moves focus to the main content', async ({ authenticatedPage: page }) => {
    const layout = new BasePage(page);
    await page.goto('/documents');
    await expect(layout.heading('Libreria Documenti')).toBeVisible();

    await page.keyboard.press('Tab');
    await expect(layout.skipToContentLink).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(layout.mainContent).toBeFocused();
  });
});
