import {test,expect} from '@playwright/test';
const headers={'X-Local-Operator':'authored-browser-operator'},endpoint='/api/campaign/intake';
async function state(request:any){return (await request.get('/__test/state',{headers})).json();}
async function send(page:any,text:string){await page.getByLabel('Refine this campaign',{exact:true}).fill(text);await page.getByRole('button',{name:'Send brief message',exact:true}).click();}
async function campaign(page:any,request:any){
  await request.post('/__test/reset',{headers});await page.goto('/brief#operator=authored-browser-operator');
  const mode=await (await request.get('/api/mode',{headers})).json();
  const proof={...headers,Origin:'http://127.0.0.1:18769','X-Placement-Review':'campaign'};
  const saved=await request.post('/api/knowledge',{headers:proof,data:{action:'save',id:crypto.randomUUID().replaceAll('-',''),expected_version:0,
    operation_id:crypto.randomUUID().replaceAll('-',''),store_id:mode.commandStore,title:'Authored product',kind:'product_note',text:'Generate and play narration for an eight-second clip.',source_url:''}});
  const record=await saved.json();expect(saved.ok()).toBe(true);
  expect((await request.post('/api/knowledge',{headers:proof,data:{action:'review',id:record.id,expected_version:1,operation_id:crypto.randomUUID().replaceAll('-',''),store_id:mode.commandStore}})).ok()).toBe(true);
  await page.locator('.brief-heading summary').click();await page.getByLabel('Brief preparation',{exact:true}).selectOption('provider');
  await page.getByLabel('Campaign brief',{exact:true}).fill('Help plan the narration product campaign.');await page.getByRole('button',{name:'Send brief message',exact:true}).click();
  await expect(page).toHaveURL(/campaign=campaign-/);await page.locator('.intake-page').getByRole('button',{name:/^OpenRouter /}).click();
  const dialog=page.locator('.intake-page dialog');await dialog.getByRole('button',{name:'Use an existing key',exact:true}).click();
  await dialog.getByLabel('OpenRouter key',{exact:true}).fill('fixture-openrouter-a-key-not-a-real-secret');await dialog.getByRole('button',{name:'Connect OpenRouter',exact:true}).click();
  await dialog.getByRole('button',{name:'Use Authored tool model',exact:true}).click();
  await expect(dialog.getByRole('status').filter({hasText:'Selected fixture/tool-model'})).toBeVisible();
  await dialog.getByRole('button',{name:'Close OpenRouter account',exact:true}).click();
  await page.getByRole('button',{name:'Resume saved brief request',exact:true}).click();
  await expect(page.getByText('Proposed product task:',{exact:false})).toBeVisible();
}
test('brief → agent query → sourced shortlist without supplied links, inspect and reload',async({page,request},info)=>{
  await campaign(page,request);const before=await state(request);await send(page,'Find relevant videos for this brief.');
  await expect(page.getByText('Saved 2 authored candidates',{exact:true})).toBeVisible();
  const plan=page.getByLabel('Agent discovery plan',{exact:true});await plan.locator('summary').click();
  await expect(plan).toContainText('narration timing video editing tutorial');await expect(plan).toContainText('Video editing narration workflow');
  await expect(page.getByText('Query proposed by the campaign agent from the saved brief.',{exact:false})).toBeVisible();
  expect((await state(request)).provider_calls-before.provider_calls).toBe(1);
  await page.screenshot({path:`test-results/agent-discovery-${info.project.name}.png`,fullPage:true});
  await page.reload();await expect(page.getByLabel('Agent discovery plan',{exact:true})).toBeVisible();
  expect((await state(request)).provider_calls-before.provider_calls).toBe(1);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});
test('lost discovery response recovers original plan and shortlist without model replay',async({page,request})=>{
  await campaign(page,request);const before=await state(request);
  await page.route('**/api/campaign/intake/*/run',async route=>{await route.fetch();await route.abort();},{times:1});
  await send(page,'Find videos for this brief.');
  await expect(page.getByRole('button',{name:'Recover original brief request',exact:true})).toBeEnabled();
  const after=await state(request);expect(after.provider_calls-before.provider_calls).toBe(1);
  await page.reload();await page.getByRole('button',{name:'Recover original brief request',exact:true}).click();
  await expect(page.getByText('Saved 2 authored candidates',{exact:true})).toBeVisible();
  expect((await state(request)).provider_calls).toBe(after.provider_calls);
});
