import { test, expect } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';
import { MaterialsPage } from '../pages/MaterialsPage';

test.describe('Materials Page', () => {
  let materials: MaterialsPage;

  test.beforeEach(async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    materials = new MaterialsPage(authenticatedPage);
    await materials.navigateTo('/materials');
  });

  test('displays page heading', async () => {
    await expect(materials.heading).toBeVisible();
    await expect(materials.heading).toHaveText('Materiali');
  });

  test('shows material count in header', async () => {
    // "9 materiali · X pronti"
    await expect(materials.materialCount).toContainText('9 materiali');
    await expect(materials.materialCount).toContainText('pronti');
  });

  test('material cards are rendered from mock data', async ({ authenticatedPage }) => {
    const grid = authenticatedPage.locator('.grid.grid-cols-3');
    await expect(grid).toBeVisible();
    const cards = await materials.getMaterialCards();
    // 9 mock materials in default sort (date desc)
    expect(cards.length).toBe(9);
  });

  test('material cards show correct titles', async () => {
    const cards = await materials.getMaterialCards();
    expect(cards).toContain('Evacuazione Strutturale \u2014 Corso Sicurezza');
    expect(cards).toContain('Quiz Verifica GDPR Compliance');
    expect(cards).toContain('Flashcard Normativa Antincendio');
  });

  test('each card shows type badge', async ({ authenticatedPage }) => {
    // Type labels rendered as uppercase span: Corso, Quiz, Slide, Flashcard, Mappa, Checklist
    const grid = authenticatedPage.locator('.grid.grid-cols-3');
    await expect(grid.getByText('Corso', { exact: true }).first()).toBeVisible();
    await expect(grid.getByText('Quiz', { exact: true }).first()).toBeVisible();
    await expect(grid.getByText('Slide', { exact: true }).first()).toBeVisible();
    await expect(grid.getByText('Flashcard', { exact: true }).first()).toBeVisible();
    await expect(grid.getByText('Mappa', { exact: true }).first()).toBeVisible();
    await expect(grid.getByText('Checklist', { exact: true }).first()).toBeVisible();
  });

  test('each card shows status badge', async ({ authenticatedPage }) => {
    // Status labels: In attesa, Generazione, Pronto, Errore
    await expect(authenticatedPage.getByText('Pronto').first()).toBeVisible();
    await expect(authenticatedPage.getByText('Generazione').first()).toBeVisible();
    await expect(authenticatedPage.getByText('In attesa').first()).toBeVisible();
    await expect(authenticatedPage.getByText('Errore').first()).toBeVisible();
  });

  test('type filter chips are visible', async ({ authenticatedPage }) => {
    await expect(materials.typeFilterLabel).toBeVisible();
    // All 6 type chips
    const typeLabels = ['Corso', 'Quiz', 'Slide', 'Flashcard', 'Mappa', 'Checklist'];
    for (const label of typeLabels) {
      await expect(authenticatedPage.getByRole('button', { name: label, exact: true }).first()).toBeVisible();
    }
  });

  test('type filter by Corso shows only course materials', async () => {
    await materials.filterByType('Corso');
    const cards = await materials.getMaterialCards();
    // 2 corso materials: mat-1 and mat-7
    expect(cards.length).toBe(2);
    expect(cards).toContain('Evacuazione Strutturale \u2014 Corso Sicurezza');
    expect(cards).toContain('Corso Completo \u2014 Comunicazione Interna');
  });

  test('type filter by Quiz shows only quiz materials', async () => {
    await materials.filterByType('Quiz');
    const cards = await materials.getMaterialCards();
    // 2 quiz materials: mat-2 and mat-8
    expect(cards.length).toBe(2);
  });

  test('status filter by Pronto shows only ready materials', async () => {
    await materials.filterByStatus('Pronto');
    const cards = await materials.getMaterialCards();
    // 4 ready materials: mat-1, mat-2, mat-4, mat-6, mat-9
    expect(cards.length).toBe(5);
  });

  test('sort buttons are visible', async () => {
    await expect(materials.sortLabel).toBeVisible();
    await expect(materials.sortDateButton).toBeVisible();
    await expect(materials.sortTitleButton).toBeVisible();
    await expect(materials.sortTypeButton).toBeVisible();
  });

  test('sort by Titolo reorders alphabetically', async () => {
    await materials.sortBy('Titolo');
    const cards = await materials.getMaterialCards();
    // Alphabetical first: "Checklist Controllo Macchinari"
    expect(cards[0]).toBe('Checklist Controllo Macchinari');
  });

  test('sort by Tipo groups by material type', async () => {
    await materials.sortBy('Tipo');
    const cards = await materials.getMaterialCards();
    // Types sorted alphabetically: checklist, corso, corso, flashcard, mappa, quiz, quiz, slide, slide
    expect(cards[0]).toBe('Checklist Controllo Macchinari');
  });

  test('project filter dropdown is visible and works', async ({ authenticatedPage }) => {
    await expect(materials.projectFilter).toBeVisible();
    // Default shows "Tutti i progetti"
    await expect(materials.projectFilter).toHaveValue('');

    // Filter by "Sicurezza Lavoro"
    await materials.filterByProject('Sicurezza Lavoro');
    const cards = await materials.getMaterialCards();
    // mat-1, mat-4, mat-6, mat-8 belong to "Sicurezza Lavoro" (proj-1)
    expect(cards.length).toBe(4);
  });

  test('Reset button clears all filters', async () => {
    // Apply type filter
    await materials.filterByType('Corso');
    expect((await materials.getMaterialCards()).length).toBe(2);

    // Reset
    await materials.clearFilters();
    expect((await materials.getMaterialCards()).length).toBe(9);
  });

  test('empty state when filters match nothing', async () => {
    // Filter by type Mappa + status Errore — no mappa has error status
    await materials.filterByType('Mappa');
    await materials.filterByStatus('Errore');
    await expect(materials.emptyState).toBeVisible();
  });

  test('clicking a material card navigates to course page', async ({ authenticatedPage }) => {
    const firstCard = authenticatedPage.locator('.grid.grid-cols-3 h3').first();
    await firstCard.click();
    await expect(authenticatedPage).toHaveURL(/\/course\//);
  });

  test('material cards show project name', async ({ authenticatedPage }) => {
    const grid = authenticatedPage.locator('.grid.grid-cols-3');
    await expect(grid.getByText('Sicurezza Lavoro').first()).toBeVisible();
    await expect(grid.getByText('GDPR Training').first()).toBeVisible();
  });

  test('material cards show module/carte count', async ({ authenticatedPage }) => {
    // Corso: "4 moduli", Flashcard: "25 carte"
    const grid = authenticatedPage.locator('.grid.grid-cols-3');
    await expect(grid.getByText('4 moduli').first()).toBeVisible();
    await expect(grid.getByText('25 carte')).toBeVisible();
  });
});
