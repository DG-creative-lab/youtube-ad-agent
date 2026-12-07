import {test,expect} from '@playwright/test';
const headers={'X-Local-Operator':'authored-browser-operator'};
async function send(page:any,text:string){
  await page.getByLabel('Refine this campaign',{exact:true}).fill(text);
  await page.getByRole('button',{name:'Send brief message',exact:true}).click();
  await expect(page.getByLabel('Refine this campaign',{exact:true})).toHaveValue('');
}
async function state(request:any){return (await request.get('/__test/state',{headers})).json();}
test.beforeEach(async({page,request})=>{
  await request.post('/__test/reset',{headers});
  await page.goto('/brief#operator=authored-browser-operator');
  await page.getByLabel('Campaign brief',{exact:true}).fill('Generate and play voice narration for an 8 second video clip. Country: GB; language: English');
  await page.getByRole('button',{name:'Send brief message',exact:true}).click();
  await expect(page).toHaveURL(/campaign=campaign-/);
  const campaign=new URL(page.url()).searchParams.get('campaign');
  expect((await request.post('/__test/configure-metadata?campaign='+campaign+'&search=1',{headers})).ok()).toBe(true);
  await page.reload();
  await expect(page.getByLabel('Refine this campaign',{exact:true})).toBeVisible();
});
test('saved brief discovers real-shaped candidates without seed links and recovers a lost acknowledgement once',async({page,request},info)=>{
  await page.route('**/api/campaign/intake/*/shortlist',async route=>{await route.fetch();await route.abort();},{times:1});
  await page.getByLabel('Refine this campaign',{exact:true}).fill('Can you find relevant videos for this brief?');
  await page.getByRole('button',{name:'Send brief message',exact:true}).click();
  await expect(page.getByRole('button',{name:'Recover original brief request',exact:true})).toBeEnabled();
  const before=await state(request);
  await page.reload();
  await page.getByRole('button',{name:'Recover original brief request',exact:true}).click();
  await expect(page.getByText('Saved 2 retrieved candidates',{exact:true})).toBeVisible();
  expect((await state(request)).metadata_calls).toBe(2);
  expect((await state(request)).counts.campaign_revisions).toBe(before.counts.campaign_revisions);
  await send(page,'Show shortlist.');
  const receipt=page.getByRole('article',{name:'Saved shortlist receipt'}).first();
  await expect(receipt.getByText('Discovery query:',{exact:false})).toContainText('Country: GB. Language: en.');
  await expect(receipt.getByText('Discovery query:',{exact:false})).toContainText('Editable query baseline');
  await expect(receipt.getByText('Retrieved via:',{exact:false}).first()).toContainText('Search:');
  await expect(receipt.getByText('Lookup bounds:',{exact:false})).toBeVisible();
  await expect(receipt.getByRole('link',{name:'YouTube metadata source'})).toHaveAttribute('href','https://www.youtube.com/');
  expect(await receipt.getByRole('img',{name:'YouTube',exact:true}).evaluate(img=>(img as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  await expect(receipt.getByText('Independent rules baseline:',{exact:false})).toHaveCount(0);
  expect((await state(request)).metadata_persisted).toBe(false);
  expect(await page.evaluate(()=>JSON.stringify([sessionStorage,localStorage]))).not.toMatch(/API_CANARY|apiFound001|secondApi01/);
  const rect=await page.getByRole('button',{name:'Send brief message',exact:true}).boundingBox();
  expect(rect!.y+rect!.height).toBeLessThanOrEqual(page.viewportSize()!.height);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/brief-discovery-'+info.project.name+'.png',fullPage:true});
  await send(page,'Country: DE; language: German');
  await expect(receipt.getByText('The brief or its reviewed sources changed;',{exact:false})).toBeVisible();
  await send(page,'Find videos for this brief.');
  const campaign=new URL(page.url()).searchParams.get('campaign');
  const saved=await (await request.get('/api/campaign/intake/'+campaign,{headers})).json();
  expect(saved.draft.preparation_drafts.at(-1).discovery_plan.country).toBe('DE');
  expect(saved.draft.preparation_drafts.at(-1).discovery_plan.language).toBe('de');
  // The changed search dispatches; unchanged video IDs reuse their fresh metadata.
  expect((await state(request)).metadata_calls).toBe(3);
  expect(saved.draft.preparation_drafts.at(-1).result.usage.cache_hits).toBe(1);
});
test('query and scope overrides are explicit and credential-like query text is cleared before retention',async({page,request})=>{
  await page.locator('#draft-heading').click();
  await page.getByText('Discovery settings · query, country and language',{exact:true}).click();
  const query=page.getByLabel('Discovery query override',{exact:true});
  await query.fill('AIza'+'a'.repeat(35));
  await expect(query).toHaveValue('');
  expect(await page.evaluate(()=>sessionStorage.getItem('campaign-intake:pending-v1'))).toBeNull();
  expect((await state(request)).metadata_calls).toBe(0);
  await query.fill('editing narration timing tutorial');
  await page.getByLabel('Discovery country override',{exact:true}).fill('US');
  await page.getByLabel('Discovery language override',{exact:true}).fill('en');
  await send(page,'Find videos for this brief.');
  const campaign=new URL(page.url()).searchParams.get('campaign');
  const saved=await (await request.get('/api/campaign/intake/'+campaign,{headers})).json();
  expect(saved.draft.preparation_drafts.at(-1).discovery_plan).toMatchObject({query:'editing narration timing tutorial',country:'US',language:'en',query_source:'explicit_request'});
  expect((await state(request)).metadata_calls).toBe(2);
});
test('brief-led discovery keeps the authored keyless source explicit',async({page,request})=>{
  await page.locator('#draft-heading').click();
  await page.getByLabel('Shortlist evidence source',{exact:true}).selectOption('authored_fixture');
  await send(page,'Find videos for this brief.');
  await expect(page.getByText('Saved 2 authored candidates',{exact:true})).toBeVisible();
  await send(page,'Show shortlist.');
  await expect(page.getByRole('link',{name:'YouTube metadata source'})).toHaveCount(0);
  expect((await state(request)).metadata_calls).toBe(0);
  expect((await state(request)).provider_calls).toBe(0);
});

test('unconnected credential-shaped discovery inputs never enter pending storage',async({page,request})=>{
  await page.locator('#draft-heading').click();
  await page.getByText('Discovery settings · query, country and language',{exact:true}).click();
  const query=page.getByLabel('Discovery query override',{exact:true});
  const credential='sk-or-v1-'+'a'.repeat(32);
  await query.fill(credential);
  await expect(query).toHaveValue('');
  await expect(page.getByRole('alert')).toHaveText('Keep provider credentials in their private configuration.');
  for(const label of ['Discovery country override','Discovery language override']) {
    const field=page.getByLabel(label,{exact:true});
    await field.fill('sk-'+'b'.repeat(16));
    await expect(field).toHaveValue('');
  }
  expect((await state(request)).metadata_calls).toBe(0);
  await page.getByLabel('Refine this campaign',{exact:true}).fill('Find videos for this brief.');
  await page.getByRole('button',{name:'Send brief message',exact:true}).click();
  await expect.poll(()=>page.evaluate(()=>sessionStorage.getItem('campaign-intake:pending-v1')??'')).not.toContain(credential);
  await expect(query).toHaveValue('');
  expect(await page.evaluate(()=>JSON.stringify([sessionStorage,localStorage]))).not.toContain(credential);
  const campaign=new URL(page.url()).searchParams.get('campaign');
  expect(JSON.stringify(await (await request.get('/api/campaign/intake/'+campaign,{headers})).json())).not.toContain(credential);
  expect((await state(request)).provider_calls).toBe(0);
});

test('reload clears an unsafe discovery command retained by an older client',async({page,request})=>{
  const credential='sk-or-v1-'+'c'.repeat(32);
  await page.evaluate(secret=>{
    sessionStorage.setItem('campaign-intake:pending-v1',JSON.stringify({sourceStore:'authored',campaign:new URL(location.href).searchParams.get('campaign'),kind:'shortlist',body:{request:'Find videos for this brief.',discovery:{query:secret}}}));
  },credential);
  await page.reload();
  await expect(page.getByLabel('Refine this campaign',{exact:true})).toBeEnabled();
  expect(await page.evaluate(()=>sessionStorage.getItem('campaign-intake:pending-v1'))).toBeNull();
  await expect(page.getByRole('button',{name:'Recover original brief request',exact:true})).toHaveCount(0);
  expect((await state(request)).metadata_calls).toBe(0);
  expect((await state(request)).provider_calls).toBe(0);
});
