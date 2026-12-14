import {showNavigation} from './navigation';
import {test,expect} from '@playwright/test';
import {readFile} from 'node:fs/promises';
const headers={'X-Local-Operator':'authored-browser-operator'};
test.beforeEach(async ({request,page})=>{
  await request.post('/__test/reset',{headers});
  await page.goto('/campaign#operator=authored-browser-operator');
  await expect(page.getByLabel('Campaign title',{exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Approve package',exact:true})).toBeVisible();
});
async function state(request:any){return (await request.get('/__test/state',{headers})).json();}
test('edit → save → inspect → approve → export exact bytes, unchanged save keeps consent',async({page,request},info)=>{
  const title=page.getByLabel('Campaign title',{exact:true});
  await title.focus(); await page.keyboard.press('ControlOrMeta+A'); await page.keyboard.type('A buyer-reviewed campaign');
  await page.getByLabel('Objective',{exact:true}).fill('Compare completed voice tasks in two contexts.');
  await expect(page.getByRole('button',{name:'Approve package',exact:true})).toBeDisabled();
  const before=await state(request);expect(before.draft.revision).toBe(2);
  await page.getByRole('button',{name:'Save changes',exact:true}).click();
  await expect(page.getByText('Saved. Unchanged content keeps its revision and approval.')).toBeVisible();
  await page.getByText('Exact saved package and fingerprint',{exact:false}).click();
  const reviewed=JSON.parse(await page.getByTestId('reviewed-package').innerText());
  expect(reviewed.title).toBe('A buyer-reviewed campaign');
  expect(reviewed.proposed_setup.objective).toBe('Compare completed voice tasks in two contexts.');
  await page.getByRole('button',{name:'Approve package',exact:true}).click();
  await expect(page.getByText('Approval: approved',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Save changes',exact:true}).click();
  await expect(page.getByText('Saved. Unchanged content keeps its revision and approval.')).toBeVisible();
  expect((await state(request)).counts.package_approval_grants).toBe(1);
  const downloaded=page.waitForEvent('download');
  await page.getByRole('button',{name:'Export setup',exact:true}).click();
  const file=await downloaded;const bytes=JSON.parse(await readFile((await file.path())!,'utf8'));
  for(const [key,value] of Object.entries(reviewed))expect(bytes[key]).toEqual(value);
  expect(bytes.approval.id).toBeTruthy();expect((await state(request)).draft.revision).toBe(3);
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:`test-results/review-${info.project.name}.png`,fullPage:true});
});
test('lost save acknowledgement reloads and recovers one original operation',async({page,request})=>{
  await page.getByLabel('Campaign title',{exact:true}).fill('Saved despite a lost response');
  await page.route('**/api/campaign/edit',async route=>{await route.fetch();await route.abort();},{times:1});
  await page.getByRole('button',{name:'Save changes',exact:true}).click();
  await expect(page.getByRole('button',{name:'Recover original request'})).toBeEnabled();
  expect((await state(request)).draft.revision).toBe(3);
  await page.reload();
  await expect(page.getByRole('button',{name:'Recover original request'})).toBeEnabled();
  await page.getByRole('button',{name:'Recover original request'}).click();
  await expect(page.getByText('Saved. Unchanged content keeps its revision and approval.')).toBeVisible();
  const recovered=await state(request);expect(recovered.draft.revision).toBe(3);expect(recovered.counts.campaign_edit_commands).toBe(1);
});
test('lost lifecycle acknowledgements recover the original approve, export and revoke',async({page,request})=>{
  for(const [action,label] of [['approve','Approve package'],['export','Export setup'],['revoke-approval','Revoke approval']]) {
    await page.route(`**/api/campaign/${action}`,async route=>{await route.fetch();await route.abort();},{times:1});
    await page.getByRole('button',{name:label,exact:true}).click();
    await expect(page.getByRole('button',{name:'Recover original request'})).toBeEnabled();
    await page.reload();
    if(action==='export') {
      const downloaded=page.waitForEvent('download');
      await page.getByRole('button',{name:'Recover original request'}).click();
      const file=await downloaded;const result=JSON.parse(await readFile((await file.path())!,'utf8'));
      expect(result.revision).toBe(2);expect(result.approval.id).toBeTruthy();
    } else await page.getByRole('button',{name:'Recover original request'}).click();
    await expect(page.getByRole('button',{name:'Recover original request'})).toHaveCount(0);
    await expect(page.getByText(action==='revoke-approval'?'Approval: revoked':'Approval: approved',{exact:true})).toBeVisible();
  }
  const saved=await state(request);
  expect(saved.counts.package_approval_grants).toBe(1);expect(saved.counts.package_approval_revocations).toBe(1);
  expect(saved.counts.package_approval_commands).toBe(3);
});
test('a retained edit cannot move to a different same-origin store',async({page,request})=>{
  await page.getByLabel('Campaign title',{exact:true}).fill('Must remain in the original store');
  await page.route('**/api/campaign/edit',async route=>{await route.fetch();await route.abort();},{times:1});
  await page.getByRole('button',{name:'Save changes',exact:true}).click();
  await expect(page.getByRole('button',{name:'Recover original request'})).toBeEnabled();
  await request.post('/__test/swap',{headers});
  await page.reload();
  await expect(page.getByText('This request belongs to a different store or workspace. Recovery is blocked.')).toBeVisible();
  await expect(page.getByRole('button',{name:'Recover original request'})).toBeDisabled();
  expect((await state(request)).draft.revision).toBe(2);expect((await state(request)).counts.campaign_edit_commands).toBe(0);
});
test('revocation, deliberate reapproval and expiry expose current lifecycle',async({page,request})=>{
  await page.getByRole('button',{name:'Approve package',exact:true}).click();
  await expect(page.getByText('Approval: approved',{exact:true})).toBeVisible();
  await page.getByLabel('Revocation reason (optional)').fill('Buyer withdrew this package');
  await page.getByRole('button',{name:'Revoke approval',exact:true}).click();
  await expect(page.getByText('Approval: revoked',{exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Export setup',exact:true})).toBeDisabled();
  await page.getByRole('button',{name:'Re-approve package',exact:true}).click();
  await expect(page.getByText('Approval: approved',{exact:true})).toBeVisible();
  await request.post('/__test/expire',{headers});
  await page.getByRole('button',{name:'Export setup',exact:true}).click();
  await expect(page.getByText('Approval: expired',{exact:true})).toBeVisible();
  expect((await state(request)).counts.package_approval_grants).toBe(2);
});
test('unsaved work survives cancelled navigation; examples never send or grant changes',async({page,request})=>{
  await page.getByLabel('Campaign title',{exact:true}).fill('An unsaved buyer title');
  page.once('dialog',dialog=>dialog.dismiss());
  await showNavigation(page);
  await page.getByRole('link',{name:'New request',exact:true}).click();
  await expect(page.getByLabel('Campaign title',{exact:true})).toHaveValue('An unsaved buyer title');
  expect((await state(request)).draft.revision).toBe(2);
  page.once('dialog',dialog=>dialog.dismiss());
  await page.reload({timeout:1500}).catch(()=>{});
  await expect(page.getByLabel('Campaign title',{exact:true})).toHaveValue('An unsaved buyer title');
  page.once('dialog',dialog=>dialog.accept());
  await page.getByRole('button',{name:'Discard edits',exact:true}).click();
  await expect(page.getByText('Unsaved changes — approval, export and other campaign actions are blocked.')).toHaveCount(0);
  await showNavigation(page);
  await page.getByRole('link',{name:'New request',exact:true}).click();
  await page.getByRole('button',{name:'Use the offline example'}).click();
  await expect(page.getByRole('button',{name:'Changes · Review only'})).toBeVisible();
  expect((await state(request)).counts.agent_runs).toBe(0);
});
