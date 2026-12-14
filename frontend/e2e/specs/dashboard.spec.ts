import { test, expect } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';

test.describe('Dashboard', () => {
  test.beforeEach(async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
  });

  test('greets the user and shows their projects and library', async ({ authenticatedPage: page }) => {
    await page.goto('/');

    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Buongiorno, Test.');
    await expect(page.getByText('Sicurezza alimentare in cucina')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Vedi tutti (2)' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Gestisci (3 file)' })).toBeVisible();
  });

  test('creates a project from the composer with a library document', async ({ authenticatedPage: page }) => {
    await page.goto('/');

    const courseChip = page.getByRole('button', { name: 'Corso Completo' });
    await courseChip.click();
    await expect(courseChip).toHaveAttribute('aria-pressed', 'true');

    const composer = page.getByPlaceholder('Scegli un formato o descrivi cosa vuoi creare...');
    await composer.fill('Corso sulla catena del freddo');
    await page.getByRole('button', { name: 'Allega dalla Libreria' }).click();
    await page.getByLabel('manuale_haccp_aziendale.pdf').check();

    const createProject = page.waitForRequest(
      (request) => request.method() === 'POST' && request.url().endsWith('/api/v1/projects'),
    );
    const linkDocuments = page.waitForRequest(
      (request) => request.method() === 'POST' && request.url().endsWith('/api/v1/projects/proj-new/documents'),
    );
    await composer.press('Enter');

    expect((await createProject).postDataJSON()).toEqual({
      title: 'Corso sulla catena del freddo',
      description: 'Tipo: course. Corso sulla catena del freddo',
    });
    expect((await linkDocuments).postDataJSON()).toEqual({ document_ids: ['doc-haccp'] });
    await expect(page).toHaveURL(/\/project\/proj-new\?format=course&prompt=Corso\+sulla\+catena\+del\+freddo$/);
  });

  test('the projects view opens a project', async ({ authenticatedPage: page }) => {
    await page.goto('/projects');

    const table = page.getByRole('table', { name: 'Tutti i progetti' });
    await expect(table.getByRole('row')).toHaveCount(3);
    await table.getByRole('row', { name: /Onboarding magazzino/ }).click();
    await expect(page).toHaveURL(/\/project\/proj-onboarding$/);
  });
});
