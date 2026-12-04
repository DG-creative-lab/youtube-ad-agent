import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import ts from 'typescript';
const source=await readFile(new URL('../src/review-command.ts',import.meta.url),'utf8');
const code=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022}}).outputText;
const {readPending, assertStore, editIdentity}=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
const pending={version:1, action:'export', store:'a'.repeat(64), body:{store_id:'a'.repeat(64),operation_id:'b'.repeat(32),campaign_id:'campaign',revision:2,fingerprint:'c'.repeat(64)}};
test('retained commands require exact original store and campaign before dispatch',()=>{
  const parsed=readPending(JSON.stringify(pending)); assert.deepEqual(parsed,pending);
  assert.doesNotThrow(()=>assertStore(parsed,'a'.repeat(64),'campaign'));
  assert.throws(()=>assertStore(parsed,'d'.repeat(64),'campaign'),/different store/);
  assert.throws(()=>assertStore(parsed,'a'.repeat(64),'other'),/different store/);
  for(const raw of ['null','{}','{broken',JSON.stringify({...pending,action:'__proto__'}),JSON.stringify({...pending,store:'foreign'})]) {
    assert.throws(()=>readPending(raw));
  }
  assert.equal(readPending(null),null);
});
test('unchanged edit identity ignores surrounding whitespace and list ordering, but preserves provenance and context',()=>{
  const a={title:'Title',goal:'Goal',placements:[{id:'one',creative:'a',source:'licensed',source_reference:'owned'}, {id:'two',creative:'b',source:'synthetic'}]};
  assert.equal(editIdentity(a),editIdentity({...a,title:' Title ',placements:[...a.placements].reverse()}));
  assert.notEqual(editIdentity(a),editIdentity({...a,goal:'Different'}));
  assert.notEqual(editIdentity(a),editIdentity({...a,placements:[{...a.placements[0],source_reference:'foreign'},a.placements[1]]}));
});
