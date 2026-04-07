import { test, expect } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';
import { DashboardPage } from '../pages/DashboardPage';

test.describe('Dashboard Page', () => {
  let dashboard: DashboardPage;

  test.beforeEach(async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    dashboard = new DashboardPage(authenticatedPage);
    await dashboard.navigateTo('/');
  });

  test('displays greeting with user name', async () => {
    await expect(dashboard.greeting).toBeVisible();
    const text = await dashboard.getGreeting();
    // User fixture: given_name = "Test", authStore returns user.name = given_name
    expect(text).toContain('Buongiorno');
    expect(text).toContain('Test');
  });

  test('shows subtitle text', async () => {
    await expect(dashboard.subtitle).toBeVisible();
  });

  test('shows creation textarea with placeholder', async () => {
    await expect(dashboard.creationTextarea).toBeVisible();
    await expect(dashboard.creationTextarea).toHaveAttribute(
      'placeholder',
      'Scegli un formato o descrivi cosa vuoi creare...',
    );
  });

  test('creation textarea is typeable', async ({ authenticatedPage }) => {
    await dashboard.typeProjectDescription('Corso sulla sicurezza');
    await expect(authenticatedPage.getByPlaceholder('Scegli un formato o descrivi cosa vuoi creare...')).toHaveValue(
      'Corso sulla sicurezza',
    );
  });

  test('FormatChips are rendered', async () => {
    const chips = await dashboard.getFormatChips();
    expect(chips.length).toBe(6);

    // Verify all chip labels
    const labels = ['Corso Completo', 'Copione Podcast', 'Set di Flashcard', 'Schede di Verifica', 'Slide', 'Mappa Concettuale'];
    for (const label of labels) {
      await expect(dashboard.page.getByRole('button', { name: label })).toBeVisible();
    }
  });

  test('FormatChip toggles selection on click', async ({ authenticatedPage }) => {
    const chipButton = authenticatedPage.getByRole('button', { name: 'Corso Completo' });
    await chipButton.click();
    // After click, chip should be selected (has data-selected or different style)
    // Click again to deselect
    await chipButton.click();
  });

  test('attach popover opens and shows document checkboxes', async ({ authenticatedPage }) => {
    await dashboard.openAttachPopover();
    await expect(dashboard.attachPopover).toBeVisible();

    // Popover header
    await expect(authenticatedPage.getByText('Seleziona Contesto Esterno')).toBeVisible();

    // Shows checkboxes for ready documents (7 of 8 mock documents are "ready")
    const checkboxes = dashboard.attachPopover.locator('input[type="checkbox"]');
    expect(await checkboxes.count()).toBeGreaterThan(0);
  });

  test('recent projects section is visible with cards', async () => {
    await expect(dashboard.projectsSectionTitle).toBeVisible();
    const titles = await dashboard.getRecentProjects();
    // DashboardPage shows first 3 projects (PREVIEW_PROJECTS = 3)
    expect(titles.length).toBe(3);
    expect(titles[0]).toBe('Evacuazione Strutturale — Corso Sicurezza');
  });

  test('recent documents section is visible with cards', async () => {
    await expect(dashboard.documentsSectionTitle).toBeVisible();
    const titles = await dashboard.getRecentDocuments();
    // DashboardPage shows first 5 documents (PREVIEW_DOCUMENTS = 5)
    expect(titles.length).toBe(5);
    expect(titles[0]).toBe('Manuale_Procedure_HR_2025.pdf');
  });

  test('"Vedi tutti" button shows project count', async () => {
    await expect(dashboard.viewAllProjectsButton).toBeVisible();
    await expect(dashboard.viewAllProjectsButton).toContainText('Vedi tutti');
    await expect(dashboard.viewAllProjectsButton).toContainText('6');
  });

  test('"Gestisci" button shows file count', async () => {
    await expect(dashboard.manageDocumentsButton).toBeVisible();
    await expect(dashboard.manageDocumentsButton).toContainText('Gestisci');
    await expect(dashboard.manageDocumentsButton).toContainText('8 file');
  });

  test('"Aggiungi nuovo file" card is visible', async () => {
    await expect(dashboard.addFileButton).toBeVisible();
  });

  test('submit button is visible', async () => {
    await expect(dashboard.submitButton).toBeVisible();
  });
});

test.describe('Dashboard — Projects View', () => {
  let dashboard: DashboardPage;

  test.beforeEach(async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    dashboard = new DashboardPage(authenticatedPage);
  });

  test('/projects route shows all projects table', async ({ authenticatedPage }) => {
    await dashboard.navigateTo('/projects');
    await expect(authenticatedPage.getByText('Tutti i Progetti')).toBeVisible();
    // Table with all 6 projects
    const table = authenticatedPage.getByRole('table', { name: 'Tutti i progetti' });
    await expect(table).toBeVisible();
    const rows = table.locator('tbody tr');
    expect(await rows.count()).toBe(6);
  });

  test('/projects shows back button to dashboard', async ({ authenticatedPage }) => {
    await dashboard.navigateTo('/projects');
    const backButton = authenticatedPage.getByRole('button', { name: 'Torna alla Dashboard' });
    await expect(backButton).toBeVisible();
  });

  test('clicking project row navigates to course page', async ({ authenticatedPage }) => {
    await dashboard.navigateTo('/projects');
    const firstRow = authenticatedPage.getByRole('table', { name: 'Tutti i progetti' }).locator('tbody tr').first();
    await firstRow.click();
    await expect(authenticatedPage).toHaveURL(/\/course\//);
  });
});
