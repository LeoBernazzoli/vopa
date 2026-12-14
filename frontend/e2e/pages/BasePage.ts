import { type Page, type Locator } from '@playwright/test';

/** Layout elements shared by every authenticated page (AppLayout.tsx). */
export class BasePage {
  readonly page: Page;
  readonly skipToContentLink: Locator;
  readonly mainContent: Locator;
  readonly sidebar: Locator;
  readonly searchButton: Locator;
  readonly searchDialog: Locator;
  readonly searchInput: Locator;

  constructor(page: Page) {
    this.page = page;
    this.skipToContentLink = page.getByRole('link', { name: 'Vai al contenuto principale' });
    this.mainContent = page.locator('#main-content');
    this.sidebar = page.getByRole('navigation', { name: 'Navigazione principale' });
    this.searchButton = page.getByRole('button', { name: 'Cerca (Cmd+K)' });
    this.searchDialog = page.getByRole('dialog', { name: 'Cerca' });
    this.searchInput = this.searchDialog.getByPlaceholder('Cerca documenti, materiali, progetti...');
  }

  /** Sidebar entries are buttons exposed as list items (role="listitem"). */
  sidebarItem(name: 'Dashboard' | 'Documenti' | 'Materiali' | 'Impostazioni') {
    return this.sidebar.getByRole('listitem', { name });
  }

  heading(name: string) {
    return this.page.getByRole('heading', { level: 1, name });
  }
}
