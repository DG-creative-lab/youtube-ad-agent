import {test, expect, type APIRequestContext} from '@playwright/test';
import {showNavigation} from './navigation';

const headers = {'X-Local-Operator': 'authored-browser-operator'};
const home = '/#operator=authored-browser-operator';
const state = async (request: APIRequestContext) => (await request.get('/__test/state', {headers})).json();

test.beforeEach(async ({request}) => {
  await request.post('/__test/reset', {headers});
});

test('placement starter fills a message and preserves the permission choice across navigation', async ({page, request}, info) => {
  await page.goto(home);
  const find = page.getByRole('button', {name: /^Find placements/});
  const input = page.getByRole('textbox', {name: 'Campaign request'});
  const send = page.getByRole('button', {name: 'Send request'});
  await expect(find).toBeEnabled();
  await expect(page.getByRole('button', {name: 'Catalog · 4 videos'})).toBeVisible();
  await expect(page.getByText(/Simulated model decisions/)).toBeInViewport();
  await page.screenshot({path: `test-results/onboarding-${info.project.name}.png`});
  await page.emulateMedia({colorScheme: 'dark', reducedMotion: 'reduce'});
  await expect(page.locator('html')).toHaveAttribute('data-appearance', 'dark');
  await page.screenshot({path: `test-results/onboarding-dark-${info.project.name}.png`});
  await find.press('Enter');
  await expect(input).toBeFocused();
  await expect(input).toHaveValue('Find placements for the saved campaign.');
  await expect(send).toBeDisabled();
  await page.getByRole('link', {name: /^Prepare a campaign/}).press('Enter');
  await expect(page.locator('#brief-heading')).toBeFocused();
  await page.goBack();
  await expect(input).toHaveValue('Find placements for the saved campaign.');
  await expect(send).toBeDisabled();
  await page.getByRole('button', {name: 'Allow placement draft'}).press('Enter');
  await expect(send).toBeEnabled();
  const before = await state(request);
  expect(before.counts).toMatchObject({agent_runs: 0, package_approval_grants: 0, campaign_intake_commands: 0});
  await send.press('Enter');
  await expect(page.getByRole('link', {name: /Review draft revision/})).toBeVisible();
  const after = await state(request);
  expect(after.counts).toMatchObject({agent_runs: 1, package_approval_grants: 0});
  expect(after.provider_calls + after.metadata_calls).toBe(0);
});

test('unsent text survives examples, Learning and the results shortcut before and after approval', async ({page, request}) => {
  await page.goto(home);
  const input = page.getByRole('textbox', {name: 'Campaign request'});
  const long = 'campaign detail '.repeat(90);
  await input.fill(long);
  await expect(page.getByRole('button', {name: /^Find placements/})).toBeDisabled();
  await expect(page.getByRole('button', {name: 'Use the offline example'})).toHaveCount(0);
  await page.getByRole('button', {name: 'Capabilities'}).click();
  await page.getByText('Read the campaign', {exact: true}).click();
  await expect(page.getByRole('button', {name: 'Use example · Read the campaign'})).toBeDisabled();
  await page.keyboard.press('Escape');
  await page.getByRole('link', {name: /^Review results/}).press('Enter');
  await expect(page.locator('#draft-heading')).toBeFocused();
  await expect(page.getByText(/^To review results/)).toBeVisible();
  await expect(page.getByRole('button', {name: 'Review performance'})).toHaveCount(0);
  await expect(input).toHaveValue(long);
  expect((await state(request)).counts.package_approval_grants).toBe(0);
  await page.getByRole('button', {name: 'Approve package', exact: true}).click();
  await expect(page.getByText('Approval: approved', {exact: true})).toBeVisible();
  await showNavigation(page);
  await page.getByRole('link', {name: 'Learning', exact: true}).click();
  await expect(page.getByText(/^No saved findings/)).toBeVisible();
  await expect(page.getByText('Choose a finding')).toHaveCount(0);
  await page.getByRole('link', {name: 'Open campaign results'}).press('Enter');
  await expect(page.locator('#performance-heading')).toBeFocused();
  await expect(page.locator('#performance-heading')).toBeInViewport();
  await expect(input).toHaveValue(long);
  const saved = await state(request);
  expect(saved.counts).toMatchObject({agent_runs: 0, package_approval_grants: 1});
  expect(saved.provider_calls + saved.metadata_calls).toBe(0);
});

test('empty catalog and an imported catalog work without demo data', async ({page, request}) => {
  const label = 'Creator'.repeat(12) + '.json';
  let imported = false;
  await page.route('**/api/mode', async route => {
    const response = await route.fetch();
    const mode = await response.json();
    mode.demoRequest = '';
    mode.agentPlanner.catalogs = imported ? [{id: 'authored', label, count: 1}] : [];
    await route.fulfill({response, json: mode});
  });
  await page.goto(home);
  await expect(page.getByText(/Import a JSON catalog/)).toBeVisible();
  await page.getByRole('textbox', {name: 'Campaign request'}).fill('Summarise this campaign.');
  await expect(page.getByRole('button', {name: 'Send request'})).toBeDisabled();
  await expect(page.getByRole('button', {name: /^Find placements/})).toHaveCount(0);
  imported = true;
  await page.reload();
  await expect(page.getByRole('button', {name: /^Find placements/})).toBeEnabled();
  await expect(page.getByRole('button', {name: 'Use the offline example'})).toHaveCount(0);
  await page.getByRole('button', {name: 'Catalog · 1 video', exact: true}).click();
  await expect(page.getByRole('region', {name: 'Catalog options'}).locator('p')).toContainText(label);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await state(request)).counts.agent_runs).toBe(0);
});

test('unavailable tasks stay hidden after denied access and a failed refresh', async ({page, request}) => {
  await page.route('**/api/mode', async route => {
    const response = await route.fetch();
    await route.fulfill({response, json: {...await response.json(), intakeAvailable: false}});
  });
  let failed = false;
  await page.route('**/api/agent/capabilities', async route => {
    if (failed) return route.fulfill({status: 503, json: {error: 'Unavailable'}});
    const response = await route.fetch();
    const data = await response.json();
    for (const item of data.capabilities) {
      if (['save_placement_draft', 'review_performance'].includes(item.id)) {
        item.state = 'blocked';
        item.reason_codes.push('permission_denied');
      }
    }
    await route.fulfill({response, json: data});
  });
  await page.goto(home);
  await page.getByRole('button', {name: 'Capabilities'}).click();
  await expect(page.getByText('Read the campaign', {exact: true})).toBeVisible();
  await expect(page.getByRole('group', {name: 'Start a task'})).toHaveCount(0);
  await expect(page.getByRole('button', {name: 'Use the offline example'})).toHaveCount(0);
  failed = true;
  await page.getByRole('button', {name: 'Refresh capabilities'}).click();
  await expect(page.getByRole('alert')).toContainText('Could not load current capabilities');
  await expect(page.getByRole('group', {name: 'Start a task'})).toHaveCount(0);
  expect((await state(request)).counts.agent_runs).toBe(0);
});

test('empty context stays quiet and excluded sources remain inspectable', async ({page}) => {
  await page.goto('/campaign#operator=authored-browser-operator');
  await page.getByRole('textbox', {name: 'Campaign request'}).fill('Summarise this campaign.');
  await page.getByRole('button', {name: 'Send request'}).click();
  await expect(page.getByRole('textbox', {name: 'Your message'})).toBeEditable();
  await expect(page.getByText(/^Context for this request/)).toHaveCount(0);
  await expect(page.getByText('Current campaign Learning')).toHaveCount(0);
  await showNavigation(page);
  await page.getByRole('link', {name: 'Knowledge base'}).click();
  await expect(page.getByText(/Start with a product note/)).toBeVisible();
  await page.getByRole('button', {name: 'Add product or brand material'}).press('Enter');
  await expect(page.getByLabel('Title (required)')).toBeFocused();
  await page.getByLabel('Title (required)').fill('Proposed note');
  await page.getByLabel('Text (required)').fill('For small production teams.');
  await page.getByRole('button', {name: 'Save proposal'}).click();
  await expect(page.getByText(/^Proposal saved/)).toBeVisible();
  await showNavigation(page);
  await page.getByRole('link', {name: 'Campaign', exact: true}).click();
  await page.getByRole('textbox', {name: 'Your message'}).fill('Summarise this campaign.');
  await page.getByRole('button', {name: 'Send follow-up'}).click();
  await page.getByText(/Context for this request .*1 excluded/).click();
  await page.getByText('Inspect excluded sources').click();
  await expect(page.locator('.knowledge-context')).toContainText('Proposed note · version 1 · Needs review');
});
