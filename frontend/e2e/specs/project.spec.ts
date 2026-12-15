import { test, expect } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';

test.describe('Project editor', () => {
  test.beforeEach(async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    await authenticatedPage.goto('/project/proj-haccp');
  });

  test('opens a generated course on its first module', async ({ authenticatedPage: page }) => {
    await expect(page.getByText('Sicurezza alimentare in cucina')).toBeVisible();
    await expect(page.getByText('CORSO', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: /1\/2\s*I principi del sistema HACCP/ })).toBeVisible();
    // Blocks render as editable fields: the heading is a paragraph, the quiz question a textbox.
    await expect(page.getByRole('paragraph').filter({ hasText: /^I principi del sistema HACCP$/ })).toBeVisible();
    await expect(page.getByText('Un punto critico di controllo è la fase')).toBeVisible();
    await expect(page.getByRole('textbox', { name: 'Domanda...' })).toHaveValue('Che cosa indica un limite critico?');
  });

  test('switches module from the chapter menu', async ({ authenticatedPage: page }) => {
    await page.getByRole('button', { name: /1\/2/ }).click();
    await page.getByRole('button', { name: /2\.\s*Catena del freddo/ }).click();

    await expect(page.getByRole('button', { name: /2\/2\s*Catena del freddo/ })).toBeVisible();
    await expect(page.getByText('Gli alimenti refrigerati vanno conservati tra 0 e 4 °C.')).toBeVisible();
  });

  test('exports the course as PDF', async ({ authenticatedPage: page }) => {
    const exportRequest = page.waitForRequest(
      (request) => request.method() === 'POST' && request.url().endsWith('/api/v1/materials/mat-haccp/export'),
    );
    await page.getByRole('button', { name: 'Esporta' }).click();

    expect((await exportRequest).postDataJSON()).toEqual({ format: 'pdf' });
    await expect(page.getByRole('link', { name: 'Scarica' })).toHaveAttribute(
      'href',
      'http://localhost:9000/vopa-exports/corso-haccp.pdf',
    );
  });
});
