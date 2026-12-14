import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';

const cardTitles = (page: Page) => page.getByRole('heading', { level: 3 });

test.describe('Documents', () => {
  test.beforeEach(async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    await authenticatedPage.goto('/documents');
  });

  test('lists the library, newest first', async ({ authenticatedPage: page }) => {
    await expect(page.getByText('3 documenti · 2 pronti')).toBeVisible();
    await expect(cardTitles(page)).toHaveText([
      'ricevimento_merci.docx',
      'procedure_pulizia_sanificazione.pdf',
      'manuale_haccp_aziendale.pdf',
    ]);
  });

  test('sorts by name', async ({ authenticatedPage: page }) => {
    await page.getByRole('button', { name: 'Nome', exact: true }).click();
    await expect(cardTitles(page)).toHaveText([
      'manuale_haccp_aziendale.pdf',
      'procedure_pulizia_sanificazione.pdf',
      'ricevimento_merci.docx',
    ]);
  });

  test('filters by status and by format', async ({ authenticatedPage: page }) => {
    const processing = page.getByRole('button', { name: 'Elaborazione', exact: true });
    await processing.click();
    await expect(processing).toHaveAttribute('aria-pressed', 'true');
    await expect(cardTitles(page)).toHaveText(['ricevimento_merci.docx']);

    await processing.click();
    await page.getByRole('button', { name: 'PDF', exact: true }).click();
    await expect(cardTitles(page)).toHaveText([
      'procedure_pulizia_sanificazione.pdf',
      'manuale_haccp_aziendale.pdf',
    ]);
  });

  test('deletes a document', async ({ authenticatedPage: page }) => {
    await page.getByRole('button', { name: 'Nome', exact: true }).click();

    const deleteRequest = page.waitForRequest((request) => request.method() === 'DELETE');
    await page.getByRole('button', { name: 'Elimina' }).nth(2).click();

    expect(new URL((await deleteRequest).url()).pathname).toBe('/api/v1/documents/doc-magazzino');
    await expect(cardTitles(page)).toHaveText([
      'manuale_haccp_aziendale.pdf',
      'procedure_pulizia_sanificazione.pdf',
    ]);
    await expect(page.getByText('2 documenti · 2 pronti')).toBeVisible();
  });
});
