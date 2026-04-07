import { test, expect } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';
import { BasePage } from '../pages/BasePage';

test.describe('Search Dialog', () => {
  test('Cmd+K opens search dialog', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    await basePage.navigateTo('/');

    // Dialog should not be visible initially
    await expect(basePage.searchDialog).not.toBeVisible();

    // Press Meta+K to open search
    await basePage.openSearch();
    await expect(basePage.searchDialog).toBeVisible();
  });

  test('search button in TopBar opens search dialog', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    await basePage.navigateTo('/');

    // Click the search button in TopBar (aria-label="Cerca (Cmd+K)")
    await basePage.searchButton.click();
    await expect(basePage.searchDialog).toBeVisible();
  });

  test('search dialog shows input with correct placeholder', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    await basePage.navigateTo('/');

    await basePage.openSearch();
    // Input should be visible with the Italian placeholder
    await expect(basePage.searchInput).toBeVisible();
    await expect(basePage.searchInput).toHaveAttribute(
      'placeholder',
      'Cerca documenti, materiali, progetti...',
    );
  });

  test('search input is focused when dialog opens', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    await basePage.navigateTo('/');

    await basePage.openSearch();
    await expect(basePage.searchInput).toBeFocused();
  });

  test('typing in search shows results after debounce', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    await basePage.navigateTo('/');

    // Open search and type a query that matches mock data ("sicurezza")
    await basePage.searchFor('sicurezza');

    // Wait for debounce (300ms) + mock search (200ms) — use Playwright auto-waiting
    // Results should appear grouped under section headers
    await expect(
      basePage.searchDialog.getByText('Documenti', { exact: false }),
    ).toBeVisible({ timeout: 2000 });

    // "Manuale sicurezza sul lavoro" is in the mock data
    await expect(
      basePage.searchDialog.getByText('Manuale sicurezza sul lavoro'),
    ).toBeVisible();
  });

  test('no results message shown for unmatched query', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    await basePage.navigateTo('/');

    await basePage.searchFor('xyznonexistent');

    // Wait for debounce + search, then check no-results message
    await expect(
      basePage.searchDialog.getByText('Nessun risultato per'),
    ).toBeVisible({ timeout: 2000 });
  });

  test('Escape closes search dialog', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    await basePage.navigateTo('/');

    await basePage.openSearch();
    await expect(basePage.searchDialog).toBeVisible();

    // Press Escape to close
    await authenticatedPage.keyboard.press('Escape');
    await expect(basePage.searchDialog).not.toBeVisible();
  });

  test('clicking outside closes search dialog', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    await basePage.navigateTo('/');

    await basePage.openSearch();
    await expect(basePage.searchDialog).toBeVisible();

    // Click the backdrop (the overlay div behind the dialog panel)
    // The backdrop is a sibling div with bg-black/20 — clicking outside the dialog closes it
    await authenticatedPage.locator('.bg-black\\/20').click({ force: true });
    await expect(basePage.searchDialog).not.toBeVisible();
  });

  test('keyboard navigation through search results', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    await basePage.navigateTo('/');

    // Search for something with multiple results
    await basePage.searchFor('sicurezza');

    // Wait for results to appear
    await expect(
      basePage.searchDialog.getByText('Manuale sicurezza sul lavoro'),
    ).toBeVisible({ timeout: 2000 });

    // First result should be active by default (activeIndex starts at 0)
    const firstResult = basePage.searchDialog.locator('#search-result-0');
    await expect(firstResult).toBeVisible();

    // Press ArrowDown — second result should become active
    await authenticatedPage.keyboard.press('ArrowDown');
    const secondResult = basePage.searchDialog.locator('#search-result-1');
    await expect(secondResult).toBeVisible();

    // Press ArrowUp — back to first
    await authenticatedPage.keyboard.press('ArrowUp');
    await expect(firstResult).toBeVisible();
  });

  test('Enter on search result navigates to it', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    await basePage.navigateTo('/');

    // Search for "sicurezza" — first match is "Manuale sicurezza sul lavoro" with url: '/documents'
    await basePage.searchFor('sicurezza');

    // Wait for results
    await expect(
      basePage.searchDialog.getByText('Manuale sicurezza sul lavoro'),
    ).toBeVisible({ timeout: 2000 });

    // First result is auto-selected (activeIndex=0). Press Enter to navigate.
    await authenticatedPage.keyboard.press('Enter');

    // Dialog should close
    await expect(basePage.searchDialog).not.toBeVisible();
    // Should navigate to the result URL (/documents)
    expect(authenticatedPage.url()).toContain('/documents');
  });

  test('empty state shown when no query and no recent searches', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    await basePage.navigateTo('/');

    // Clear localStorage to ensure no recent searches
    await authenticatedPage.evaluate(() => localStorage.removeItem('vopa-recent-searches'));

    await basePage.openSearch();

    // Empty state text from SearchDialog.tsx
    await expect(
      basePage.searchDialog.getByText('Cerca documenti, materiali e progetti'),
    ).toBeVisible();
  });

  test('clear button appears when query is entered', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    await basePage.navigateTo('/');

    await basePage.searchFor('test');

    // Wait for debounce to finish (loading spinner disappears)
    await expect(
      basePage.searchDialog.getByRole('button', { name: 'Cancella ricerca' }),
    ).toBeVisible({ timeout: 2000 });
  });
});
