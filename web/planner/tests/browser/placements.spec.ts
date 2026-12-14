import {expect, test, type Page} from '@playwright/test';
import {showNavigation} from './navigation';

const headers = {'X-Local-Operator': 'authored-browser-operator'};
const appearance = (page: Page) => page.getByRole('combobox', {name: 'Appearance'});
const html = (page: Page) => page.locator('html');

test.beforeEach(async ({page, request}) => {
  await request.post('/__test/reset', {headers});
  await page.emulateMedia({colorScheme: 'light', reducedMotion: 'reduce'});
});

test('appearance follows the workspace across pages and tracks the system only when selected', async ({page}, info) => {
  await page.goto('/#operator=authored-browser-operator');
  await showNavigation(page);
  const account = page.getByRole('button', {name: 'Local operator account'});
  await account.click();
  await appearance(page).selectOption('dark');
  await page.keyboard.press('Escape');
  await expect(html(page)).toHaveAttribute('data-appearance', 'dark');
  await page.getByRole('link', {name: 'Placements', exact: true}).click();
  await expect(page.getByRole('heading', {name: 'Placement review'})).toBeVisible();
  await expect(html(page)).toHaveAttribute('data-appearance', 'dark');
  await showNavigation(page);
  await expect(appearance(page)).toHaveValue('dark');
  await expect(page.getByRole('link', {name: 'Campaign briefs'})).toBeVisible();
  await expect(page.getByRole('link', {name: 'Placements'})).toHaveAttribute('aria-current', 'page');
  await expect(page.getByRole('button', {name: 'Find videos'})).toBeEnabled();
  await page.screenshot({path: `test-results/placements-dark-${info.project.name}.png`});
  await appearance(page).selectOption('system');
  await expect(html(page)).toHaveAttribute('data-appearance', 'light');
  await page.emulateMedia({colorScheme: 'dark'});
  await expect(html(page)).toHaveAttribute('data-appearance', 'dark');
  await appearance(page).selectOption('light');
  await page.getByRole('link', {name: 'Campaign', exact: true}).press('Enter');
  await expect(page).toHaveURL(/\/campaign$/);
  await expect(html(page)).toHaveAttribute('data-appearance', 'light');
  await showNavigation(page);
  await account.click();
  await expect(appearance(page)).toHaveValue('light');
  await page.keyboard.press('Escape');
  await page.goBack();
  await expect(html(page)).toHaveAttribute('data-appearance', 'light');
});

async function cancelLeaving(page: Page, name: string) {
  await showNavigation(page);
  const warning = page.waitForEvent('dialog', {timeout: 4000}).then(async dialog => {
    const kind = dialog.type();
    await dialog.dismiss();
    return kind;
  });
  await page.getByRole('link', {name, exact: true}).click({noWaitAfter: true});
  expect(await warning).toBe('beforeunload');
  await expect(page).toHaveURL(/\/placements$/);
}

test('navigation protects unsaved selections across creatives and allows leaving after save', async ({page, request}) => {
  await page.goto('/placements#operator=authored-browser-operator');
  await expect(page.getByText('Campaign draft saved.')).toBeVisible();
  const save = page.getByRole('button', {name: 'Save to campaign'});
  await expect(save).toBeDisabled();
  await page.getByText('Selected videos', {exact: true}).click();
  await page.getByRole('button', {name: 'Remove Video editing voice timing'}).click();
  await expect(page.getByText(/Unsaved changes across/)).toBeVisible();
  await expect(page.getByRole('button', {name: 'Export selected videos'})).toBeDisabled();
  await page.getByLabel('Creative', {exact: true}).selectOption('audiobook');
  await expect(page.getByLabel('Creative', {exact: true})).toHaveAccessibleDescription('Narrator delivery');
  await cancelLeaving(page, 'Campaign');
  await expect(save).toBeEnabled();
  await save.click();
  await expect(page.getByText('Campaign draft saved.')).toBeVisible();
  const saved = await (await request.get('/__test/state', {headers})).json();
  expect(saved.draft.placements.map((p: {id:string}) => p.id)).toEqual(['SAMPLE00002']);
  expect(saved.provider_calls + saved.metadata_calls).toBe(0);
  await page.getByRole('link', {name: 'New request'}).click();
  await expect(page.getByRole('textbox', {name: 'Campaign request'})).toBeEditable();
});

test('sample search reports errors and keeps session work when navigation is cancelled', async ({page}, info) => {
  await page.goto('/placements#operator=authored-browser-operator');
  await page.getByLabel('Search phrases, one per line').fill(' ');
  const find = page.getByRole('button', {name: 'Find videos'});
  await find.click();
  await expect(page.locator('#status')).toContainText('Enter 1–8 search phrases');
  await page.getByLabel('Search phrases, one per line').fill('voiceover editing tutorial');
  await find.click();
  await expect(page.locator('#status')).toContainText('unique candidates');
  await page.screenshot({path: `test-results/placements-search-${info.project.name}.png`});
  await cancelLeaving(page, 'New request');
  await expect(page.locator('#results input').first()).toBeVisible();
  await expect(page.locator('#session-work')).toBeVisible();
});

test('imported proposals stay protected even after saving a selection', async ({page}) => {
  await page.goto('/placements#operator=authored-browser-operator');
  await page.getByText('Import creative assignments', {exact: true}).click();
  const proposal = {video_id: 'OFFLINE0003', description: 'A tutorial on timing', route: 'video-editing', method: 'fixture', source: 'synthetic'};
  await page.getByLabel('Proposal file (.jsonl)').setInputFiles({name: 'fixture.jsonl', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(proposal))});
  await page.getByRole('button', {name: 'Select all proposed for this creative'}).click();
  await page.getByRole('button', {name: 'Save to campaign'}).click();
  await expect(page.getByText('Campaign draft saved.')).toBeVisible();
  await cancelLeaving(page, 'Campaign');
  await page.getByText('Inspect proposals', {exact: true}).click();
  await expect(page.getByRole('checkbox', {name: 'Select A tutorial on timing'})).toBeChecked();
});

test('long titles and enlarged text reflow across the planner and placement review', async ({page}, info) => {
  const title = 'Production'.repeat(11);
  await page.route('**/api/campaign', async route => {
    const response = await route.fetch();
    const data = await response.json();
    data.brief.title = title;
    data.placements[0].title = title;
    await route.fulfill({response, json: data});
  });
  const sizes = info.project.name === 'desktop' ? [1440, 768] : [390];
  for (const width of sizes) {
    await page.setViewportSize({width, height: width === 390 ? 844 : 1000});
    await page.emulateMedia({colorScheme: width === 1440 ? 'light' : 'dark'});
    for (const path of ['campaign', 'placements']) {
      await page.goto('/' + path + '#operator=authored-browser-operator');
      const heading = path === 'placements' ? page.locator('#campaign-name') : page.locator('#page-heading');
      await expect(heading).toHaveText(title);
      if (path === 'placements') {
        await page.getByText('Selected videos', {exact: true}).click();
        await showNavigation(page);
        await page.getByRole('link', {name: 'Campaign', exact: true}).focus();
        await page.keyboard.press('Escape');
        const toggle = page.getByRole('button', {name: 'Show navigation'});
        await expect(toggle).toBeFocused();
        expect(await toggle.evaluate(button => button.offsetWidth)).toBeGreaterThanOrEqual(44);
        if (width > 760) await toggle.press('Enter');
      } else {
        await expect(page.getByRole('button', {name: 'Approve package', exact: true})).toBeVisible();
      }
      for (const size of [100, 200]) {
        await html(page).evaluate((node, n) => node.style.fontSize = n + '%', size);
        expect(await page.evaluate(() => document.documentElement.scrollWidth), path + ' at ' + width + ' and ' + size + '%').toBeLessThanOrEqual(width);
        if (path === 'placements') {
          const remove = page.getByRole('button', {name: 'Remove ' + title, exact: true});
          const lines = await remove.evaluate(button => {
            const label = document.createRange();
            label.selectNodeContents(button);
            return label.getClientRects().length;
          });
          expect(lines).toBe(1);
          expect(await remove.evaluate(button => button.offsetHeight)).toBeGreaterThanOrEqual(44);
        }
        if (path === 'campaign') {
          const collapsed = await page.getByRole('button', {name: 'Show navigation', exact: true}).isVisible();
          await showNavigation(page);
          const avatar = page.locator('.operator-avatar');
          await expect(avatar).toHaveText('LO');
          const fits = await avatar.evaluate(badge => {
            const text = document.createRange();
            text.selectNodeContents(badge);
            const box = badge.getBoundingClientRect();
            const letters = text.getBoundingClientRect();
            return text.getClientRects().length === 1 && letters.left >= box.left && letters.right <= box.right
              && letters.top >= box.top && letters.bottom <= box.bottom;
          });
          expect(fits, 'Avatar initials fit at ' + size + '% text and ' + width + 'px').toBe(true);
          await avatar.screenshot({path: `test-results/avatar-${width}-${size}.png`});
          if (collapsed) await page.getByRole('button', {name: 'Hide navigation', exact: true}).click();
        }
        await page.screenshot({path: `test-results/${path}-${width}-${size}.png`});
      }
    }
  }
});
