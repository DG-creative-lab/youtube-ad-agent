import {test, expect} from '@playwright/test';
const headers = {'X-Local-Operator':'authored-browser-operator'};
const brief = 'Promote a voice tool: let viewers generate and play narration for an 8 second clip.';
const endpoint = '/api/campaign/intake';
const shortlistRequest = 'Shortlist these sources: https://youtu.be/demoEdit001 @authored-editing https://youtube.com/watch?v=missing0001';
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
for (const loseResponse of [false,true]) test('saved brief to authored sourced shortlist, inspect, reload and stale correction '+(loseResponse?'with lost acknowledgement':'normally'),async ({page,request},info)=>{
  await send(page,brief);
  const originalUrl=page.url();
  const campaign=new URL(originalUrl).searchParams.get('campaign');
  const original=await (await request.get(endpoint+'/'+campaign,{headers})).json();
  if (loseResponse) await page.route('**/api/campaign/intake/*/shortlist',async route=>{await route.fetch();await route.abort();},{times:1});
  await page.getByRole('textbox').fill(shortlistRequest);
  await page.getByRole('button',{name:'Send brief message',exact:true}).click();
  if (loseResponse) {
    await expect(page.getByRole('button',{name:'Recover original brief request',exact:true})).toBeEnabled();
    const before=await (await request.get('/__test/state',{headers})).json();
    await page.reload();
    await page.getByRole('button',{name:'Recover original brief request',exact:true}).click();
    await expect(page.getByRole('textbox')).toHaveValue('');
    const after=await (await request.get('/__test/state',{headers})).json();
    expect(after.counts.campaign_revisions).toBe(before.counts.campaign_revisions);
  }
  const receipt=page.getByRole('article',{name:'Saved shortlist receipt'});
  await expect(receipt.getByText('Saved 2 authored candidates',{exact:true})).toBeVisible();
  await expect(receipt.getByText('Keyless metadata example.',{exact:false})).toBeVisible();
  expect(page.url()).toBe(originalUrl);
  const saved=await (await request.get(endpoint+'/'+campaign,{headers})).json();
  expect(saved.conversation).toEqual(original.conversation);
  expect(saved.draft.preparation_drafts.at(-1).result.coverage).toBe('partial');
  await send(page,'Show shortlist.');
  await expect(receipt.locator('details')).toHaveAttribute('open','');
  await expect(receipt.getByRole('heading',{name:'Authored example: fit narration to a clip'})).toBeVisible();
  await expect(receipt.getByText('0:32 Fit narration to the clip · unverified description hint',{exact:true})).toBeVisible();
  expect((await (await request.get(endpoint+'/'+campaign,{headers})).json()).draft.revision).toBe(saved.draft.revision);
  await page.reload();
  await expect(receipt.getByText('Saved 2 authored candidates',{exact:true})).toBeVisible();
  await send(page,'Change the clip to 6 seconds.');
  await expect(receipt.getByText('The brief or its reviewed sources changed;',{exact:false})).toBeVisible();
  const corrected=await (await request.get(endpoint+'/'+campaign,{headers})).json();
  expect(corrected.draft.preparation_drafts.at(-1).status).toBe('stale');
  expect(corrected.draft.preparation_drafts.at(-1).result).toEqual(saved.draft.preparation_drafts.at(-1).result);
  const rect=await page.getByRole('button',{name:'Send brief message',exact:true}).boundingBox();
  expect(rect!.y+rect!.height).toBeLessThanOrEqual(page.viewportSize()!.height);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  expect((await (await request.get('/__test/state',{headers})).json()).provider_calls).toBe(0);
  if (!loseResponse) await page.screenshot({path:'test-results/shortlist-'+info.project.name+'.png',fullPage:true});
});

test('a saved model campaign prepares a shortlist without reconnecting or changing its model binding',async ({page,request})=>{
  await modelCampaign(page,request);
  await page.getByRole('button',{name:'Resume saved brief request',exact:true}).click();
  await expect(page.getByText('Proposed product task:',{exact:false})).toBeVisible();
  const campaign=new URL(page.url()).searchParams.get('campaign');
  const original=await (await request.get(endpoint+'/'+campaign,{headers})).json();
  await page.reload();
  await expect(page.getByRole('textbox')).toBeVisible();
  await send(page,shortlistRequest);
  await expect(page.getByText('Saved 2 authored candidates',{exact:true})).toBeVisible();
  const saved=await (await request.get(endpoint+'/'+campaign,{headers})).json();
  expect(saved.conversation).toEqual(original.conversation);
  expect((await (await request.get('/__test/state',{headers})).json()).provider_calls).toBe(2);
});

test('switching between two saved shortlists preserves the new selection after delayed close events',async ({page,request})=>{
  await send(page,brief);
  const campaign=new URL(page.url()).searchParams.get('campaign');
  await send(page,'Shortlist https://youtu.be/demoEdit001');
  await send(page,'Shortlist https://youtu.be/demoEdit002');
  const saved=await (await request.get(endpoint+'/'+campaign,{headers})).json();
  const before=await (await request.get('/__test/state',{headers})).json();
  await page.locator('#draft-heading').click();
  const receipts=page.getByRole('article',{name:'Saved shortlist receipt'});
  const older=receipts.filter({hasText:'Shortlist request · Shortlist https://youtu.be/demoEdit001'}).locator('details');
  const latest=receipts.filter({hasText:'Shortlist request · Shortlist https://youtu.be/demoEdit002'}).locator('details');
  // Wait for the native closing toggle and its next paint, not a transient open attribute.
  const afterClose=(details: typeof older)=>details.evaluate(element=>new Promise<void>(resolve=>{
    const closed=()=>{
      if (!(element as HTMLDetailsElement).open) {
        element.removeEventListener('toggle',closed);
        requestAnimationFrame(()=>resolve());
      }
    };
    element.addEventListener('toggle',closed);
  }));
  await send(page,'Show shortlist.');
  await expect(latest).toHaveAttribute('open','');
  const latestClosed=afterClose(latest);
  await older.locator('summary').click();
  await latestClosed;
  await expect(older).toHaveAttribute('open','');
  await expect(older.getByRole('heading',{name:'Authored example: fit narration to a clip'})).toBeVisible();
  await expect(latest).not.toHaveAttribute('open','');
  const olderClosed=afterClose(older);
  await send(page,'Show shortlist.');
  await olderClosed;
  await expect(latest).toHaveAttribute('open','');
  await expect(latest.getByRole('heading',{name:'Authored example: sound for a video edit'})).toBeVisible();
  await expect(older).not.toHaveAttribute('open','');
  // Closing the selected artifact still works through the native keyboard interaction.
  const selectedClosed=afterClose(latest);
  await latest.locator('summary').focus();
  await latest.locator('summary').press('Enter');
  await selectedClosed;
  await expect(latest).not.toHaveAttribute('open','');
  await expect(older).not.toHaveAttribute('open','');
  expect(await (await request.get(endpoint+'/'+campaign,{headers})).json()).toEqual(saved);
  const after=await (await request.get('/__test/state',{headers})).json();
  expect(after.counts.campaign_revisions).toBe(before.counts.campaign_revisions);
  expect(after.provider_calls).toBe(before.provider_calls);
});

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

async function reviewedProduct(request: any) {
  const proof = {...headers, Origin:'http://127.0.0.1:18769', 'X-Placement-Review':'campaign'};
  const mode = await (await request.get('/api/mode',{headers})).json();
  const id = crypto.randomUUID().replaceAll('-','');
  const response = await request.post('/api/knowledge',{headers:proof,data:{action:'save',id,expected_version:0,
    operation_id:crypto.randomUUID().replaceAll('-',''),store_id:mode.commandStore,
    title:'Authored voice product',kind:'product_note',text:'Generate and play narration for an eight-second clip.',source_url:''}});
  expect(response.ok()).toBe(true);
  const reviewed = await request.post('/api/knowledge',{headers:proof,data:{action:'review',id,expected_version:1,
    operation_id:crypto.randomUUID().replaceAll('-',''),store_id:mode.commandStore}});
  expect(reviewed.ok()).toBe(true);
}
async function connectBrief(page: any, reconnect = false) {
  await page.locator('.intake-page').getByRole('button',{name:/^OpenRouter /}).click();
  const dialog = page.locator('.intake-page dialog');
  if(reconnect && await dialog.getByText('Connected in this tab',{exact:true}).isVisible()){await dialog.getByRole('button',{name:'Close OpenRouter account',exact:true}).click();return;}
  await dialog.getByRole('button',{name:'Use an existing key',exact:true}).click();
  await dialog.getByLabel(reconnect ? 'Original OpenRouter key' : 'OpenRouter key',{exact:true}).fill('fixture-openrouter-a-key-not-a-real-secret');
  await dialog.getByRole('button',{name:reconnect ? 'Reconnect original key' : 'Connect OpenRouter',exact:true}).click();
  if (!reconnect) await dialog.getByRole('button',{name:'Use Authored tool model',exact:true}).click();
  await expect(dialog.getByText('Connected in this tab',{exact:true})).toBeVisible();
  if (!reconnect) await expect(dialog.getByRole('status').filter({hasText:'Selected fixture/tool-model · Provider route checked'})).toBeVisible();
  await dialog.getByRole('button',{name:'Close OpenRouter account',exact:true}).click();
}
async function modelCampaign(page: any, request: any) {
  await reviewedProduct(request);
  await page.locator('.brief-heading summary').click();
  await page.getByLabel('Brief preparation',{exact:true}).selectOption('provider');
  await send(page,'Help with our voice product launch.');
  await expect(page.getByRole('button',{name:'Resume saved brief request',exact:true})).toBeVisible();
  expect((await (await request.get('/__test/state',{headers})).json()).provider_calls).toBe(0);
  await connectBrief(page);
}
test('campaign-scoped authored provider interprets reviewed context, reopens and corrects without a permission toggle',async ({page,request},info) => {
  await modelCampaign(page,request);
  await page.getByRole('button',{name:'Resume saved brief request',exact:true}).click();
  await expect(page.getByText('Proposed product task:',{exact:false})).toBeVisible();
  const campaign = new URL(page.url()).searchParams.get('campaign');
  const saved = await (await request.get(endpoint+'/'+campaign,{headers})).json();
  expect(saved.draft.brief.constraints.clip_seconds).toBe(8);
  expect(saved.draft.brief.interpretation.status).toBe('proposed');
  await send(page,'Change the clip to 6 seconds.');
  await expect(page.getByText('Made stale by this correction:',{exact:false})).toBeVisible();
  expect((await (await request.get('/__test/state',{headers})).json()).provider_calls).toBe(4);
  await page.reload();
  await expect(page.getByRole('textbox')).toBeVisible();
  expect((await (await request.get('/__test/state',{headers})).json()).provider_calls).toBe(4);
  await connectBrief(page,true);
  await send(page,'Prepare those drafts again.');
  const result = await (await request.get(endpoint+'/'+campaign,{headers})).json();
  expect(result.draft.preparation_drafts.map((d:any)=>d.status)).toEqual(['stale','current']);
  expect(result.draft.preparation_drafts[1].constraints.clip_seconds).toBe(6);
  const rect = await page.getByRole('button',{name:'Send brief message',exact:true}).boundingBox();
  expect(rect!.y+rect!.height).toBeLessThanOrEqual(page.viewportSize()!.height);
  expect(await page.evaluate(()=>JSON.stringify(sessionStorage).includes('fixture-openrouter-a-key-not-a-real-secret'))).toBe(false);
  await page.screenshot({path:'test-results/brief-model-'+info.project.name+'.png',fullPage:true});
});
test('lost model acknowledgement recovers the same campaign turn after reconnect without another completion',async ({page,request}) => {
  await modelCampaign(page,request);
  await page.route('**/api/campaign/intake/*/run',async route=>{await route.fetch();await route.abort();},{times:1});
  await page.getByRole('button',{name:'Resume saved brief request',exact:true}).click();
  await expect(page.getByRole('button',{name:'Recover original brief request',exact:true})).toBeEnabled();
  const before = await (await request.get('/__test/state',{headers})).json();
  expect(before.provider_calls).toBe(2);
  await page.reload();
  await connectBrief(page,true);
  await page.getByRole('button',{name:'Recover original brief request',exact:true}).click();
  await expect(page.getByText('Proposed product task:',{exact:false})).toBeVisible();
  const after = await (await request.get('/__test/state',{headers})).json();
  expect(after.provider_calls).toBe(2);
  expect(after.counts.campaign_revisions).toBe(before.counts.campaign_revisions);
});

test('expired connection continues the same campaign through a fresh qualified conversation and retains old history',async ({page,request},info) => {
  await modelCampaign(page,request);
  await page.getByRole('button',{name:'Resume saved brief request',exact:true}).click();
  await expect(page.getByText('Proposed product task:',{exact:false})).toBeVisible();
  const campaign = new URL(page.url()).searchParams.get('campaign');
  const original = await (await request.get(endpoint+'/'+campaign,{headers})).json();
  expect((await (await request.get('/__test/state',{headers})).json()).provider_calls).toBe(2);
  await request.post('/__test/expire-provider',{headers});
  await page.getByRole('textbox').fill('Change the clip to 6 seconds.');
  await page.getByRole('button',{name:'New conversation for this campaign',exact:true}).click();
  await connectBrief(page);
  await page.getByRole('button',{name:'Send brief message',exact:true}).click();
  await expect(page.getByText('Made stale by this correction:',{exact:false})).toBeVisible();
  const current = await (await request.get(endpoint+'/'+campaign,{headers})).json();
  expect(current.draft.campaign_id).toBe(original.draft.campaign_id);
  expect(current.draft.brief.constraints.clip_seconds).toBe(6);
  expect(current.conversation.id).not.toBe(original.conversation.id);
  expect(current.conversation.settings.connection_id).not.toBe(original.conversation.settings.connection_id);
  expect(current.conversations).toHaveLength(2);
  await page.reload();
  await expect(page.getByLabel('Saved conversations in this campaign',{exact:true})).toHaveValue(current.conversation.id);
  await page.getByLabel('Saved conversations in this campaign',{exact:true}).selectOption(original.conversation.id);
  await expect(page).toHaveURL(new RegExp('conversation='+original.conversation.id));
  const old = await (await request.get(endpoint+'/'+campaign+'?conversation='+original.conversation.id,{headers})).json();
  expect(old.conversation).toEqual(original.conversation);
  expect((await (await request.get('/__test/state',{headers})).json()).provider_calls).toBe(4);
  await page.getByLabel('Saved conversations in this campaign',{exact:true}).selectOption(current.conversation.id);
  await expect(page.getByText('Made stale by this correction:',{exact:false})).toBeVisible();
  const rect = await page.getByRole('button',{name:'Send brief message',exact:true}).boundingBox();
  expect(rect!.y+rect!.height).toBeLessThanOrEqual(page.viewportSize()!.height);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/brief-continuation-'+info.project.name+'.png',fullPage:true});
});

for (const committedResponse of [true,false]) test('lost first response in a fresh conversation restores its own reconnect context after reload '+(committedResponse ? 'after commit' : 'before admission'),async ({page,request}) => {
  await modelCampaign(page,request);
  await page.getByRole('button',{name:'Resume saved brief request',exact:true}).click();
  await expect(page.getByText('Proposed product task:',{exact:false})).toBeVisible();
  const oldUrl = page.url();
  const campaign = new URL(oldUrl).searchParams.get('campaign');
  const original = await (await request.get(endpoint+'/'+campaign,{headers})).json();
  await request.post('/__test/expire-provider',{headers});
  await page.getByRole('button',{name:'New conversation for this campaign',exact:true}).click();
  await connectBrief(page);
  await page.route('**/api/campaign/intake/*/run',async route=>{if (committedResponse) await route.fetch();await route.abort();},{times:1});
  await page.getByRole('textbox').fill('Change the clip to 6 seconds.');
  await page.getByRole('button',{name:'Send brief message',exact:true}).click();
  await expect(page.getByRole('button',{name:'Recover original brief request',exact:true})).toBeEnabled();
  expect(page.url()).toBe(oldUrl);
  const pending = await page.evaluate(()=>JSON.parse(sessionStorage.getItem('campaign-intake:pending-v1')!));
  const connection = await page.evaluate(conversation=>Object.entries(sessionStorage).find(([key])=>key.endsWith(':'+conversation+':connection_id'))?.[1],pending.body.conversation_id);
  expect(connection).toBeTruthy();
  expect(connection).not.toBe(original.conversation.settings.connection_id);
  const committed = await (await request.get(endpoint+'/'+campaign,{headers})).json();
  if (committedResponse) {
    expect(committed.conversation.id).toBe(pending.body.conversation_id);
    expect(committed.draft.brief.constraints.clip_seconds).toBe(6);
  } else expect(committed).toEqual(original);
  const before = await (await request.get('/__test/state',{headers})).json();
  expect(before.provider_calls).toBe(committedResponse ? 4 : 2);
  await page.reload();
  if (committedResponse) await expect(page.getByLabel('Saved conversations in this campaign',{exact:true})).toHaveValue(pending.body.conversation_id);

  // Retained browser metadata cannot select a namespace across campaign/store bindings.
  for (const invalid of committedResponse ? [{...pending,campaign:'campaign-'+'f'.repeat(32)},
    {...pending,body:{...pending.body,store_id:'another-store'}}] : []) {
    await page.evaluate(value=>sessionStorage.setItem('campaign-intake:pending-v1',JSON.stringify(value)),invalid);
    await page.reload();
    await expect(page.getByRole('button',{name:'Recover original brief request',exact:true})).toBeDisabled();
    await expect(page.getByLabel('Saved conversations in this campaign',{exact:true})).toHaveValue(original.conversation.id);
  }
  await page.evaluate(value=>sessionStorage.setItem('campaign-intake:pending-v1',JSON.stringify(value)),pending);
  const restored=page.waitForRequest(r=>r.url().endsWith('/openrouter/status') && r.method()==='POST');
  await page.reload();
  if (committedResponse) await expect(page.getByLabel('Saved conversations in this campaign',{exact:true})).toHaveValue(pending.body.conversation_id);
  await connectBrief(page,true);
  expect((await restored).postDataJSON().connection_id).toBe(connection);
  expect((await restored).headers()['x-openrouter-key']).toBeUndefined();
  await page.getByRole('button',{name:'Recover original brief request',exact:true}).click();
  await expect(page).toHaveURL(new RegExp('conversation='+pending.body.conversation_id));
  await expect(page.getByRole('textbox')).toBeEnabled();
  const after = await (await request.get('/__test/state',{headers})).json();
  expect(after.provider_calls).toBe(4);
  expect(after.counts.campaign_revisions).toBe(before.counts.campaign_revisions+(committedResponse ? 0 : 1));
  const saved = await (await request.get(endpoint+'/'+campaign,{headers})).json();
  if (committedResponse) expect(saved).toEqual(committed);
  expect(saved.draft.brief.constraints.clip_seconds).toBe(6);
  const old = await (await request.get(endpoint+'/'+campaign+'?conversation='+original.conversation.id,{headers})).json();
  expect(old.conversation).toEqual(original.conversation);
  expect(await page.evaluate(()=>JSON.stringify(sessionStorage).includes('fixture-openrouter-a-key-not-a-real-secret'))).toBe(false);
});
