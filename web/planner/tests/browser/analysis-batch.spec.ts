import {test,expect} from '@playwright/test';
import {readFile} from 'node:fs/promises';
const headers={'X-Local-Operator':'authored-browser-operator'};
async function state(request:any){return(await request.get('/__test/state',{headers})).json();}
async function setup(page:any,request:any){
  await request.post('/__test/reset',{headers});await request.post('/__test/scene-video',{headers});
  await page.route('https://www.youtube-nocookie.com/**',r=>r.fulfill({contentType:'text/html',body:'Authored playback placeholder'}));
  await page.goto('/brief#operator=authored-browser-operator');
  await page.getByLabel('Campaign brief',{exact:true}).fill('Generate and play narration for an 8 second clip.');
  await page.getByRole('button',{name:'Send brief message',exact:true}).click();await expect(page).toHaveURL(/campaign=campaign-/);
  await page.getByLabel('Refine this campaign',{exact:true}).fill('Find videos for this brief.');
  await page.getByRole('button',{name:'Send brief message',exact:true}).click();
  await expect(page.getByText('Saved 2 authored candidates',{exact:true})).toBeVisible();
  await page.locator('.intake-page').getByRole('button',{name:/^OpenRouter /}).click();
  const dialog=page.locator('.intake-page dialog');await dialog.getByRole('button',{name:'Use an existing key',exact:true}).click();
  await dialog.getByLabel('OpenRouter key',{exact:true}).fill('fixture-openrouter-a-key-not-a-real-secret');
  await dialog.getByRole('button',{name:'Connect OpenRouter',exact:true}).click();
  await expect(dialog.getByRole('button',{name:'Disconnect',exact:true})).toBeVisible();
  await dialog.getByRole('button',{name:'Close OpenRouter account',exact:true}).click();
  const batch=page.getByRole('region',{name:'Batch video analysis',exact:true});
  await batch.locator('summary').click();
  await batch.getByRole('button',{name:'Prepare analysis plan',exact:true}).click();
  await expect(batch.getByText('Analysis plan · planned',{exact:true})).toBeVisible();
  return batch;
}
async function authorize(batch:any){
  await batch.getByLabel('Batch source-use reference',{exact:true}).fill('Authored public-set analysis attestation; no ownership asserted.');
  await batch.getByLabel('I confirm this exact public set may be processed by Gemini for this campaign and referenced in a creative brief',{exact:true}).check();
  await batch.getByRole('button',{name:'Authorize this analysis plan',exact:true}).click();
  await expect(batch.getByText('Analysis plan · authorized',{exact:true})).toBeVisible();
}
test('shortlist → inspect fixed population → authorize aggregate allowance → scan → review and exact handoff',async({page,request},info)=>{
  const batch=await setup(page,request);expect((await state(request)).provider_calls).toBe(0);
  await expect(batch).toContainText('Retrieved 2 · eligible 2 · selected 2');await expect(batch).toContainText('Conservative total: US$2.00');
  const criteria=batch.getByLabel('Scene suitability criteria',{exact:true});await criteria.locator('summary').click();
  await expect(criteria).toContainText('youtube-scene-suitability/v1');await expect(criteria).toContainText('Unknown currency remains visible');
  await authorize(batch);expect((await state(request)).provider_calls).toBe(0);
  await batch.getByRole('button',{name:'Run remaining approved videos',exact:true}).click();
  await expect(batch.getByText('Analysis plan · complete',{exact:true})).toBeVisible();
  await expect(batch).toContainText('Analyzed 2 · selected videos not evaluated 0');expect((await state(request)).provider_calls).toBe(2);
  await batch.screenshot({path:`test-results/analysis-batch-${info.project.name}.png`});
  await batch.getByRole('button',{name:'Review moments · demoEdit001',exact:true}).click();
  await page.getByLabel('Video scene proposal',{exact:true}).selectOption({label:'Proposal 1 · match · 4s'});
  await page.getByRole('button',{name:'Go to proposed moment',exact:true}).click();
  await expect(page.getByTitle('Publisher YouTube playback')).toHaveAttribute('src',/start=4&end=16/);
  await page.getByLabel('I previewed the moment and reviewed the task fit and interruption',{exact:true}).check();
  await page.getByRole('button',{name:'Select this moment',exact:true}).click();
  await page.getByRole('button',{name:'Prepare reviewed creative handoff',exact:true}).click();
  const download=page.waitForEvent('download');await page.getByRole('button',{name:'Download creative brief',exact:true}).click();
  const exported=JSON.parse(await readFile((await(await download).path())!,'utf8'));
  expect(exported.source_url).toBe('https://www.youtube.com/watch?v=demoEdit001');expect(exported.scene).toMatchObject({start_ms:4000,end_ms:16000});
  expect(exported.analysis_rubric.version).toBe('youtube-scene-suitability/v1');expect(exported.analysis_rubric.sha256).toMatch(/^[a-f0-9]{64}$/);
  expect(exported.approval).toBe('unapproved_production_brief');expect((await state(request)).provider_calls).toBe(2);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});
test('lost child response reloads and recovers that original only, then continues the remaining approved video',async({page,request})=>{
  const batch=await setup(page,request);await authorize(batch);
  await page.route('**/analysis',async route=>{await route.fetch();await route.abort();},{times:1});
  await batch.getByRole('button',{name:'Run remaining approved videos',exact:true}).click();
  await expect(batch.getByRole('button',{name:'Recover original batch operation',exact:true})).toBeEnabled();
  expect((await state(request)).provider_calls).toBe(1);
  const retained=await page.evaluate(()=>Object.keys(sessionStorage).filter(k=>k.startsWith('campaign-analysis:')).map(k=>sessionStorage.getItem(k)).join(''));
  expect(retained).not.toContain('demoEdit');expect(retained).not.toContain('https://');expect(retained).not.toContain('fixture-openrouter');
  await page.reload();await page.getByRole('button',{name:'Recover original batch operation',exact:true}).click();
  await expect(page.getByRole('button',{name:'Recover original batch operation',exact:true})).toHaveCount(0);
  expect((await state(request)).provider_calls).toBe(1);
  await page.getByRole('button',{name:'Run remaining approved videos',exact:true}).click();
  await expect(page.getByText('Analysis plan · complete',{exact:true})).toBeVisible();expect((await state(request)).provider_calls).toBe(2);
});
test('known credentials cannot enter consent; cancellation prevents a delayed response from starting the next video',async({page,request})=>{
  const batch=await setup(page,request),field=batch.getByLabel('Batch source-use reference',{exact:true});
  const handle=await page.evaluate(()=>{const key=Object.keys(sessionStorage).find(k=>k.includes('campaign-brief-openrouter:')&&k.endsWith('server_credential'))!;return JSON.parse(sessionStorage.getItem(key)!).handle;});
  for(const secret of [handle,'sk-or-v1-'+ 'a'.repeat(30)]){await field.fill(secret);await expect(field).toHaveValue('');}
  await authorize(batch);
  let release!:()=>void;const held=new Promise<void>(r=>{release=r;});let fetched!:()=>void;const ready=new Promise<void>(r=>{fetched=r;});
  await page.route('**/analysis',async route=>{const response=await route.fetch();fetched();await held;await route.fulfill({response});},{times:1});
  await batch.getByRole('button',{name:'Run remaining approved videos',exact:true}).click();await ready;
  await batch.getByRole('button',{name:'Cancel analysis batch',exact:true}).click();
  await expect(batch.getByText('Analysis plan · cancelled',{exact:true})).toBeVisible();release();
  await page.reload();await expect(page.getByText('Analysis plan · cancelled',{exact:true})).toBeVisible();
  expect((await state(request)).provider_calls).toBe(1);
});
