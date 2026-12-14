import type {Page} from '@playwright/test';

export async function showNavigation(page: Page) {
  const toggle = page.getByRole('button', {name: 'Show navigation', exact: true});
  if (await toggle.isVisible()) await toggle.click();
}
