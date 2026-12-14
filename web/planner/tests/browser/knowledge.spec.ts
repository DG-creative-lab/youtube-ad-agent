import {showNavigation} from './navigation';
import {test,expect} from '@playwright/test';
const headers={'X-Local-Operator':'authored-browser-operator'};
async function state(request:any){return (await request.get('/__test/state',{headers})).json();}
test.beforeEach(async({page,request})=>{
  await request.post('/__test/reset',{headers});
  await page.goto('/knowledge#operator=authored-browser-operator');
  await expect(page.getByRole('button',{name:'Add product or brand material'})).toBeEnabled();
});
async function write(page:any,title='Product voice guide',text='Use concise, factual sentences.'){
  await page.getByRole('button',{name:'Add product or brand material'}).click();
  await page.getByLabel('Title (required)',{exact:true}).fill(title);
  await page.getByLabel('Text (required)',{exact:true}).fill(text);
  await page.getByRole('button',{name:'Save proposal',exact:true}).click();
  await expect(page.getByText('Proposal saved. Review its exact text before use.')).toBeVisible();
}
test('add → review → use exact context; edits change later requests and preserve earlier versions',async({page,request},info)=>{
  await write(page);
  expect((await state(request)).counts.agent_runs).toBe(0);
  await page.getByRole('button',{name:'Review and use version 1'}).click();
  await expect(page.getByText('Reviewed version is available to new requests.')).toBeVisible();
  await showNavigation(page);
  await page.getByRole('link',{name:'Campaign',exact:true}).click();
  await page.getByRole('textbox',{name:'Campaign request',exact:true}).fill('Summarise this campaign.');
  await page.getByRole('button',{name:'Send request',exact:true}).click();
  const old=page.getByText('Context for this request · 1 reviewed Knowledge sources',{exact:true});
  await expect(old).toBeVisible(); await old.click();
  await expect(page.locator('.knowledge-context')).toContainText('version 2');
  await expect(page.locator('.knowledge-context')).toContainText('Use concise, factual sentences.');
  await expect(page.getByRole('button',{name:'Send follow-up',exact:true})).toBeVisible();
  await showNavigation(page);
  await page.getByRole('link',{name:'Knowledge base',exact:true}).click();
  await page.getByRole('button',{name:'Product voice guide',exact:true}).click();
  await page.getByRole('button',{name:'Revise Knowledge',exact:true}).click();
  await page.getByLabel('Text (required)',{exact:true}).fill('Prefer concrete examples in the next request.');
  await page.getByRole('button',{name:'Save proposal',exact:true}).click();
  await expect(page.getByRole('button',{name:'Review and use version 3'})).toBeVisible();
  await page.getByRole('button',{name:'Review and use version 3'}).click();
  await expect(page.getByText('Reviewed version is available to new requests.')).toBeVisible();
  await showNavigation(page);
  await page.getByRole('link',{name:'Campaign',exact:true}).click();
  await page.getByRole('textbox',{name:'Your message',exact:true}).fill('Summarise this campaign again.');
  await page.getByRole('button',{name:'Send follow-up',exact:true}).click();
  await expect(page.locator('.knowledge-context')).toHaveCount(2);
  await page.reload();
  await expect(page.locator('.knowledge-context')).toHaveCount(2);
  await expect(page.locator('.knowledge-context').first()).toContainText('version 2');
  await expect(page.locator('.knowledge-context').last()).toContainText('version 4');
  await expect(page.locator('.knowledge-context').last()).toContainText('Prefer concrete examples');
  expect((await state(request)).counts.workspace_knowledge).toBe(4);
  expect((await state(request)).draft.revision).toBe(2);
  await page.screenshot({path:`test-results/knowledge-context-${info.project.name}.png`,fullPage:true});
});
test('lost save acknowledgement recovers one original Knowledge operation after reload',async({page,request})=>{
  await page.getByRole('button',{name:'Add product or brand material'}).click();
  await page.getByLabel('Title (required)',{exact:true}).fill('Saved with an interrupted response');
  await page.getByLabel('Text (required)',{exact:true}).fill('A factual product note.');
  await page.route('**/api/knowledge',async route=>{await route.fetch();await route.abort();},{times:1});
  await page.getByRole('button',{name:'Save proposal',exact:true}).click();
  await expect(page.getByRole('button',{name:'Recover original Knowledge request'})).toBeEnabled();
  expect((await state(request)).counts.workspace_knowledge).toBe(1);
  // A retained command protects reload; explicitly leave and recover its original identity.
  page.once('dialog',dialog=>dialog.accept()); await page.reload();
  await page.getByRole('button',{name:'Recover original Knowledge request'}).click();
  await expect(page.getByText('Proposal saved. Review its exact text before use.')).toBeVisible();
  const current=await state(request);
  expect(current.counts.workspace_knowledge).toBe(1);expect(current.counts.workspace_knowledge_commands).toBe(1);
});
test('retained Knowledge cannot be applied to a replacement store',async({page,request})=>{
  await page.getByRole('button',{name:'Add product or brand material'}).click();
  await page.getByLabel('Title (required)',{exact:true}).fill('Original-store record');
  await page.getByLabel('Text (required)',{exact:true}).fill('Must remain in its original workspace.');
  await page.route('**/api/knowledge',async route=>{await route.fetch();await route.abort();},{times:1});
  await page.getByRole('button',{name:'Save proposal',exact:true}).click();
  await expect(page.getByRole('button',{name:'Recover original Knowledge request'})).toBeEnabled();
  await request.post('/__test/swap',{headers});
  page.once('dialog',dialog=>dialog.accept()); await page.reload();
  await expect(page.getByText('This request belongs to another store or workspace. Recovery is blocked.',{exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Recover original Knowledge request'})).toBeDisabled();
  expect((await state(request)).counts.workspace_knowledge).toBe(0);
});
test('failed reads retry without resetting records or starting an agent',async({page,request})=>{
  await write(page,'Existing note','Kept through failed reads.');
  await page.route('**/api/knowledge',route=>route.abort(),{times:1});
  await page.reload();
  await expect(page.getByRole('button',{name:'Retry Knowledge'})).toBeVisible();
  await page.getByRole('button',{name:'Retry Knowledge'}).click();
  await expect(page.getByRole('button',{name:'Existing note',exact:true})).toBeVisible();
  const current=await state(request);expect(current.counts.agent_runs).toBe(0);expect(current.counts.workspace_knowledge).toBe(1);
});
test('chat proposes a preference and human review makes the same record effective',async({page,request})=>{
  await showNavigation(page);
  await page.getByRole('link',{name:'Campaign',exact:true}).click();
  await page.getByRole('button',{name:'Changes · Review only',exact:true}).click();
  await page.getByLabel('Allowed draft changes',{exact:true}).selectOption('knowledge');
  await page.getByRole('textbox',{name:'Campaign request',exact:true}).fill('Remember use plain language.');
  await page.getByRole('button',{name:'Send request',exact:true}).click();
  await expect(page.getByText('Knowledge proposal saved. Review its exact text in Knowledge base before using it.',{exact:true})).toBeVisible();
  await showNavigation(page);
  await page.getByRole('link',{name:'Knowledge base',exact:true}).click();
  await page.getByRole('button',{name:'Remembered preference',exact:true}).click();
  await expect(page.locator('.knowledge-layout > section > .knowledge-text')).toHaveText('use plain language.');
  await expect(page.getByText(/Agent proposal/)).toBeVisible();
  await page.getByRole('button',{name:'Review and use version 1'}).click();
  await expect(page.getByText('Reviewed version is available to new requests.')).toBeVisible();
  expect((await state(request)).counts.workspace_knowledge).toBe(2);
  expect((await state(request)).draft.revision).toBe(2);
});
test('keyboard editing, cancellation, retirement, appearance and collapsed navigation work',async({page,request},info)=>{
  await page.emulateMedia({reducedMotion:'reduce',colorScheme:'dark'});
  await page.getByRole('button',{name:'Add product or brand material'}).focus(); await page.keyboard.press('Enter');
  const title=page.getByLabel('Title (required)',{exact:true}); await title.focus(); await page.keyboard.type('A long title '.repeat(9));
  await page.keyboard.press('Tab'); await page.keyboard.press('ArrowDown'); await page.keyboard.press('Tab');
  await page.keyboard.type('A product claim needs explicit review.');
  page.once('dialog',dialog=>dialog.dismiss());
  await showNavigation(page);
  await page.getByRole('link',{name:'Campaign',exact:true}).click();
  await expect(title).toHaveValue('A long title '.repeat(9));
  await page.getByRole('button',{name:'Save proposal',exact:true}).focus(); await page.keyboard.press('Enter');
  await expect(page.getByRole('button',{name:'Review and use version 1'})).toBeEnabled();
  await page.getByRole('button',{name:'Review and use version 1'}).focus(); await page.keyboard.press('Space');
  await expect(page.getByText('Reviewed version is available to new requests.')).toBeVisible();
  await showNavigation(page);
  await page.getByRole('button',{name:'Local operator account',exact:true}).click();
  await page.getByLabel('Appearance',{exact:true}).selectOption('dark');
  await expect(page.locator('html')).toHaveAttribute('data-appearance','dark');
  await page.keyboard.press('Escape');
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:`test-results/knowledge-dark-${info.project.name}.png`,fullPage:true});
  await showNavigation(page);
  await page.getByRole('button',{name:'Local operator account',exact:true}).click();
  await page.getByLabel('Appearance',{exact:true}).selectOption('light');await page.keyboard.press('Escape');
  await expect(page.locator('html')).toHaveAttribute('data-appearance','light');
  await page.getByRole('button',{name:'Hide navigation',exact:true}).click();
  await expect(page.getByRole('link',{name:'Knowledge base',exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Show navigation',exact:true}).click();
  await expect(page.getByRole('link',{name:'Knowledge base',exact:true})).toBeVisible();
  page.once('dialog',dialog=>dialog.accept()); await page.getByRole('button',{name:'Retire Knowledge',exact:true}).click();
  await expect(page.getByText('Knowledge retired. Its history is retained.')).toBeVisible();
  expect((await state(request)).counts.agent_runs).toBe(0);
});

// Authored browser responses establish the real in-memory credential boundary;
// no provider request leaves the local test browser.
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
  await expect(page.getByRole('button',{name:'Add product or brand material'})).toBeEnabled();
  await page.evaluate(()=>{
    const writes:string[]=[];
    (window as any).knowledgeWrites=writes;
    const original=Storage.prototype.setItem;
    Storage.prototype.setItem=function(key,value){
      if (key==='workspace-knowledge:pending-v1') writes.push(String(value));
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
test('known credentials are rejected on input and cannot return after disconnect',async({page,request})=>{
  const sentinel='authored-knowledge-current-key-sentinel';
  await authoredProvider(page); await connectSentinel(page,sentinel);
  const posts:string[]=[];
  page.on('request',sent=>{if(sent.method()==='POST'&&new URL(sent.url()).pathname==='/api/knowledge') posts.push(sent.postData()??'');});
  await page.getByRole('button',{name:'Add product or brand material'}).click();
  for (const [name,value] of [
    ['Title (required)',sentinel],['Text (required)',`prefix ${sentinel}`],['Source URL (optional)',`https://example.com/${sentinel}`],
    ['Text (required)',JSON.stringify({key:sentinel}).replaceAll(/[-a-z]/g,c=>'\\u'+c.charCodeAt(0).toString(16).padStart(4,'0'))],
  ]) {
    await page.getByLabel(name,{exact:true}).fill(value);
    await expect(page.getByLabel(name,{exact:true})).toHaveValue('');
    await expect(page.getByRole('alert')).toContainText('account field');
  }
  expect(await page.evaluate(()=>(window as any).knowledgeWrites)).toEqual([]);
  expect(posts).toEqual([]);
  await disconnectSentinel(page);
  for (const name of ['Title (required)','Text (required)','Source URL (optional)']) {
    await expect(page.getByLabel(name,{exact:true})).toHaveValue('');
  }
  await page.getByRole('button',{name:'Save proposal',exact:true}).click();
  expect(posts).toEqual([]);
  expect(await page.evaluate(()=>(window as any).knowledgeWrites)).toEqual([]);
  await page.getByLabel('Title (required)',{exact:true}).fill('Safe note after disconnect');
  await page.getByLabel('Text (required)',{exact:true}).fill('Permitted product description.');
  await page.getByRole('button',{name:'Save proposal',exact:true}).click();
  await expect(page.getByText('Proposal saved. Review its exact text before use.')).toBeVisible();
  expect(posts).toHaveLength(1);expect(posts.join('')).not.toContain(sentinel);
  expect((await state(request)).counts.workspace_knowledge).toBe(1);
});
test('credential preflight rejects existing edits before recovery serialization',async({page,request})=>{
  const sentinel='authored-knowledge-later-connected-sentinel';
  await authoredProvider(page);
  const posts:string[]=[];
  page.on('request',sent=>{if(sent.method()==='POST'&&new URL(sent.url()).pathname==='/api/knowledge') posts.push(sent.postData()??'');});
  await page.getByRole('button',{name:'Add product or brand material'}).click();
  await page.getByLabel('Title (required)',{exact:true}).fill('A permitted note');
  await page.getByLabel('Text (required)',{exact:true}).fill(sentinel);
  await connectSentinel(page,sentinel);
  await page.getByRole('button',{name:'Save proposal',exact:true}).click();
  await expect(page.getByRole('alert')).toContainText('account field');
  expect(await page.evaluate(()=>(window as any).knowledgeWrites)).toEqual([]);
  expect(await page.evaluate(()=>sessionStorage.getItem('workspace-knowledge:pending-v1'))).toBeNull();
  await expect(page.getByLabel('Text (required)',{exact:true})).toHaveValue('');
  expect(posts).toEqual([]);expect((await state(request)).counts.workspace_knowledge).toBe(0);
  await disconnectSentinel(page);
  await expect(page.getByLabel('Text (required)',{exact:true})).toHaveValue('');
  await page.getByRole('button',{name:'Save proposal',exact:true}).click();
  expect(posts).toEqual([]);
  await page.getByLabel('Text (required)',{exact:true}).fill('A safe replacement.');
  await page.getByRole('button',{name:'Save proposal',exact:true}).click();
  await expect(page.getByText('Proposal saved. Review its exact text before use.')).toBeVisible();
  expect(posts).toHaveLength(1);expect(posts.join('')).not.toContain(sentinel);
});
for (const transition of ['add','revise'] as const) {
  test(`late inspection cannot replace or retarget the ${transition} editing context`,async({page,request})=>{
    await write(page,'Source A','Original source A.');
    await write(page,'Source B','Original source B.');
    const records=await (await request.get('/api/knowledge',{headers})).json();
    const sourceA=records.records.find((r:any)=>r.title==='Source A');
    const sourceB=records.records.find((r:any)=>r.title==='Source B');
    let release!:()=>void, started!:()=>void;
    const held=new Promise<void>(resolve=>{release=resolve;});
    const requested=new Promise<void>(resolve=>{started=resolve;});
    await page.route(`**/api/knowledge?id=${sourceA.id}`,async route=>{
      const response=await route.fetch();started();await held;await route.fulfill({response});
    });
    await page.getByRole('button',{name:'Source A',exact:true}).click();await requested;
    await page.getByRole('button',{name:transition==='add'?'Add product or brand material':'Revise Knowledge',exact:true}).click();
    await page.getByLabel('Title (required)',{exact:true}).fill('My new source context');
    await page.getByLabel('Text (required)',{exact:true}).fill('Unsaved work must survive the old read.');
    const received=page.waitForResponse(response=>response.url().includes(`id=${sourceA.id}`));
    release();await received;
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    await expect(page.getByLabel('Title (required)',{exact:true})).toHaveValue('My new source context');
    await expect(page.getByLabel('Text (required)',{exact:true})).toHaveValue('Unsaved work must survive the old read.');
    await page.getByRole('button',{name:'Save proposal',exact:true}).click();
    await expect(page.getByText('Proposal saved. Review its exact text before use.')).toBeVisible();
    const after=await (await request.get('/api/knowledge',{headers})).json();
    expect(after.records.find((r:any)=>r.id===sourceA.id)).toEqual(sourceA);
    const saved=after.records.find((r:any)=>r.title==='My new source context');
    expect(saved.text).toBe('Unsaved work must survive the old read.');
    expect(saved.id).not.toBe(sourceA.id);
    expect(saved.id===sourceB.id).toBe(transition==='revise');
    expect(saved.version).toBe(transition==='revise'?2:1);
  });
}
