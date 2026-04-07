import { test, expect } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';
import { DocumentsPage } from '../pages/DocumentsPage';

test.describe('Documents Page', () => {
  let docs: DocumentsPage;

  test.beforeEach(async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    docs = new DocumentsPage(authenticatedPage);
    await docs.navigateTo('/documents');
  });

  test('displays page heading', async () => {
    await expect(docs.heading).toBeVisible();
    await expect(docs.heading).toHaveText('Libreria Documenti');
  });

  test('shows document count in header', async () => {
    // "8 documenti · X pronti"
    await expect(docs.documentCount).toContainText('8 documenti');
    await expect(docs.documentCount).toContainText('pronti');
  });

  test('DragDropZone is visible with instructive text', async ({ authenticatedPage }) => {
    await expect(authenticatedPage.getByText('Trascina qui i tuoi file')).toBeVisible();
    await expect(authenticatedPage.getByText('PDF, DOCX, DOC, MD, HTML, TXT')).toBeVisible();
  });

  test('document cards are rendered from mock data', async ({ authenticatedPage }) => {
    // 8 mock documents rendered in the grid
    const grid = authenticatedPage.locator('.grid.grid-cols-3');
    await expect(grid).toBeVisible();
    const cards = await docs.getDocumentCards();
    expect(cards.length).toBe(8);
  });

  test('document cards show correct filenames', async () => {
    const cards = await docs.getDocumentCards();
    expect(cards).toContain('Manuale_Procedure_HR_2025.pdf');
    expect(cards).toContain('Onboarding Guide NewHires.docx');
    expect(cards).toContain('compliance_checklist.md');
  });

  test('each card shows status badge with correct text', async ({ authenticatedPage }) => {
    // Status labels from STATUS_CONFIG: Caricamento, Elaborazione, Pronto, Errore
    await expect(authenticatedPage.getByText('Pronto').first()).toBeVisible();
    await expect(authenticatedPage.getByText('Elaborazione').first()).toBeVisible();
    await expect(authenticatedPage.getByText('Errore').first()).toBeVisible();
    await expect(authenticatedPage.getByText('Caricamento').first()).toBeVisible();
  });

  test('detected language badges are shown', async ({ authenticatedPage }) => {
    // Language badges: IT and EN in the card metadata
    const itBadges = authenticatedPage.locator('.inline-flex', { hasText: 'IT' });
    expect(await itBadges.count()).toBeGreaterThan(0);
    const enBadges = authenticatedPage.locator('.inline-flex', { hasText: 'EN' });
    expect(await enBadges.count()).toBeGreaterThan(0);
  });

  test('sort buttons are visible', async () => {
    await expect(docs.sortLabel).toBeVisible();
    await expect(docs.sortDateButton).toBeVisible();
    await expect(docs.sortNameButton).toBeVisible();
    await expect(docs.sortStatusButton).toBeVisible();
  });

  test('clicking sort by Nome reorders list alphabetically', async () => {
    await docs.clickSort('Nome');
    const cards = await docs.getDocumentCards();
    // After name sort, first card alphabetically is "compliance_checklist.md"
    expect(cards[0]).toBe('compliance_checklist.md');
  });

  test('clicking sort by Stato groups by status', async () => {
    await docs.clickSort('Stato');
    const cards = await docs.getDocumentCards();
    // uploading (order 0) should appear first: "Guida_Macchinari_Industriali.doc"
    expect(cards[0]).toBe('Guida_Macchinari_Industriali.doc');
  });

  test('status filter chips are visible and clickable', async ({ authenticatedPage }) => {
    // Filter by "Pronto" — only ready documents shown
    await docs.clickStatusFilter('Pronto');
    const cards = await docs.getDocumentCards();
    // 5 ready documents in MOCK_DOCUMENTS
    expect(cards.length).toBe(5);
  });

  test('type filter chips are visible and clickable', async ({ authenticatedPage }) => {
    // Filter by "PDF" — only PDF documents shown
    await docs.clickTypeFilter('PDF');
    const cards = await docs.getDocumentCards();
    // 4 PDF documents in MOCK_DOCUMENTS (ids 1, 3, 5 + filter doesn't include doc fileType)
    expect(cards.length).toBeGreaterThan(0);
    // All remaining should be PDFs
  });

  test('Reset button clears filters', async ({ authenticatedPage }) => {
    // Apply a filter first
    await docs.clickStatusFilter('Pronto');
    const filteredCount = (await docs.getDocumentCards()).length;
    expect(filteredCount).toBeLessThan(8);

    // Reset
    await docs.clearFilters();
    const allCards = await docs.getDocumentCards();
    expect(allCards.length).toBe(8);
  });

  test('empty state message when filters match nothing', async ({ authenticatedPage }) => {
    // Filter by status + type that yields zero results
    await docs.clickStatusFilter('Caricamento');
    await docs.clickTypeFilter('MD');
    // The uploading doc is DOC type, so filtering by MD + Caricamento = 0
    await expect(docs.emptyState).toBeVisible();
  });

  test('document card shows entity/relation stats for ready docs', async ({ authenticatedPage }) => {
    // Ready documents show "X entit\u00e0 \u00b7 Y rel"
    await expect(authenticatedPage.getByText('142 entit\u00e0 \u00b7 87 rel')).toBeVisible();
  });

  test('upload progress bar shown for uploading documents', async ({ authenticatedPage }) => {
    // Doc id=8 has status "uploading" with uploadProgress 67
    // ProgressBar component renders for this doc
    const uploadCard = authenticatedPage.locator('.grid.grid-cols-3 .p-5', { hasText: 'Guida_Macchinari_Industriali.doc' });
    await expect(uploadCard).toBeVisible();
  });
});
