import {test,expect} from '@playwright/test';
const headers={'X-Local-Operator':'authored-browser-operator'};
const title='API_CANARY_TITLE_NEVER_IN_DB';
const lookup='Shortlist https://youtu.be/userVideo01 @public-example';
async function send(page:any,text:string){
  await page.getByRole('textbox').fill(text);
  await page.getByRole('button',{name:'Send brief message',exact:true}).click();
  await expect(page.getByRole('textbox')).toHaveValue('');
}
test.beforeEach(async({page,request})=>{
  await request.post('/__test/reset',{headers});
  await page.goto('/brief#operator=authored-browser-operator');
  await send(page,'Generate and play narration for an 8 second clip.');
  const campaign=new URL(page.url()).searchParams.get('campaign');
  expect((await request.post('/__test/configure-metadata?campaign='+campaign,{headers})).ok()).toBe(true);
  await page.reload();
  await expect(page.getByText('Shortlists: live YouTube metadata · read only.',{exact:true})).toBeVisible();
});
async function state(request:any){return (await request.get('/__test/state',{headers})).json();}
for(const [kind,source,calls,expected] of [['raw video ID','userVideo01',1,'userVideo01'],['raw channel ID','UC'+'B'.repeat(22),3,'apiFound001'],['Unicode handle','@日本語',3,'apiFound001']] as const)
test(kind+' uses supplied-source lookup with v1 scope',async({page,request})=>{
  const posted=page.waitForRequest(r=>r.url().endsWith('/shortlist')&&r.method()==='POST');
  await send(page,'Find videos '+source);
  await expect(page.getByText('Saved 1 retrieved candidates',{exact:true})).toBeVisible();
  const body=(await posted).postDataJSON();
  expect(body.discovery).toBeUndefined();
  expect(body.request).toBe('Find videos '+source);
  const campaign=new URL(page.url()).searchParams.get('campaign');
  const saved=await (await request.get('/api/campaign/intake/'+campaign,{headers})).json();
  expect(saved.metadata_capability.search_enabled).toBe(false);
  expect(saved.draft.preparation_drafts.at(-1).result.candidates.map((x:any)=>x.video_id)).toContain(expected);
  expect((await state(request)).metadata_calls).toBe(calls);
  expect((await state(request)).provider_calls).toBe(0);
  await page.reload();
  await expect(page.getByText('Saved 1 retrieved candidates',{exact:true})).toBeVisible();
  expect((await state(request)).metadata_calls).toBe(calls);
});
for(const lost of [false,true])test('configured metadata lookup, replay, refresh and forget '+(lost?'with lost responses':'normally'),async({page,request},info)=>{
  if(lost)await page.route('**/api/campaign/intake/*/shortlist',async route=>{await route.fetch();await route.abort();},{times:1});
  await page.getByRole('textbox').fill(lookup);
  await page.getByRole('button',{name:'Send brief message',exact:true}).click();
  if(lost){
    await expect(page.getByRole('button',{name:'Recover original brief request',exact:true})).toBeEnabled();
    const before=await state(request);
    await page.reload();
    await page.getByRole('button',{name:'Recover original brief request',exact:true}).click();
    await expect(page.getByRole('textbox')).toHaveValue('');
    expect((await state(request)).counts.campaign_revisions).toBe(before.counts.campaign_revisions);
  }
  await expect(page.getByText('Saved 2 retrieved candidates',{exact:true})).toBeVisible();
  expect((await state(request)).metadata_calls).toBe(3);
  await send(page,'Show shortlist.');
  const receipt=page.getByRole('article',{name:'Saved shortlist receipt'}).first();
  await expect(receipt.getByRole('heading',{name:title}).first()).toBeVisible();
  await expect(receipt.getByRole('link',{name:'Open on YouTube'}).first()).toHaveAttribute('href','https://www.youtube.com/watch?v=userVideo01');
  await expect(receipt.getByText('Independent rules baseline:',{exact:false})).toHaveCount(0);
  if(!lost)await page.screenshot({path:'test-results/live-metadata-available-'+info.project.name+'.png',fullPage:true});
  expect(await page.evaluate(()=>JSON.stringify([sessionStorage,localStorage]))).not.toMatch(/API_CANARY|apiFound001|AIza/);
  expect((await state(request)).metadata_persisted).toBe(false);
  await page.reload();
  await expect(page.getByText('Saved 2 retrieved candidates',{exact:true})).toBeVisible();
  expect((await state(request)).metadata_calls).toBe(3);
  await request.post('/__test/refresh-metadata',{headers});
  await send(page,'Show shortlist.');
  await page.getByRole('textbox').fill('Unsent correction');
  await receipt.getByRole('button',{name:'Refresh this shortlist',exact:true}).click();
  await expect(page.getByRole('textbox')).toBeEnabled();
  await expect(page.getByRole('textbox')).toHaveValue('Unsent correction');
  expect((await state(request)).metadata_calls).toBe(6);
  await send(page,'Show shortlist.');
  await expect(receipt.getByRole('heading',{name:'API_REFRESHED_TITLE'}).first()).toBeVisible();
  if(lost)await page.route('**/api/campaign/intake/*/shortlist/forget',async route=>{await route.fetch();await route.abort();},{times:1});
  await receipt.getByRole('button',{name:"Forget this campaign's live metadata",exact:true}).click();
  if(lost){
    await expect(page.getByRole('button',{name:'Recover original brief request',exact:true})).toBeEnabled();
    await page.reload();
    await page.getByRole('button',{name:'Recover original brief request',exact:true}).click();
  }
  await expect(receipt.getByText('Saved live shortlist reference',{exact:true})).toBeVisible();
  await expect(page.getByRole('heading',{name:'API_REFRESHED_TITLE'})).toHaveCount(0);
  expect((await state(request)).metadata_calls).toBe(6);
  expect((await state(request)).metadata_persisted).toBe(false);
  const rect=await page.getByRole('button',{name:'Send brief message',exact:true}).boundingBox();
  expect(rect!.y+rect!.height).toBeLessThanOrEqual(page.viewportSize()!.height);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/live-metadata-'+info.project.name+'-'+lost+'.png',fullPage:true});
});
test('restart and expiry never turn an unavailable reference into an empty success or an implicit lookup',async({page,request})=>{
  await send(page,lookup);
  await request.post('/__test/restart-metadata',{headers});
  await page.reload();
  await expect(page.getByText('Saved live shortlist reference',{exact:true})).toBeVisible();
  await expect(page.getByText('Saved 0 retrieved candidates',{exact:true})).toHaveCount(0);
  expect((await state(request)).metadata_calls).toBe(3);
  await send(page,'Refresh shortlist.');
  await expect(page.getByText('Saved 2 retrieved candidates',{exact:true})).toBeVisible();
  expect((await state(request)).metadata_calls).toBe(6);
  await request.post('/__test/expire-metadata',{headers});
  await page.reload();
  await expect(page.getByText('Saved live shortlist reference',{exact:true}).first()).toBeVisible();
  expect((await state(request)).metadata_calls).toBe(6);
});
test('browser expires displayed payload without a server lookup and rejects pasted Google keys',async({page,request})=>{
  await send(page,lookup);
  await send(page,'Show shortlist.');
  await expect(page.getByRole('heading',{name:title}).first()).toBeVisible();
  await page.evaluate(()=>{const original=Date.now;Date.now=()=>original()+3601000;window.dispatchEvent(new Event('focus'));});
  await expect(page.getByRole('heading',{name:title})).toHaveCount(0);
  await expect(page.getByText('Saved live shortlist reference',{exact:true})).toBeVisible();
  expect((await state(request)).metadata_calls).toBe(3);
  await page.getByRole('textbox').fill('AIza'+'a'.repeat(35));
  await expect(page.getByRole('textbox')).toHaveValue('');
  expect(await page.evaluate(()=>sessionStorage.getItem('campaign-intake:pending-v1'))).toBeNull();
  expect((await state(request)).metadata_calls).toBe(3);
});

test('acknowledged forget clears metadata even when reloading the selected conversation fails',async({page,request})=>{
  await send(page,lookup);
  await send(page,'Show shortlist.');
  const campaign=new URL(page.url()).searchParams.get('campaign');
  const url=page.url();
  const saved=await (await request.get('/api/campaign/intake/'+campaign,{headers})).json();
  const receipt=page.getByRole('article',{name:'Saved shortlist receipt'}).first();
  await expect(receipt.getByRole('heading',{name:title}).first()).toBeVisible();
  await expect(receipt.getByText('API_CANARY_DESCRIPTION_NEVER_IN_DB',{exact:false})).toHaveCount(2);
  // The deletion reaches the real server. Only the subsequent pinned-history read fails.
  const reading=Promise.withResolvers<void>(),failRead=Promise.withResolvers<void>();
  await page.route('**/api/campaign/intake/*?conversation=*',async route=>{
    reading.resolve();
    await failRead.promise;
    await route.fulfill({status:503,json:{error:'Authored conversation read failure'}});
  });
  await page.getByRole('textbox').fill('Keep this unsent correction');
  await receipt.getByRole('button',{name:"Forget this campaign's live metadata",exact:true}).click();
  await reading.promise;
  try {
    await expect(page.getByRole('heading',{name:title})).toHaveCount(0);
    await expect(page.getByText('API_CANARY_DESCRIPTION_NEVER_IN_DB',{exact:false})).toHaveCount(0);
    await expect(receipt.getByText('Saved live shortlist reference',{exact:true})).toBeVisible();
    expect(await page.evaluate(()=>sessionStorage.getItem('campaign-intake:pending-v1'))).toBeNull();
  } finally {failRead.resolve();}
  await expect(page.getByRole('alert')).toContainText('Live metadata was forgotten.');
  await expect(page.getByRole('heading',{name:title})).toHaveCount(0);
  await expect(page.getByText('API_CANARY_DESCRIPTION_NEVER_IN_DB',{exact:false})).toHaveCount(0);
  await expect(page.getByRole('textbox')).toBeEnabled();
  await expect(receipt.getByText('Saved live shortlist reference',{exact:true})).toBeVisible();
  await expect(page.getByRole('textbox')).toHaveValue('Keep this unsent correction');
  await expect(page.getByRole('button',{name:'Recover original brief request',exact:true})).toHaveCount(0);
  expect(await page.evaluate(()=>sessionStorage.getItem('campaign-intake:pending-v1'))).toBeNull();
  expect(page.url()).toBe(url);
  const deleted=await (await request.get('/api/campaign/intake/'+campaign,{headers})).json();
  expect(deleted.draft.preparation_drafts.at(-1).availability).toBe('deleted');
  expect(deleted.draft.revision).toBe(saved.draft.revision);
  expect(deleted.conversation).toEqual(saved.conversation);
  expect((await state(request)).metadata_calls).toBe(3);
  await page.unroute('**/api/campaign/intake/*?conversation=*');
  await page.reload();
  await expect(receipt.getByText('Saved live shortlist reference',{exact:true})).toBeVisible();
  await expect(page.getByRole('heading',{name:title})).toHaveCount(0);
  expect((await state(request)).metadata_calls).toBe(3);
});
