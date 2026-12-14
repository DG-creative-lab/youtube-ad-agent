import {test, expect, type Page} from '@playwright/test';

const headers = {'X-Local-Operator': 'authored-browser-operator'};
test.beforeEach(async ({page, request}) => {
  await request.post('/__test/reset', {headers});
  await page.goto('/campaign#operator=authored-browser-operator');
  await expect(page.getByRole('textbox', {name: 'Campaign request'})).toBeEditable();
});

async function send(page: Page) {
  await page.getByRole('textbox', {name: 'Campaign request'}).fill('Summarise this campaign.');
  await page.getByRole('button', {name: 'Send request'}).click();
}

test('active feedback follows recorded steps and stops for history reads', async ({page, request}, info) => {
  let release!: () => void;
  const held = new Promise<void>(resolve => {release = resolve;});
  let advances = 0;
  await page.route('**/api/agent/run', async route => {
    if (++advances === 2) await held;
    await route.continue();
  });
  const chat = page.locator('.campaign-chat');
  const mark = chat.locator('.progress-mark');
  await page.emulateMedia({reducedMotion: 'no-preference'});
  await send(page);
  try {
    await expect(chat.getByRole('status')).toContainText('Offline demo');
    await expect(mark).toBeVisible();
    await expect.poll(() => mark.evaluate(el => el.getAnimations({subtree:true}).length)).toBeGreaterThan(0);
    await chat.getByText('1 recorded step', {exact:true}).click();
    await expect(chat.getByText('Read campaign brief', {exact:true})).toBeVisible();
    await page.screenshot({path: `test-results/progress-${info.project.name}.png`});
    await page.emulateMedia({reducedMotion:'reduce'});
    await expect.poll(() => mark.evaluate(el => el.getAnimations({subtree:true}).length)).toBe(0);
    await expect(chat.getByRole('status')).toContainText('Working');
  } finally {release();}
  await expect(chat.getByText(/Revision 2 has 2 saved placements/)).toBeVisible();
  await expect(mark).toHaveCount(0);
  const before = advances;
  let resume!: () => void;
  const holdRead = new Promise<void>(resolve => {resume = resolve;});
  await page.route('**/api/agent/conversation?*', async route => {
    await holdRead;
    await route.continue();
  });
  await page.reload();
  try {
    await expect(chat.getByRole('status')).toHaveText('Opening conversation…');
    await expect(mark).toHaveCount(0);
  } finally {resume();}
  await expect(chat.getByText(/Revision 2 has 2 saved placements/)).toBeVisible();
  expect(advances).toBe(before);
  const state = await (await request.get('/__test/state', {headers})).json();
  expect(state.counts.agent_runs).toBe(1);
  expect(state.provider_calls).toBe(0);
});

test('interrupted request stops moving and offers explicit recovery', async ({page}) => {
  await page.route('**/api/agent/run', route => route.abort(), {times:1});
  await send(page);
  await expect(page.getByRole('button', {name:'Resume preparation'})).toBeEnabled();
  await expect(page.locator('.progress-mark')).toHaveCount(0);
  await expect(page.locator('.chat-progress')).toHaveCount(0);
  await expect(page.getByRole('alert').first()).toBeVisible();
  await page.getByRole('button', {name:'Resume preparation'}).click();
  await expect(page.getByText(/Revision 2 has 2 saved placements/)).toBeVisible();
});
