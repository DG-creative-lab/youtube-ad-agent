import {showNavigation} from './navigation';
import {test,expect} from '@playwright/test';
const headers={'X-Local-Operator':'authored-browser-operator'};
async function state(request:any){return (await request.get('/__test/state',{headers})).json();}
async function seed(request:any){return (await request.post('/__test/learning',{headers})).json();}
test.beforeEach(async({request})=>{await request.post('/__test/reset',{headers});});
async function open(page:any){await page.goto('/learning#operator=authored-browser-operator');await expect(page.getByRole('heading',{name:'Learning',exact:true})).toBeVisible();}

test('empty → inspect authored evidence → keep → prepare unapproved wording; same finding from chat and restart',async({page,request},info)=>{
  await open(page);await expect(page.getByText(/^No saved findings\./)).toBeVisible();
  const finding=await seed(request);await page.reload();
  await expect(page.getByRole('button',{name:'Prepare wording draft',exact:true})).toBeEnabled();
  const before=await state(request);
  await expect(page.getByText('2 of 20 mature participant visits completed · 0 unresolved',{exact:true})).toBeVisible();
  await expect(page.getByText('18 of 20 mature participant visits completed · 0 unresolved',{exact:true})).toBeVisible();
  await page.getByText('Inspect cohorts and evidence identity',{exact:true}).click();
  expect((await state(request)).counts).toEqual(before.counts);
  await page.getByLabel('Decision reason (optional)').fill('Keep the current wording for this brief.');
  await page.getByRole('button',{name:'Keep current guidance',exact:true}).click();
  await expect(page.getByRole('status')).toContainText('Current guidance kept');
  const kept=await state(request);expect(kept.draft.revision).toBe(4);
  expect(kept.counts.viewer_events).toBe(before.counts.viewer_events);
  expect(kept.counts.instruction_test_evidence_snapshots).toBe(before.counts.instruction_test_evidence_snapshots);
  await page.getByText('Decision history · 1',{exact:true}).click();
  await expect(page.getByText('Keep the current wording for this brief.',{exact:true})).toBeVisible();
  await page.screenshot({path:`test-results/learning-${info.project.name}.png`,fullPage:true});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.getByRole('button',{name:'Prepare wording draft',exact:true}).click();
  await expect(page.getByRole('status')).toContainText('Unapproved wording draft prepared at revision 5');
  const current=await state(request);expect(current.draft.revision).toBe(5);expect(current.counts.campaign_learning_decisions).toBe(2);
  await showNavigation(page);
  await page.getByRole('link',{name:'Campaign',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Campaign draft',exact:true})).toBeVisible();
  await page.getByText('Current campaign Learning',{exact:true}).click();
  await page.getByRole('link',{name:/Video editing.*Draft prepared/}).click();
  await expect(page).toHaveURL(new RegExp(finding.finding_id));
  await expect(page.getByRole('button',{name:'Prepare wording draft',exact:true})).toBeDisabled();
  await page.reload();await expect(page.getByText('Decision history · 2',{exact:true})).toBeVisible();
});

test('lost prepare acknowledgement recovers original operation once and blocks another store',async({page,request})=>{
  await seed(request);await open(page);
  await expect(page.getByRole('button',{name:'Prepare wording draft',exact:true})).toBeEnabled();
  await page.route('**/api/campaign/learning',async route=>{if(route.request().method()==='POST'){await route.fetch();await route.abort();}else await route.continue();});
  await page.getByRole('button',{name:'Prepare wording draft',exact:true}).click();
  await expect(page.getByRole('button',{name:'Recover original Learning request'})).toBeEnabled();
  expect((await state(request)).draft.revision).toBe(5);
  await page.unroute('**/api/campaign/learning');
  page.once('dialog',d=>d.accept());await page.reload();
  await page.getByRole('button',{name:'Recover original Learning request'}).click();
  await expect(page.getByRole('status')).toContainText('Original decision recovered');
  expect((await state(request)).counts.campaign_learning_decisions).toBe(1);
  expect((await state(request)).draft.revision).toBe(5);
  // A second original operation is retained, then the native store is replaced.
  page.once('dialog',d=>d.accept());
  await page.route('**/api/campaign/learning',async route=>{if(route.request().method()==='POST')await route.abort();else await route.continue();});
  await page.getByRole('button',{name:'Retire finding',exact:true}).click();
  await expect(page.getByRole('button',{name:'Recover original Learning request'})).toBeEnabled();
  await request.post('/__test/swap',{headers});
  page.once('dialog',d=>d.accept());await page.reload();
  await expect(page.getByRole('button',{name:'Recover original Learning request'})).toBeDisabled();
  expect((await state(request)).counts.campaign_learning_decisions).toBe(0);
});

test('retirement, failed reads, keyboard navigation and appearance preserve evidence',async({page,request},info)=>{
  await seed(request);
  await page.route('**/api/campaign/learning',route=>route.fulfill({status:503,json:{error:'Authored Learning read failure'}}),{times:1});
  await open(page);await expect(page.getByRole('alert')).toContainText('Authored Learning read failure');
  await page.getByRole('button',{name:'Retry Learning',exact:true}).click();
  await expect(page.getByRole('button',{name:'Retire finding',exact:true})).toBeEnabled();
  const before=await state(request);
  await page.getByLabel('Decision reason (optional)').fill('Retire this wording advice.');
  page.once('dialog',async d=>{expect(d.message()).toContain('unsaved');await d.dismiss();});
  await showNavigation(page);
  await page.getByRole('link',{name:'Campaign',exact:true}).click();
  await expect(page).toHaveURL(/learning/);
  page.once('dialog',d=>d.accept());await page.getByRole('button',{name:'Retire finding',exact:true}).click();
  await expect(page.getByRole('status')).toContainText('Finding retired');
  expect((await state(request)).counts.viewer_events).toBe(before.counts.viewer_events);
  expect((await state(request)).draft.revision).toBe(4);
  await page.getByText('Inspect cohorts and evidence identity',{exact:true}).focus();await page.keyboard.press('Enter');
  await expect(page.getByText('Metric definition:',{exact:false})).toBeVisible();
  await page.emulateMedia({colorScheme:'dark'});
  await page.screenshot({path:`test-results/learning-dark-${info.project.name}.png`,fullPage:true});
  await page.reload();await expect(page.getByRole('button',{name:'Prepare wording draft',exact:true})).toBeDisabled();
  await expect(page.getByText('Decision history · 1',{exact:true})).toBeVisible();
});

async function authoredProvider(page:any) {
  await page.route('**/api/mode',async(route:any)=>{
    const response=await route.fetch();
    await route.fulfill({response,json:{...await response.json(),openrouterAvailable:true}});
  });
  await page.route('**/api/openrouter/**',async(route:any)=>{
    const path=new URL(route.request().url()).pathname;
    const data=path.endsWith('/connect') ? {connection_id:'a'.repeat(64),expires_at:Date.now()/1000+3600}
      : path.endsWith('/models') ? {catalogue_revision:'authored',observed_at:Date.now()/1000,expires_at:Date.now()/1000+300,models:[],next_cursor:null}
      : {disconnected:true};
    await route.fulfill({json:data});
  });
  await page.reload();
  await expect(page.getByRole('button',{name:'Prepare wording draft',exact:true})).toBeEnabled();
  await page.evaluate(()=>{
    const writes:string[]=[];
    (window as any).learningWrites=writes;
    const original=Storage.prototype.setItem;
    Storage.prototype.setItem=function(key,value){
      if (key==='campaign-learning:pending-v1') writes.push(String(value));
      original.call(this,key,value);
    };
  });
}
async function account(page:any) {
  await showNavigation(page);
  await page.getByRole('button',{name:'Local operator account',exact:true}).click();
  await page.getByRole('button',{name:/^OpenRouter /}).click();
}
async function connectSentinel(page:any,sentinel:string) {
  await account(page);
  await page.getByRole('button',{name:'Use an existing key',exact:true}).click();
  await page.getByLabel('OpenRouter key',{exact:true}).fill(sentinel);
  await page.getByRole('button',{name:'Connect OpenRouter',exact:true}).click();
  await expect(page.getByText('Connected in this tab',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Close OpenRouter account',exact:true}).click();
  await page.keyboard.press('Escape');
}
async function disconnectSentinel(page:any) {
  await account(page);
  await page.getByRole('button',{name:'Disconnect',exact:true}).click();
  await expect(page.getByText('Disconnected',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Close OpenRouter account',exact:true}).click();
  await page.keyboard.press('Escape');
}

for (const timing of ['before-input','after-input'] as const) {
  test(`known provider credential is rejected ${timing} before retention`,async({page,request})=>{
    await seed(request);await open(page);await authoredProvider(page);
    const sentinel='authored-learning-key-sentinel';
    const posts:string[]=[];
    page.on('request',sent=>{if(sent.method()==='POST'&&new URL(sent.url()).pathname==='/api/campaign/learning')posts.push(sent.postData()??'');});
    if(timing==='before-input')await connectSentinel(page,sentinel);
    await page.getByLabel('Decision reason (optional)').fill(sentinel);
    if(timing==='after-input')await connectSentinel(page,sentinel);
    if(timing==='after-input')await page.getByRole('button',{name:'Keep current guidance',exact:true}).click();
    await expect(page.getByLabel('Decision reason (optional)')).toHaveValue('');
    await expect(page.getByRole('alert')).toContainText('account field');
    expect(await page.evaluate(()=>(window as any).learningWrites)).toEqual([]);
    expect(await page.evaluate(()=>sessionStorage.getItem('campaign-learning:pending-v1'))).toBeNull();
    await disconnectSentinel(page);
    await expect(page.getByLabel('Decision reason (optional)')).toHaveValue('');
    expect(posts).toEqual([]);
    expect((await state(request)).counts.campaign_learning_decisions).toBe(0);
    await page.getByLabel('Decision reason (optional)').fill('Safe reason after disconnect.');
    await page.getByRole('button',{name:'Keep current guidance',exact:true}).click();
    await expect(page.getByRole('status')).toContainText('Current guidance kept');
    expect(posts).toHaveLength(1);expect(posts.join('')).not.toContain(sentinel);
  });
}

test('a delayed list refresh cannot replace a new unsaved reason',async({page,request})=>{
  await seed(request);await open(page);
  await expect(page.getByRole('button',{name:'Keep current guidance',exact:true})).toBeEnabled();
  let release!:()=>void,started!:()=>void,delivered!:()=>void;
  const finished=new Promise<void>(resolve=>{delivered=resolve;});
  const held=new Promise<void>(resolve=>{release=resolve;});
  const requested=new Promise<void>(resolve=>{started=resolve;});
  await page.route('**/api/campaign/learning',async route=>{
    const response=await route.fetch();started();await held;await route.fulfill({response});delivered();
  },{times:1});
  await page.getByRole('button',{name:'Refresh Learning',exact:true}).click();await requested;
  await page.getByLabel('Decision reason (optional)').fill('Retain my current editing context.');
  release();await finished;
  await expect(page.getByLabel('Decision reason (optional)')).toHaveValue('Retain my current editing context.');
  expect((await state(request)).counts.campaign_learning_decisions).toBe(0);
  await page.getByRole('button',{name:'Keep current guidance',exact:true}).click();
  await expect(page.getByRole('status')).toContainText('Current guidance kept');
});
