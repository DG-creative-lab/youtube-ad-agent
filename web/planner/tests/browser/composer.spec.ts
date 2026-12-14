import {test, expect} from '@playwright/test';

const headers = {'X-Local-Operator': 'authored-browser-operator'};
test.beforeEach(async ({request}) => {
  await request.post('/__test/reset', {headers});
});

test('Escape returns focus to the button that opened each composer panel', async ({page}) => {
  await page.route('**/api/mode', async route => {
    const response = await route.fetch();
    await route.fulfill({response, json: {...await response.json(), openrouterAvailable: false}});
  });
  await page.goto('/#operator=authored-browser-operator');
  for (const name of [/^Changes/, /^Catalog/, /^Import$/, /^Capabilities$/, /^Model:/]) {
    const button = page.getByRole('button', {name});
    await button.press('Enter');
    await expect(button).toHaveAttribute('aria-expanded', 'true');
    await page.keyboard.press('Escape');
    await expect(button).toHaveAttribute('aria-expanded', 'false');
    await expect(button).toBeFocused();
  }
});

for (const draft of [true, false]) {
  test('offline example requires a separate send for ' + (draft ? 'a placement draft' : 'a read-only summary'), async ({page, request}, info) => {
    await page.goto('/#operator=authored-browser-operator');
    const input = page.getByRole('textbox', {name: 'Campaign request'});
    const send = page.getByRole('button', {name: 'Send request'});
    await page.getByRole('button', {name: 'Use the offline example'}).click();
    await expect(input).toBeEditable();
    await expect(send).toBeDisabled();
    await expect(page.getByRole('button', {name: 'Changes · Review only'})).toBeVisible();
    if (draft) await page.screenshot({path: `test-results/example-${info.project.name}.png`});
    await page.getByRole('button', {name: draft ? 'Allow placement draft' : 'Use summary instead'}).click();
    await expect(input).toBeFocused();
    await expect(send).toBeEnabled();
    const state = async () => (await request.get('/__test/state', {headers})).json();
    expect((await state()).counts.agent_runs).toBe(0);
    const sent = page.waitForRequest(req => req.url().endsWith('/api/agent/placements') && req.method() === 'POST');
    await send.click();
    const body = (await sent).postDataJSON();
    expect(body.draft_permission).toBe(draft ? 'placements' : 'none');
    await expect(page.getByRole('textbox', {name: 'Your message'})).toBeEditable();
    await expect(page.getByRole('button', {name: 'Changes · Review only'})).toBeVisible();
    const saved = await state();
    expect(saved.counts.agent_runs).toBe(1);
    expect(saved.counts.package_approval_grants).toBe(0);
    expect(saved.provider_calls).toBe(0);
    const run = await (await request.get('/api/agent/run?id=' + body.run_id, {headers})).json();
    expect(run.status).toBe(draft ? 'ready_for_review' : 'answered');
    if (draft) {
      expect(run.result.revision).toBe(saved.draft.revision);
      await expect(page.getByRole('link', {name: 'Review draft revision ' + saved.draft.revision})).toBeVisible();
    } else {
      expect(saved.draft.revision).toBe(2);
      await expect(page.getByText(/Revision 2 has 2 saved placements/)).toBeVisible();
    }
  });
}
