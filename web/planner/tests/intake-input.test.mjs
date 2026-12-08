import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import ts from 'typescript';
const source=await readFile(new URL('../src/intake-input.ts',import.meta.url),'utf8');
const code=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022}}).outputText;
const {assertCredentialFreeText,serializeIntakeCommand,readRetainedIntakeCommand,hasSuppliedVideoSources}=
  await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
const credentials=['sk-or-v1-'+'a'.repeat(32),'sk-proj-'+'b'.repeat(20),'sk-'+'c'.repeat(16),'Bearer '+'d'.repeat(24),'AIza'+'e'.repeat(35)];
const pending={sourceStore:'workspace',campaign:'campaign-one',kind:'shortlist',body:{request:'Find videos for this brief.',store_id:'store',discovery:{query:'narration timing tutorial',country:'GB',language:'en'}}};

test('credential patterns are rejected without a provider connection and never echoed',()=>{
  for(const credential of credentials) {
    assert.throws(()=>assertCredentialFreeText('query '+credential),error=>!error.message.includes(credential));
  }
  assert.doesNotThrow(()=>assertCredentialFreeText('Narration for an eight second clip.'));
});

test('pending serialization rejects nested credentials before a storage write',()=>{
  for(const credential of credentials) for(const field of ['query','country','language']) {
    let stored=null;
    const command={...pending,body:{...pending.body,discovery:{...pending.body.discovery,[field]:credential}}};
    assert.throws(()=>{stored=serializeIntakeCommand(command);});
    assert.equal(stored,null);
  }
  assert.deepEqual(JSON.parse(serializeIntakeCommand(pending)),pending);
});

test('reload removes unsafe old commands and preserves a safe original command',()=>{
  let retained=null;
  const storage={getItem:()=>retained,removeItem:()=>{retained=null;}};
  for(const credential of credentials) {
    retained=JSON.stringify({...pending,body:{...pending.body,discovery:{query:credential}}});
    assert.equal(readRetainedIntakeCommand(storage,'pending'),null);
    assert.equal(retained,null);
  }
  retained=serializeIntakeCommand(pending);
  assert.deepEqual(readRetainedIntakeCommand(storage,'pending'),pending);
  assert.equal(retained,serializeIntakeCommand(pending));
});

test('supplied IDs, links and handles take precedence over brief-led discovery',()=>{
  for(const text of ['Find videos userVideo01','Find videos UC'+'B'.repeat(22),'Find videos userVideo01 secondApi01','Find videos https://youtu.be/userVideo01','Find videos @editor','Find videos @日本語','Find videos @éducateur','Find videos @редактор','Find videos @𠮷野家','Find videos @Ⅻ²١'])
    assert.equal(hasSuppliedVideoSources(text),true,text);
  for(const text of ['Find appropriate videos for this brief.','Find videos for narration timing.','Find videos 1234','Find videos xuserVideo01x','Find videos editor@example.com','Find videos 日本語@編集者','Find videos /@日本語'])
    assert.equal(hasSuppliedVideoSources(text),false,text);
});
