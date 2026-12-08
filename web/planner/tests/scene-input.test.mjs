import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import ts from 'typescript';
const source=await readFile(new URL('../src/scene-input.ts',import.meta.url),'utf8');
const code=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022}}).outputText;
const {parseSceneVtt,cueVtt,rightsExpiry}=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
test('invalid rights expiry cannot silently become an unlimited grant',()=>{
  assert.equal(rightsExpiry(''),null);assert.equal(rightsExpiry('2030-01-01T00:00:00Z'),1893456000);
  assert.throws(()=>rightsExpiry('invalid'));assert.throws(()=>rightsExpiry('999999-01-01T00:00'));
});
test('timed transcripts preserve Unicode and exact media-relative bounds',()=>{
  const cues=parseSceneVtt('WEBVTT\n\nsource-id\n00:01.500 --> 00:04.000\n日本語 narration\n\n00:00:04.000 --> 00:00:08.000\nPlay together.\n');
  assert.deepEqual(cues,[{id:'cue-1',start_ms:1500,end_ms:4000,text:'日本語 narration'},{id:'cue-2',start_ms:4000,end_ms:8000,text:'Play together.'}]);
  assert.deepEqual(parseSceneVtt(cueVtt(cues)),cues);
});
test('unsupported, overlapping, empty and invalid timestamps cannot become scene evidence',()=>{
  for(const text of ['', 'WEBVTT', 'WEBVTT\n\nSTYLE\n::cue{}', 'WEBVTT\n\n00:01.000 --> 00:00.500\nWrong', 'WEBVTT\n\n00:60.000 --> 01:04.000\nWrong', 'WEBVTT\n\n00:00.000 --> 00:04.000\nFirst\n\n00:02.000 --> 00:06.000\nOverlap'])
    assert.throws(()=>parseSceneVtt(text));
});
