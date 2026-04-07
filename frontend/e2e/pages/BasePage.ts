import { type Page, type Locator } from '@playwright/test';

export class BasePage {
  readonly page: Page;

  // Layout elements (from AppLayout.tsx)
  readonly skipToContentLink: Locator;
  readonly mainContent: Locator;

  // Sidebar (from Sidebar.tsx) — <nav aria-label="Navigazione principale">
  readonly sidebar: Locator;
  readonly sidebarLogo: Locator;

  // TopBar (from TopBar.tsx) — <header> with search button
  readonly topBar: Locator;
  readonly searchButton: Locator;

  // SearchDialog (from SearchDialog.tsx) — role="dialog"
  readonly searchDialog: Locator;
  readonly searchInput: Locator;

  constructor(page: Page) {
    this.page = page;

    // AppLayout skip link: "Vai al contenuto principale"
    this.skipToContentLink = page.getByRole('link', { name: 'Vai al contenuto principale' });
    this.mainContent = page.locator('#main-content');

    // Sidebar nav
    this.sidebar = page.getByRole('navigation', { name: 'Navigazione principale' });
    this.sidebarLogo = page.getByRole('button', { name: 'VOPA Home' });

    // TopBar header — first <header> in the layout
    this.topBar = page.locator('header').first();
    this.searchButton = page.getByRole('button', { name: /Cerca/ });

    // Search dialog
    this.searchDialog = page.getByRole('dialog', { name: 'Cerca' });
    this.searchInput = this.searchDialog.getByPlaceholder('Cerca documenti, materiali, progetti...');
  }

  async navigateTo(path: string) {
    await this.page.goto(path);
    await this.page.waitForLoadState('networkidle');
  }

  /** Click a sidebar nav item by its label (Dashboard, Documenti, Materiali, Impostazioni) */
  async clickSidebarItem(name: string) {
    await this.sidebar.getByRole('button', { name }).click();
  }

  /** Open the global search dialog via Cmd+K */
  async openSearch() {
    await this.page.keyboard.press('Meta+k');
  }

  /** Search for a query in the search dialog */
  async searchFor(query: string) {
    await this.openSearch();
    await this.searchInput.fill(query);
  }

  async getPageTitle() {
    return this.page.locator('h1').first().textContent();
  }

  async waitForPageLoad() {
    await this.page.waitForLoadState('networkidle');
  }
}
