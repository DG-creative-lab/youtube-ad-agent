import {test,expect} from '@playwright/test';
import {readFile} from 'node:fs/promises';
const headers={'X-Local-Operator':'authored-browser-operator'};
const endpoint='/api/campaign/intake';
async function send(page:any,text:string){
  await page.getByLabel('Refine this campaign',{exact:true}).fill(text);
  await page.getByRole('button',{name:'Send brief message',exact:true}).click();
  await expect(page.getByLabel('Refine this campaign',{exact:true})).toHaveValue('');
}
async function state(request:any){return (await request.get('/__test/state',{headers})).json();}
async function openProduction(page:any){
  const summary=page.getByText('Production references and destination',{exact:true});
  if(!await summary.evaluate((element:HTMLElement)=>(element.parentElement as HTMLDetailsElement).open))await summary.click();
}
async function create(page:any){
  await page.getByLabel('Campaign brief',{exact:true}).fill('Generate and play narration for an 8 second clip.');
  await page.getByRole('button',{name:'Send brief message',exact:true}).click();
  await expect(page).toHaveURL(/campaign=campaign-/);
}
async function candidate(page:any){
  await send(page,'Shortlist https://youtu.be/demoEdit001');await send(page,'Show shortlist.');
  await page.getByRole('button',{name:'Assess a scene · demoEdit001',exact:true}).click();
}
async function original(page:any){
  await candidate(page);await page.getByRole('button',{name:'Load original tutorial example',exact:true}).click();
  await expect(page.getByText('Original authored example · silent illustrated tutorial.',{exact:false})).toBeVisible();
}
async function preview(page:any){
  const video=page.getByLabel('Private tutorial preview',{exact:true});
  await expect.poll(()=>video.evaluate((v:HTMLVideoElement)=>v.duration)).toBe(20);
  await page.getByRole('button',{name:'Go to proposed moment',exact:true}).click();
  await expect.poll(()=>video.evaluate((v:HTMLVideoElement)=>v.currentTime)).toBe(4);
  await page.getByLabel('I previewed the moment and reviewed the task fit and interruption',{exact:true}).check();
  await page.getByRole('button',{name:'Select this moment',exact:true}).click();
  await expect(page.getByText('Current review: selected for creative preparation.',{exact:true})).toBeVisible();
}
test.beforeEach(async({page,request})=>{await request.post('/__test/reset',{headers});await page.goto('/brief#operator=authored-browser-operator');});
test('saved shortlist → original scene → reject/select → download → reopen and stale correction',async({page,request},info)=>{
  await create(page);await original(page);
  await send(page,'Assess scene.');
  await expect(page.getByRole('article',{name:'Saved scene assessment'})).toContainText('authored example');
  await page.getByRole('button',{name:'Reject this moment',exact:true}).click();
  await expect(page.getByText('Current review: rejected.',{exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Prepare reviewed creative handoff',exact:true})).toHaveCount(0);
  await preview(page);
  await page.getByRole('button',{name:'Prepare reviewed creative handoff',exact:true}).click();
  await expect(page.getByRole('article',{name:'Reviewed creative handoff'})).toBeVisible();
  const downloaded=page.waitForEvent('download');
  await page.getByRole('button',{name:'Download creative brief',exact:true}).click();
  const handoff=JSON.parse(await readFile((await (await downloaded).path())!,'utf8'));
  expect(handoff.approval).toBe('unapproved_production_brief');expect(handoff.scene).toMatchObject({start_ms:4000,end_ms:16000});
  expect(handoff.supported_claims).toEqual([]);
  const campaign=new URL(page.url()).searchParams.get('campaign');
  const saved=await (await request.get(endpoint+'/'+campaign,{headers})).json();
  expect(saved.draft.preparation_drafts.filter((a:any)=>a.kind==='scene_evidence')).toHaveLength(1);
  expect((await state(request)).provider_calls).toBe(0);
  const rect=await page.getByRole('button',{name:'Send brief message',exact:true}).boundingBox();
  expect(rect!.y+rect!.height).toBeLessThanOrEqual(page.viewportSize()!.height);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/scene-handoff-'+info.project.name+'.png',fullPage:true});
  await page.reload();await send(page,'Show scenes.');
  await expect(page.getByRole('article',{name:'Reviewed creative handoff'})).toBeVisible();
  await send(page,'Use a 6 second clip.');
  await expect(page.getByText('This scene evidence is stale or unavailable.',{exact:false})).toBeVisible();
  await expect(page.getByRole('button',{name:'Download creative brief',exact:true})).toHaveCount(0);
  await send(page,'Use an 8 second clip.');
  await original(page);await page.getByRole('button',{name:'Prepare keyless scene assessment',exact:true}).click();
  await preview(page);await page.getByRole('button',{name:'Prepare reviewed creative handoff',exact:true}).click();
  await expect(page.getByRole('article',{name:'Reviewed creative handoff'})).toBeVisible();
});
test('lost attachment response recovers an opaque locator and withdrawal clears before a failed conversation read',async({page,request})=>{
  await create(page);await candidate(page);
  await page.route('**/api/campaign/intake/*/scene',async route=>{await route.fetch();await route.abort();},{times:1});
  await page.getByRole('button',{name:'Load original tutorial example',exact:true}).click();
  await expect(page.getByRole('button',{name:'Recover original brief request',exact:true})).toBeEnabled();
  const retained=await page.evaluate(()=>JSON.parse(sessionStorage.getItem('campaign-intake:pending-v1')!));
  expect(retained.body.action).toBe('recover');expect(JSON.stringify(retained)).not.toMatch(/Shorten the line|media_base64|cues|rights/);
  await page.reload();await page.getByRole('button',{name:'Recover original brief request',exact:true}).click();await send(page,'Show scenes.');
  await expect(page.getByLabel('Private tutorial preview',{exact:true})).toBeVisible();
  await page.route('**/api/campaign/intake/*?conversation=*',route=>route.fulfill({status:503,json:{error:'Authored read outage'}}),{times:1});
  await page.getByRole('button',{name:'Withdraw and erase this scene source',exact:true}).click();
  await expect(page.getByLabel('Private tutorial preview',{exact:true})).toHaveCount(0);
  await expect(page.getByText('Scene command saved.',{exact:false})).toBeVisible();
  const campaign=new URL(page.url()).searchParams.get('campaign');
  const saved=await (await request.get(endpoint+'/'+campaign,{headers})).json();
  expect(saved.draft.preparation_drafts.filter((a:any)=>a.kind==='scene_evidence')).toHaveLength(1);
  expect(JSON.stringify(saved.draft)).not.toContain('Shorten the line');
  expect((await state(request)).provider_calls).toBe(0);
});
test('independently attached media has an honest baseline and can receive an operator proposal',async({page,request})=>{
  await create(page);await candidate(page);
  const pane=page.getByRole('region',{name:'Scene evidence and creative handoff'});
  await pane.getByLabel('Source title',{exact:true}).fill('Independent tutorial');
  await pane.getByLabel('Permission or license reference',{exact:true}).fill('Owned authored fixture for private workflow checks.');
  await pane.getByLabel('I have permission for private analysis and preview',{exact:true}).check();
  await pane.getByLabel('A creative production brief may reference this source',{exact:true}).check();
  await pane.getByLabel('Source video · MP4, up to 3 MB',{exact:true}).setInputFiles('../../examples/scene-tutorial/tutorial.mp4');
  const vtt='WEBVTT\n\n00:00.000 --> 00:04.000\nSet an eight second clip.\n\n00:04.000 --> 00:12.000\nPRIVATE_SCENE_CANARY Fit narration voice to the clip and play together.\n\n00:12.000 --> 00:16.000\nPause at the completed timeline.\n';
  await pane.getByLabel('Timed transcript · WebVTT, up to 40 cues',{exact:true}).setInputFiles({name:'source.vtt',mimeType:'text/vtt',buffer:Buffer.from(vtt)});
  await pane.getByRole('button',{name:'Attach scene evidence',exact:true}).click();
  await expect(pane.getByText('Independent operator-supplied source.',{exact:false})).toBeVisible();
  expect(await page.evaluate(()=>JSON.stringify([localStorage,sessionStorage]))).not.toContain('PRIVATE_SCENE_CANARY');
  await pane.getByRole('button',{name:'Prepare keyless scene assessment',exact:true}).click();
  await expect(pane.getByText('No selectable moment is supported',{exact:false})).toBeVisible();
  await pane.getByText('Propose a window after reviewing the evidence',{exact:true}).click();
  await pane.getByLabel('First supporting cue',{exact:true}).selectOption('cue-2');await pane.getByLabel('Last supporting cue',{exact:true}).selectOption('cue-3');
  await pane.getByRole('button',{name:'Save operator scene proposal',exact:true}).click();
  await expect(pane.getByRole('article',{name:'Saved scene assessment'})).toContainText('operator proposal');
  await expect(pane.getByLabel('I previewed the moment and reviewed the task fit and interruption',{exact:true})).toBeEnabled();
  expect((await state(request)).provider_calls).toBe(0);
});

test('campaign-scoped model scene assessment recovers a lost response without another completion',async({page,request})=>{
  const mode=await (await request.get('/api/mode',{headers})).json();
  const proof={...headers,'Origin':'http://127.0.0.1:18769','X-Placement-Review':'campaign'};
  const knowledge=crypto.randomUUID().replaceAll('-','');
  expect((await request.post('/api/knowledge',{headers:proof,data:{action:'save',id:knowledge,expected_version:0,
    operation_id:crypto.randomUUID().replaceAll('-',''),store_id:mode.commandStore,title:'Voice product',kind:'product_note',text:'Generate and play narration for an eight-second clip.',source_url:''}})).ok()).toBe(true);
  expect((await request.post('/api/knowledge',{headers:proof,data:{action:'review',id:knowledge,expected_version:1,
    operation_id:crypto.randomUUID().replaceAll('-',''),store_id:mode.commandStore}})).ok()).toBe(true);
  await page.locator('.brief-heading summary').click();await page.getByLabel('Brief preparation',{exact:true}).selectOption('provider');
  await create(page);
  async function connect(reconnect=false){
    await page.locator('.intake-page').getByRole('button',{name:/^OpenRouter /}).click();const dialog=page.locator('.intake-page dialog');
    if(reconnect){await expect(dialog.getByText('Connected in this tab',{exact:true})).toBeVisible();await dialog.getByRole('button',{name:'Close OpenRouter account',exact:true}).click();return;}
    await dialog.getByRole('button',{name:'Use an existing key',exact:true}).click();
    await dialog.getByLabel(reconnect?'Original OpenRouter key':'OpenRouter key',{exact:true}).fill('fixture-openrouter-a-key-not-a-real-secret');
    await dialog.getByRole('button',{name:reconnect?'Reconnect original key':'Connect OpenRouter',exact:true}).click();
    if(!reconnect){await dialog.getByRole('button',{name:'Use Authored tool model',exact:true}).click();await expect(dialog.getByRole('status').filter({hasText:'Selected fixture/tool-model · Provider route checked'})).toBeVisible();}
    await expect(dialog.getByText('Connected in this tab',{exact:true})).toBeVisible();
    await dialog.getByRole('button',{name:'Close OpenRouter account',exact:true}).click();
  }
  await connect();await page.getByRole('button',{name:'Resume saved brief request',exact:true}).click();
  await expect(page.getByText('Proposed product task:',{exact:false})).toBeVisible();
  await original(page);
  const before=await state(request);
  await page.route('**/api/campaign/intake/*/run',async route=>{await route.fetch();await route.abort();},{times:1});
  await page.getByRole('button',{name:'Assess with campaign model',exact:true}).click();
  await expect(page.getByRole('button',{name:'Recover original brief request',exact:true})).toBeEnabled();
  expect((await state(request)).provider_calls).toBe(before.provider_calls+1);
  expect(await page.evaluate(()=>JSON.stringify([sessionStorage,localStorage]))).not.toContain('Shorten the line');
  await page.reload();await connect(true);
  await page.getByRole('button',{name:'Recover original brief request',exact:true}).click();
  await send(page,'Show scenes.');
  await expect(page.getByRole('article',{name:'Saved scene assessment'})).toContainText('model proposal');
  expect((await state(request)).provider_calls).toBe(before.provider_calls+1);
  await preview(page);
  await page.getByLabel('Refine this campaign',{exact:true}).fill('An unsent follow-up to keep.');
  await page.getByRole('button',{name:'Assess with campaign model',exact:true}).click();
  await expect.poll(async()=>(await state(request)).provider_calls).toBe(before.provider_calls+2);
  await expect(page.getByRole('button',{name:'Assess with campaign model',exact:true})).toBeEnabled();
  await expect(page.getByLabel('Refine this campaign',{exact:true})).toHaveValue('An unsent follow-up to keep.');
});

test('download checks current server state after a source is withdrawn elsewhere',async({page,request})=>{
  await create(page);await original(page);await page.getByRole('button',{name:'Prepare keyless scene assessment',exact:true}).click();await preview(page);
  await page.getByRole('button',{name:'Prepare reviewed creative handoff',exact:true}).click();
  await expect(page.getByRole('button',{name:'Download creative brief',exact:true})).toBeVisible();
  const campaign=new URL(page.url()).searchParams.get('campaign');
  const current=await (await request.get(endpoint+'/'+campaign,{headers})).json();
  const source=current.draft.preparation_drafts.find((x:any)=>x.kind==='scene_evidence');
  expect((await request.post(endpoint+'/'+campaign+'/scene',{headers:{...headers,Origin:'http://127.0.0.1:18769','X-Placement-Review':'campaign'},
    data:{action:'forget',evidence_id:source.id,operation_id:crypto.randomUUID().replaceAll('-',''),store_id:current.store_id,revision:current.draft.revision}})).ok()).toBe(true);
  let downloads=0;page.on('download',()=>downloads++);
  await page.getByRole('button',{name:'Download creative brief',exact:true}).click();
  await expect(page.getByRole('alert')).toContainText('campaign changed');
  await expect(page.getByLabel('Private tutorial preview',{exact:true})).toHaveCount(0);
  expect(downloads).toBe(0);
});

async function visualSource(page:any){
  await candidate(page);
  await page.getByLabel('Source title',{exact:true}).fill('Silent owned editing example');
  await page.getByLabel('Permission or license reference',{exact:true}).fill('Owned authored tutorial; private analysis and production reference permitted.');
  await page.getByLabel('I have permission for private analysis and preview',{exact:true}).check();
  await page.getByLabel('External model processing is permitted',{exact:true}).check();
  await page.getByLabel('A creative production brief may reference this source',{exact:true}).check();
  await page.getByLabel('Source video · MP4, up to 3 MB',{exact:true}).setInputFiles('../../examples/scene-tutorial/tutorial.mp4');
  await page.getByLabel('Use a visual window without supplied captions',{exact:true}).check();
  await page.getByLabel('Visual window start · seconds',{exact:true}).fill('4');
  await page.getByLabel('Visual window end · seconds',{exact:true}).fill('16');
  await page.getByLabel('Operator description of the visual window · not a transcript',{exact:true}).fill('PRIVATE_VISUAL_BROWSER_NOTE Silent editing application demonstration.');
  await page.getByRole('button',{name:'Attach scene evidence',exact:true}).click();
  await expect(page.getByText('Independent operator-supplied source.',{exact:false})).toBeVisible();
  await page.getByText('Propose a window after reviewing the evidence',{exact:true}).click();
  await page.getByLabel('First supporting cue',{exact:true}).selectOption('visual-1');
  await page.getByLabel('Last supporting cue',{exact:true}).selectOption('visual-1');
  await page.getByRole('button',{name:'Inspect selected moment',exact:true}).click();
  await expect(page.getByRole('article',{name:'Sampled scene evidence'}).getByRole('img')).toHaveCount(2);
  expect(await page.evaluate(()=>JSON.stringify([sessionStorage,localStorage]))).not.toContain('PRIVATE_VISUAL_BROWSER_NOTE');
}

test('visual-only evidence and reviewed asset references survive reopen and stale an old production brief',async({page,request},info)=>{
  await create(page);await visualSource(page);
  await page.getByRole('button',{name:'Save operator scene proposal',exact:true}).click();await preview(page);
  await openProduction(page);
  await page.getByLabel('Call to action',{exact:true}).fill('Generate and play a narration line.');
  await page.getByLabel('Destination reference · optional HTTPS URL',{exact:true}).fill('https://example.test/try');
  await page.getByRole('button',{name:'Add approved asset reference',exact:true}).click();
  await page.getByLabel('Asset name or library reference 1',{exact:true}).fill('Brand library / demonstration v1');
  await page.getByLabel('Fingerprint asset file 1 · stays on this device',{exact:true}).setInputFiles('../../examples/scene-tutorial/tutorial.mp4');
  await page.getByLabel('Approval reference 1',{exact:true}).fill('Authored brand approval for this exact demonstration version.');
  await page.getByLabel('Production rights reference 1',{exact:true}).fill('Owned illustration with production-reference permission.');
  await page.getByRole('button',{name:'Save production references',exact:true}).click();
  await expect(page.getByRole('button',{name:'Prepare reviewed creative handoff',exact:true})).toBeEnabled();
  await page.getByRole('button',{name:'Prepare reviewed creative handoff',exact:true}).click();
  await expect(page.getByRole('article',{name:'Reviewed creative handoff'})).toBeVisible();
  const downloaded=page.waitForEvent('download');await page.getByRole('button',{name:'Download creative brief',exact:true}).click();
  const handoff=JSON.parse(await readFile((await (await downloaded).path())!,'utf8'));
  expect(handoff.schema).toBe('creative-scene-handoff/v2');expect(handoff.scene.frame_ids).toEqual(['frame-1','frame-2']);
  expect(handoff.approved_production_assets[0].sha256).toMatch(/^[0-9a-f]{64}$/);
  expect(handoff.source_permissions.reference).toContain('Owned authored tutorial');
  expect(handoff.destination.url).toBe('https://example.test/try');expect(handoff.approval).toBe('unapproved_production_brief');
  await page.screenshot({path:'test-results/scene-completion-'+info.project.name+'.png',fullPage:true});
  await page.reload();await send(page,'Show shortlist.');
  await page.getByRole('button',{name:'Assess a scene · demoEdit001',exact:true}).click();
  await expect(page.getByRole('article',{name:'Sampled scene evidence'}).getByRole('img')).toHaveCount(2);
  await openProduction(page);
  const prepare=page.getByRole('button',{name:'Prepare reviewed creative handoff',exact:true});
  const download=page.getByRole('button',{name:'Download creative brief',exact:true});
  await expect(download).toBeEnabled();
  await page.getByLabel('Call to action',{exact:true}).fill('CTA B: try a different narration line.');
  await page.getByLabel('Destination reference · optional HTTPS URL',{exact:true}).fill('https://example.test/try-b');
  await page.getByLabel('Asset name or library reference 1',{exact:true}).fill('Approved asset B');
  await page.getByLabel('Approval reference 1',{exact:true}).fill('Approval B');
  await page.getByLabel('Production rights reference 1',{exact:true}).fill('Production rights B');
  await page.getByLabel('Production restrictions',{exact:true}).fill('Restrictions B');
  await expect(prepare).toBeDisabled();await expect(download).toBeDisabled();
  await expect(page.getByRole('status').filter({hasText:'Save or discard unsaved production references'})).toBeVisible();
  await page.screenshot({path:'test-results/scene-unsaved-'+info.project.name+'.png',fullPage:true});
  // A rejected save must preserve the edits and the export block.
  await page.route('**/api/campaign/intake/*/scene',route=>route.fulfill({status:400,json:{error:'Authored production save rejection'}}),{times:1});
  await page.getByRole('button',{name:'Save production references',exact:true}).click();
  await expect(page.getByText('Authored production save rejection',{exact:true})).toBeVisible();
  await expect(download).toBeDisabled();await expect(prepare).toBeDisabled();
  await expect(page.getByLabel('Call to action',{exact:true})).toHaveValue('CTA B: try a different narration line.');
  await page.getByRole('button',{name:'Recover original brief request',exact:true}).click();
  await expect(page.getByText('The original scene command has not been saved. Reattach or retry the intended action.',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Discard retained request',exact:true}).click();
  await expect(download).toBeDisabled();
  await page.getByRole('button',{name:'Save production references',exact:true}).click();
  await expect(download).toHaveCount(0);await expect(prepare).toBeEnabled();
  await prepare.click();await expect(download).toBeEnabled();
  async function exported(){const next=page.waitForEvent('download');await download.click();return JSON.parse(await readFile((await (await next).path())!,'utf8'));}
  const savedB=await exported();
  expect(savedB.cta).toBe('CTA B: try a different narration line.');expect(savedB.destination.url).toBe('https://example.test/try-b');
  expect(savedB.approved_production_assets[0]).toMatchObject({id:'Approved asset B',approval_reference:'Approval B',rights_reference:'Production rights B'});
  expect(savedB.production_restrictions).toBe('Restrictions B');
  await openProduction(page);
  await page.getByLabel('Call to action',{exact:true}).fill('Unsaved CTA C');
  await page.getByLabel('Destination reference · optional HTTPS URL',{exact:true}).fill('https://example.test/unsaved-c');
  await page.getByLabel('Production rights reference 1',{exact:true}).fill('Unsaved rights C');
  await page.getByRole('button',{name:'Remove asset reference 1',exact:true}).click();
  await expect(download).toBeDisabled();await expect(prepare).toBeDisabled();
  await page.getByRole('button',{name:'Discard production changes',exact:true}).click();
  await expect(download).toBeEnabled();
  await expect(page.getByLabel('Call to action',{exact:true})).toHaveValue(savedB.cta);
  await expect(page.getByLabel('Production rights reference 1',{exact:true})).toHaveValue('Production rights B');
  const discarded=await exported();
  expect(discarded.cta).toBe(savedB.cta);expect(discarded.destination).toEqual(savedB.destination);
  expect(discarded.approved_production_assets).toEqual(savedB.approved_production_assets);
  expect(JSON.stringify(discarded)).not.toMatch(/Unsaved CTA C|unsaved-c|Unsaved rights C/);
  expect((await state(request)).provider_calls).toBe(0);
});

test('concurrent production saves preserve the local draft until its own save or explicit discard',async({page,request},info)=>{
  test.setTimeout(60000);
  await create(page);await original(page);
  await page.getByRole('button',{name:'Prepare keyless scene assessment',exact:true}).click();await preview(page);
  await openProduction(page);
  await page.getByRole('button',{name:'Add approved asset reference',exact:true}).click();
  await page.getByLabel('Fingerprint asset file 1 · stays on this device',{exact:true}).setInputFiles('../../examples/scene-tutorial/tutorial.mp4');
  const fields=(label:string)=>({cta:'CTA '+label,url:'https://example.test/'+label.toLowerCase(),asset:'Asset '+label,approval:'Approval '+label,rights:'Rights '+label,restrictions:'Restrictions '+label});
  async function edit(label:string){const f=fields(label);
    for(const [name,value] of [['Call to action',f.cta],['Destination reference · optional HTTPS URL',f.url],['Asset name or library reference 1',f.asset],['Approval reference 1',f.approval],['Production rights reference 1',f.rights],['Production restrictions',f.restrictions]])await page.getByLabel(name,{exact:true}).fill(value);
  }
  async function matches(label:string){const f=fields(label);
    for(const [name,value] of [['Call to action',f.cta],['Destination reference · optional HTTPS URL',f.url],['Asset name or library reference 1',f.asset],['Approval reference 1',f.approval],['Production rights reference 1',f.rights],['Production restrictions',f.restrictions]])await expect(page.getByLabel(name,{exact:true})).toHaveValue(value);
  }
  await edit('A');await page.getByRole('button',{name:'Save production references',exact:true}).click();
  const prepare=page.getByRole('button',{name:'Prepare reviewed creative handoff',exact:true});
  await expect(prepare).toBeEnabled();
  await openProduction(page);
  const campaign=new URL(page.url()).searchParams.get('campaign');
  const proof={...headers,'Origin':'http://127.0.0.1:18769','X-Placement-Review':'campaign'};
  async function otherClient(label:string){
    const view=await (await request.get(endpoint+'/'+campaign,{headers})).json();
    const spec=view.draft.preparation_drafts.filter((a:any)=>a.kind==='creative_spec').at(-1);
    const f=fields(label);
    const response=await request.post(endpoint+'/'+campaign+'/scene',{headers:proof,data:{action:'configure_handoff',review_id:spec.review_id,
      operation_id:crypto.randomUUID().replaceAll('-',''),store_id:view.store_id,revision:view.draft.revision,
      specification:{...spec.specification,cta:f.cta,destination_url:f.url,restrictions:f.restrictions,
        asset_refs:[{...spec.specification.asset_refs[0],id:f.asset,approval_reference:f.approval,rights_reference:f.rights}]}}});
    expect(response.status()).toBe(200);return (await response.json()).draft.preparation_drafts.at(-1).id;
  }
  async function conflict(local:string,remote:string){
    await edit(local);const remoteId=await otherClient(remote);
    const refreshed=page.waitForResponse(r=>r.url().includes(endpoint+'/'+campaign+'?conversation=')&&r.request().method()==='GET');
    const rejected=page.waitForResponse(r=>r.url().endsWith('/scene')&&r.request().method()==='POST');
    await page.getByRole('button',{name:'Save production references',exact:true}).click();
    expect((await rejected).status()).toBe(409);expect((await refreshed).status()).toBe(200);
    await matches(local);await expect(prepare).toBeDisabled();
    await expect(page.getByRole('status').filter({hasText:'Save or discard unsaved production references'})).toBeVisible();
    const view=await (await request.get(endpoint+'/'+campaign,{headers})).json();
    expect(view.draft.preparation_drafts.filter((a:any)=>a.kind==='creative_spec').at(-1).id).toBe(remoteId);
    await page.getByRole('button',{name:'Recover original brief request',exact:true}).click();
    await expect(page.getByText('The original scene command has not been saved. Reattach or retry the intended action.',{exact:true})).toBeVisible();
    await matches(local);await page.getByRole('button',{name:'Discard retained request',exact:true}).click();
    await expect(prepare).toBeDisabled();await matches(local);
  }
  async function exported(label:string){
    await prepare.click();const next=page.waitForEvent('download');await page.getByRole('button',{name:'Download creative brief',exact:true}).click();
    const handoff=JSON.parse(await readFile((await (await next).path())!,'utf8'));const f=fields(label);
    expect(handoff.cta).toBe(f.cta);expect(handoff.destination.url).toBe(f.url);
    expect(handoff.production_restrictions).toBe(f.restrictions);
    expect(handoff.approved_production_assets[0]).toMatchObject({id:f.asset,approval_reference:f.approval,rights_reference:f.rights});
  }
  await conflict('B','C');
  await page.screenshot({path:'test-results/scene-conflict-'+info.project.name+'.png',fullPage:true});
  await page.getByRole('button',{name:'Save production references',exact:true}).click();
  await expect(prepare).toBeEnabled();await matches('B');
  await expect(page.getByRole('button',{name:'Discard production changes',exact:true})).toHaveCount(0);
  await exported('B');
  await openProduction(page);
  await conflict('D','E');
  await page.getByRole('button',{name:'Discard production changes',exact:true}).click();
  await matches('E');await expect(prepare).toBeEnabled();await exported('E');
  // A removed asset's delayed fingerprint must not recreate a draft after our save is acknowledged.
  await openProduction(page);
  // The download starts before the conversation refresh replaces the disabled asset inputs.
  const assetFile=page.getByLabel('Fingerprint asset file 1 · stays on this device',{exact:true});
  await expect(assetFile).toBeEnabled();
  await page.evaluate(()=>{
    const digest=crypto.subtle.digest.bind(crypto.subtle);
    crypto.subtle.digest=(...args)=>{
      const result=digest(...args);(window as any).sceneHashWaiting=true;
      return new Promise<ArrayBuffer>((resolve,reject)=>{(window as any).releaseSceneHash=()=>result.then(resolve,reject);});
    };
  });
  await assetFile.setInputFiles('../../examples/scene-tutorial/tutorial.mp4');
  await expect.poll(()=>page.evaluate(()=>(window as any).sceneHashWaiting)).toBe(true);
  await page.getByRole('button',{name:'Remove asset reference 1',exact:true}).click();
  await page.getByRole('button',{name:'Save production references',exact:true}).click();
  await expect(prepare).toBeEnabled();
  await page.evaluate(async()=>{await (window as any).releaseSceneHash();await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));});
  await expect(page.getByRole('button',{name:'Discard production changes',exact:true})).toHaveCount(0);
  await expect(page.getByLabel('Asset name or library reference 1',{exact:true})).toHaveCount(0);
  await expect(prepare).toBeEnabled();
  expect((await state(request)).provider_calls).toBe(0);
});

test('qualified image fixture uses the existing foreground ledger and recovers without another completion',async({page,request})=>{
  const credentialRequests:{url:string;key?:string;handle?:string}[]=[];
  page.on('request',r=>{const h=r.headers();if(h['x-openrouter-key']||h['x-openrouter-handle'])credentialRequests.push({url:r.url(),key:h['x-openrouter-key'],handle:h['x-openrouter-handle']});});
  await request.post('/__test/scene-vision',{headers});
  const mode=await (await request.get('/api/mode',{headers})).json();
  const proof={...headers,'Origin':'http://127.0.0.1:18769','X-Placement-Review':'campaign'};
  const knowledge=crypto.randomUUID().replaceAll('-','');
  await request.post('/api/knowledge',{headers:proof,data:{action:'save',id:knowledge,expected_version:0,
    operation_id:crypto.randomUUID().replaceAll('-',''),store_id:mode.commandStore,title:'Voice product',kind:'product_note',text:'Generate and play narration for an eight-second clip.',source_url:''}});
  await request.post('/api/knowledge',{headers:proof,data:{action:'review',id:knowledge,expected_version:1,
    operation_id:crypto.randomUUID().replaceAll('-',''),store_id:mode.commandStore}});
  await page.reload();await page.locator('.brief-heading summary').click();await page.getByLabel('Brief preparation',{exact:true}).selectOption('provider');await create(page);
  async function connect(reconnect=false){
    await page.locator('.intake-page').getByRole('button',{name:/^OpenRouter /}).click();const dialog=page.locator('.intake-page dialog');
    if(reconnect){await expect(dialog.getByText('Connected in this tab',{exact:true})).toBeVisible();await dialog.getByRole('button',{name:'Close OpenRouter account',exact:true}).click();return;}
    await dialog.getByRole('button',{name:'Use an existing key',exact:true}).click();
    await dialog.getByLabel(reconnect?'Original OpenRouter key':'OpenRouter key',{exact:true}).fill('fixture-openrouter-a-key-not-a-real-secret');
    await dialog.getByRole('button',{name:reconnect?'Reconnect original key':'Connect OpenRouter',exact:true}).click();
    if(!reconnect){await dialog.getByRole('button',{name:'Use Authored vision model',exact:true}).click();await expect(dialog.getByRole('status').filter({hasText:'Selected google/gemini-2.5-flash'})).toBeVisible();}
    await expect(dialog.getByText('Connected in this tab',{exact:true})).toBeVisible();await dialog.getByRole('button',{name:'Close OpenRouter account',exact:true}).click();
  }
  await connect();await page.getByRole('button',{name:'Resume saved brief request',exact:true}).click();
  await expect(page.getByText('Proposed product task:',{exact:false})).toBeVisible();await visualSource(page);
  const before=(await state(request)).provider_calls;
  let upstream:{status:number;body:unknown}|undefined;
  await page.route('**/api/campaign/intake/*/run',async route=>{const response=await route.fetch();upstream={status:response.status(),body:await response.json()};await route.abort();},{times:1});
  await page.getByRole('button',{name:'Assess sampled frames with campaign model',exact:true}).click();
  await expect(page.getByRole('button',{name:'Recover original brief request',exact:true})).toBeEnabled();
  expect(upstream?.status,JSON.stringify(upstream?.body)).toBe(200);
  expect((await state(request)).provider_calls).toBe(before+1);
  const retained=await page.evaluate(()=>sessionStorage.getItem('campaign-intake:pending-v1'));
  expect(retained).not.toContain('image/jpeg');expect(retained).not.toContain('PRIVATE_VISUAL_BROWSER_NOTE');
  await page.reload();await connect(true);await page.getByRole('button',{name:'Recover original brief request',exact:true}).click();await send(page,'Show scenes.');
  await expect(page.getByRole('article',{name:'Saved scene assessment'})).toContainText('Sampled-frame proposal');
  expect((await state(request)).provider_calls).toBe(before+1);
  expect(credentialRequests.filter(r=>r.key)).toHaveLength(1);
  expect(credentialRequests.find(r=>r.key)?.url).toMatch(/\/openrouter\/connect$/);
  expect(credentialRequests.some(r=>r.handle&&r.url.endsWith('/openrouter/status'))).toBe(true);
  await preview(page);
});
