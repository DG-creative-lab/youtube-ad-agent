import {test, expect} from '@playwright/test';
const headers = {'X-Local-Operator':'authored-browser-operator'};
const brief = 'Promote a voice tool: let viewers generate and play narration for an 8 second clip.';
const endpoint = '/api/campaign/intake';
test.beforeEach(async ({page, request}) => {
  await request.post('/__test/reset',{headers});
  await page.goto('/brief#operator=authored-browser-operator');
  await expect(page.getByLabel('Campaign brief',{exact:true})).toBeVisible();
});
async function send(page: any, text: string) {
  await page.getByRole('textbox').fill(text);
  await page.getByRole('button',{name:'Send brief message',exact:true}).click();
  await expect(page.getByRole('textbox')).toHaveValue('');
}
test('create → reload → correct → stale handoff; composer stays visible with long chat', async ({page,request}, info) => {
  await send(page,brief);
  await expect(page).toHaveURL(/campaign=campaign-/);
  await page.getByRole('link',{name:'Review draft revision 2'}).click();
  await expect(page.locator('details').filter({has:page.locator('#draft-heading')})).toHaveAttribute('open','');
  const url = page.url();
  await page.reload();
  await expect(page.getByText('Campaign brief saved.',{exact:false})).toBeVisible();
  await send(page,'Change the clip to 6 seconds.');
  await expect(page.getByText('Made stale by this correction:',{exact:false})).toBeVisible();
  const campaign = new URL(url).searchParams.get('campaign');
  const saved = await (await request.get(endpoint+'/'+campaign,{headers})).json();
  expect(saved.draft.brief.constraints.clip_seconds).toBe(6);
  expect(saved.draft.preparation_drafts[0].status).toBe('stale');
  expect(saved.conversation.messages).toHaveLength(4);
  for (let i=0;i<5;i++) await send(page,'Change the clip to '+(7+i)+' seconds.');
  const rect = await page.getByRole('button',{name:'Send brief message'}).boundingBox();
  expect(rect!.y).toBeGreaterThanOrEqual(0);
  expect(rect!.y+rect!.height).toBeLessThanOrEqual(page.viewportSize()!.height);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.getByRole('textbox').focus();
  await expect(page.getByRole('textbox')).toBeFocused();
  expect(await page.getByRole('textbox').evaluate(element => getComputedStyle(element).outlineStyle)).toBe('solid');
  await page.screenshot({path:'test-results/intake-'+info.project.name+'.png',fullPage:true});
});
test('lost create acknowledgement recovers the original campaign once after reload',async ({page,request}) => {
  await page.route('**/api/campaign/intake',async route => {if(route.request().method()==='POST'){await route.fetch();await route.abort();}else await route.continue();},{times:1});
  await page.getByRole('textbox').fill(brief);
  await page.getByRole('button',{name:'Send brief message'}).click();
  await expect(page.getByRole('button',{name:'Recover original brief request'})).toBeEnabled();
  const before=await (await request.get('/__test/state',{headers})).json();
  expect(before.counts.campaign_intake_commands).toBe(1);
  await page.reload();
  await page.getByRole('button',{name:'Recover original brief request'}).click();
  await expect(page).toHaveURL(/campaign=campaign-/);
  const after=await (await request.get('/__test/state',{headers})).json();
  expect(after.counts.campaign_intake_commands).toBe(1);
  expect(after.counts.campaign_revisions).toBe(before.counts.campaign_revisions);
});
test('replacement store cannot receive the retained create request',async ({page,request}) => {
  await page.route('**/api/campaign/intake',async route => {if(route.request().method()==='POST'){await route.fetch();await route.abort();}else await route.continue();},{times:1});
  await page.getByRole('textbox').fill(brief);
  await page.getByRole('button',{name:'Send brief message'}).click();
  await expect(page.getByRole('button',{name:'Recover original brief request'})).toBeEnabled();
  await request.post('/__test/swap',{headers});
  await page.reload();
  await expect(page.getByText('This request belongs to another store. Recovery is blocked.',{exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Recover original brief request'})).toBeDisabled();
  const state=await (await request.get('/__test/state',{headers})).json();
  expect(state.counts.campaign_intake_commands).toBe(0);
});
test('IME confirmation never submits a partially composed brief',async ({page,request}) => {
  const input=page.getByRole('textbox');
  await input.fill(brief);
  await input.dispatchEvent('keydown',{key:'Enter',isComposing:true,keyCode:229,bubbles:true});
  expect((await (await request.get('/__test/state',{headers})).json()).counts.campaign_intake_commands).toBe(0);
  await expect(input).toHaveValue(brief);
  await page.getByRole('button',{name:'Send brief message'}).click();
  await expect(page).toHaveURL(/campaign=campaign-/);
});
