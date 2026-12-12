import {test,expect} from '@playwright/test';
const headers={'X-Local-Operator':'authored-browser-operator'};
async function openAccount(page:any){
  await page.getByRole('button',{name:/OpenRouter Connect account/}).click();
  return page.getByRole('dialog',{name:'OpenRouter account'});
}
async function mockAuthorization(context:any){
  await context.route('https://openrouter.ai/auth?**',async(route:any)=>{
    const url=new URL(route.request().url());
    expect(url.searchParams.get('code_challenge_method')).toBe('S256');
    expect(url.searchParams.get('code_challenge')).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(url.searchParams.get('limit')).toBe('1.00');expect(url.searchParams.get('expiration')).toBe('1-hour');
    const callback=new URL(url.searchParams.get('callback_url')!);
    callback.searchParams.set('code','authored-browser-code');callback.searchParams.set('state',url.searchParams.get('state')!);
    await route.fulfill({contentType:'text/html',body:`<a href="${callback.href.replaceAll('&','&amp;')}">Authorize authored connection</a>`});
  });
}
test.beforeEach(async({page,request,context})=>{
  await request.post('/__test/reset',{headers});await mockAuthorization(context);
  await page.goto('/brief#operator=authored-browser-operator');
  await page.locator('details').filter({has:page.getByLabel('Brief preparation',{exact:true})}).locator('summary').click();
  await page.getByLabel('Brief preparation',{exact:true}).selectOption('provider');
  await page.getByLabel('Campaign brief',{exact:true}).fill('Generate and play narration for an 8 second clip.');
  await page.getByRole('button',{name:'Send brief message',exact:true}).click();
  await expect(page).toHaveURL(/campaign=campaign-/);
});
test('Connect with OpenRouter returns a scoped handle, reloads and disconnects without inference',async({page,request},info)=>{
  const dialog=await openAccount(page);await expect(dialog.getByLabel('OpenRouter key',{exact:true})).toHaveCount(0);
  const exchanges:any[]=[];page.on('request',r=>{if(r.url().endsWith('/openrouter/exchange'))exchanges.push(r);});
  const opened=page.waitForEvent('popup');await dialog.getByRole('button',{name:'Connect with OpenRouter',exact:true}).click();
  const popup=await opened;await popup.getByRole('link',{name:'Authorize authored connection'}).click();
  await expect(dialog.getByText('Connected in this tab',{exact:true})).toBeVisible();
  expect(exchanges).toHaveLength(1);expect(exchanges[0].headers()['x-openrouter-key']).toBeUndefined();expect(exchanges[0].headers()['x-openrouter-handle']).toBeUndefined();
  const stored=await page.evaluate(()=>JSON.stringify(sessionStorage));expect(stored).not.toContain('fixture-openrouter-a-key-not-a-real-secret');expect(stored).not.toContain('authored-browser-code');expect(stored).not.toContain('code_verifier');
  await expect(page.getByRole('button',{name:/OpenRouter Connected/})).toBeVisible();
  await page.screenshot({path:`test-results/openrouter-pkce-${info.project.name}.png`,fullPage:true});
  await dialog.getByRole('button',{name:'Close OpenRouter account'}).click();await page.reload();
  await expect(page.getByRole('button',{name:/OpenRouter Connected/})).toBeVisible();
  await page.getByRole('button',{name:/OpenRouter Connected/}).click();await dialog.getByRole('button',{name:'Disconnect',exact:true}).click();
  await expect(dialog.getByText('Disconnected',{exact:true})).toBeVisible();
  expect((await (await request.get('/__test/state',{headers})).json()).provider_calls).toBe(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});
test('closing the account cancels authorization without inference',async({page,request})=>{
  const dialog=await openAccount(page);const opened=page.waitForEvent('popup');
  await dialog.getByRole('button',{name:'Connect with OpenRouter',exact:true}).click();const popup=await opened;
  await expect(popup.getByRole('link',{name:'Authorize authored connection'})).toBeVisible();
  await page.keyboard.press('Escape');await expect(dialog).not.toBeVisible();
  await expect(page.getByRole('button',{name:/OpenRouter Connect account/})).toBeVisible();
  expect((await (await request.get('/__test/state',{headers})).json()).provider_calls).toBe(0);
});
test('cancelled late exchange response cannot restore a connection',async({page})=>{
  let release!:()=>void;const blocked=new Promise<void>(resolve=>release=resolve);
  let reached!:()=>void;const exchanged=new Promise<void>(resolve=>reached=resolve);
  await page.route('**/openrouter/exchange',async route=>{const response=await route.fetch();reached();await blocked;await route.fulfill({response});});
  const dialog=await openAccount(page);const opened=page.waitForEvent('popup');
  await dialog.getByRole('button',{name:'Connect with OpenRouter',exact:true}).click();const popup=await opened;
  await popup.getByRole('link',{name:'Authorize authored connection'}).click();await exchanged;
  await dialog.getByRole('button',{name:'Cancel connection',exact:true}).click();release();
  await expect(dialog.getByText('Disconnected',{exact:true})).toBeVisible();
  await page.reload();await expect(page.getByRole('button',{name:/OpenRouter Connect account/})).toBeVisible();
});

test('Cancel connection fences a delayed manual-key success and reload cannot restore its handle',async({page,request})=>{
  let release!:()=>void,reached!:()=>void;
  const blocked=new Promise<void>(resolve=>release=resolve),connected=new Promise<void>(resolve=>reached=resolve);
  await page.route('**/openrouter/connect',async route=>{
    const response=await route.fetch();reached();await blocked;await route.fulfill({response});
  });
  const dialog=await openAccount(page);
  await dialog.getByRole('button',{name:'Use an existing key',exact:true}).click();
  const field=dialog.getByLabel('OpenRouter key',{exact:true});
  await field.fill('fixture-openrouter-a-key-not-a-real-secret');
  await dialog.getByRole('button',{name:'Connect OpenRouter',exact:true}).click();await connected;
  try {
    await expect(field).toHaveValue('');
    await dialog.getByRole('button',{name:'Cancel connection',exact:true}).click();
    await expect(dialog.getByText('Disconnected',{exact:true})).toBeVisible();
  } finally {release();}
  await expect(dialog.getByRole('alert')).toContainText('workspace or connection changed');
  await expect(dialog.getByText('Disconnected',{exact:true})).toBeVisible();
  expect(await page.evaluate(()=>Object.entries(sessionStorage).filter(([key])=>key.startsWith('campaign-brief-openrouter:')&&(key.endsWith('server_credential')||key.endsWith('connection_id'))))).toEqual([]);
  await page.reload();await expect(page.getByRole('button',{name:/OpenRouter Connect account/})).toBeVisible();
  expect((await (await request.get('/__test/state',{headers})).json()).provider_calls).toBe(0);
});
