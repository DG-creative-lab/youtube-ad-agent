import {useEffect,useId,useRef,useState} from 'react';
import {SceneRubric} from './SceneRubric';
import type {RubricReference} from './SceneRubric';
import {openrouter} from './openrouter-session';
import type {OpenRouterSession} from './openrouter-session';
import {assertCredentialFreeText,readRetainedIntakeCommand,serializeIntakeCommand} from './intake-input';

export type AnalysisBatch={analysis_rubric?:RubricReference;id:string;shortlist_id:string;state:string;status:string;expires_at:number;required_total_usd:string;
  discovery_coverage:string;planning_allowance_cents:number;required_total_cents:number;max_total_cents?:number;
  population:{retrieved:number;eligible:number;selected:number;ineligible:number;deferred:number;upstream_exclusions:number;analyzed:number;not_evaluated:number};
  entries:{evidence_id:string;run_id:string;state:string;video_id?:string}[]};
type BatchView={store_id:string;draft:{campaign_id:string;revision:number};analysis_batches?:AnalysisBatch[]};
type Pending={contract:'youtube-analysis-batch/v1';body:Record<string,unknown>;credential:boolean};
const completed=new Set(['proposed','no_match','insufficient_evidence']);
const money=(cents:number)=>(cents/100).toFixed(2);

export function SceneAnalysisBatch<T extends BatchView>({view,shortlistId,session,request,onChange,onReview,disabled}: {
  view:T;shortlistId?:string;session:OpenRouterSession|null;request:<R>(path:string,body?:Record<string,unknown>)=>Promise<R>;
  onChange:(view:T)=>void;onReview:(shortlist:string,video:string)=>void;disabled:boolean;
}){
  const id=useId(),epoch=useRef(0),latest=useRef(view);latest.current=view;
  const key='campaign-analysis:pending:'+view.store_id+':'+view.draft.campaign_id;
  const [pending,setPending]=useState<Pending|null>(()=>readRetainedIntakeCommand(sessionStorage,key));
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[limit,setLimit]=useState('2');
  const [permission,setPermission]=useState(''),[consent,setConsent]=useState(false),[budget,setBudget]=useState('');
  const batch=view.analysis_batches?.at(-1);
  const [open,setOpen]=useState(Boolean(batch||pending));
  useEffect(()=>{setPermission('');setConsent(false);setBudget('');},[batch?.id]);
  useEffect(()=>()=>{epoch.current++;},[]);
  useEffect(()=>{
    if(!pending&&!busy)return;
    const warn=(event:BeforeUnloadEvent)=>{event.preventDefault();event.returnValue='';};
    window.addEventListener('beforeunload',warn);return()=>window.removeEventListener('beforeunload',warn);
  },[pending,busy]);
  function safe(value:unknown){openrouter.assertSafe(value);session?.assertSafe(value);serializeIntakeCommand(value);}
  function changePermission(value:string){try{assertCredentialFreeText(value);safe(value);setPermission(value);setError('');}catch(failure){setError((failure as Error).message);}}
  function common(action:string,revision=latest.current.draft.revision){return {action,operation_id:crypto.randomUUID().replaceAll('-',''),store_id:view.store_id,revision};}
  async function send(command:Pending,current:number):Promise<T|undefined>{
    safe(command);
    if(command.contract!=='youtube-analysis-batch/v1'||command.body.store_id!==view.store_id)throw new Error('Reopen the original campaign and store before recovery.');
    sessionStorage.setItem(key,serializeIntakeCommand(command));setPending(command);
    const result=command.credential
      ? await session!.request<T>('/api/agent/analysis',command.body,true)
      : await request<T>('/api/campaign/intake/'+view.draft.campaign_id+'/analysis',command.body);
    if(epoch.current!==current)return;
    latest.current=result;onChange(result);sessionStorage.removeItem(key);setPending(null);return result;
  }
  async function work(action:()=>Promise<void>){const current=epoch.current;setBusy(true);setError('');try{await action();}catch(failure){if(epoch.current===current)setError((failure as Error).message);}finally{if(epoch.current===current)setBusy(false);}}
  function plan(){void work(async()=>{const body={...common('plan'),shortlist_id:shortlistId,max_candidates:Number(limit)};await send({contract:'youtube-analysis-batch/v1',body,credential:false},epoch.current);});}
  function authorize(){void work(async()=>{
    if(!session||session.snapshot().state!=='connected')throw new Error('Connect this campaign’s OpenRouter account before authorizing Gemini analysis.');
    safe(permission);const current=epoch.current;
    const catalogue=await session.models('google/gemini-3.7-flash');
    const selected=await session.select('google/gemini-3.7-flash',catalogue.catalogue_revision,'1.00','youtube_video');
    if(epoch.current!==current)return;
    const body={...common('authorize'),batch_id:batch!.id,permission_reference:permission,
      max_total_usd:budget||batch!.required_total_usd,provider_selection_id:selected.selection_id};
    await send({contract:'youtube-analysis-batch/v1',body,credential:true},current);
  });}
  function run(){void work(async()=>{
    const current=epoch.current;const approved=latest.current.analysis_batches!.at(-1)!;
    for(const entry of approved.entries){
      if(completed.has(entry.state))continue;
      const body={...common('advance'),batch_id:approved.id,entry_id:entry.evidence_id,operation_id:entry.run_id};
      const result=await send({contract:'youtube-analysis-batch/v1',body,credential:true},current);
      if(!result||epoch.current!==current)return;
      const next=result.analysis_batches!.find(b=>b.id===approved.id)!;
      if(next.state==='cancelled'||!completed.has(next.entries.find(e=>e.run_id===entry.run_id)!.state)){
        setError('This video has no completed analysis. Inspect its original outcome before continuing.');return;
      }
    }
  });}
  async function cancel(){
    if(!batch)return;epoch.current++;setError('');setBusy(true);const current=epoch.current;
    try{await send({contract:'youtube-analysis-batch/v1',body:{...common('cancel'),batch_id:batch.id},credential:false},current);}
    catch(failure){if(epoch.current===current)setError((failure as Error).message);}finally{if(epoch.current===current)setBusy(false);}
  }
  return <section aria-label="Batch video analysis" className="scene-panel">
    <details open={open} onToggle={event=>setOpen(event.currentTarget.open)}><summary>Analyse shortlisted videos</summary>
    <p>Plan from one saved shortlist, then authorize a fixed set of up to three public videos. Each must be ten minutes or shorter. No scan starts when planning or authorizing.</p>
    <label htmlFor={id+'-limit'}>Maximum videos to analyse</label><select id={id+'-limit'} value={limit} disabled={busy||disabled||Boolean(pending)} onChange={e=>setLimit(e.target.value)}>{[1,2,3].map(n=><option key={n} value={n}>{n}</option>)}</select>
    <button type="button" disabled={!shortlistId||busy||disabled||Boolean(pending)||batch?.state==='authorized'} onClick={plan}>Prepare analysis plan</button>
    {batch&&<>
      <p role="status">Analysis plan · {batch.state}</p>
      <SceneRubric rubric={batch.analysis_rubric} />
      <p>Retrieved {batch.population.retrieved} · eligible {batch.population.eligible} · selected {batch.population.selected} · outside this batch {batch.population.deferred} · ineligible {batch.population.ineligible}</p>
      <p>Discovery coverage: {batch.discovery_coverage==='partial'?'partial':'complete for the bounded inputs'} · source exclusions {batch.population.upstream_exclusions}. This does not establish exhaustive YouTube coverage.</p>
      <p>Analyzed {batch.population.analyzed} · selected videos not evaluated {batch.population.not_evaluated}</p>
      <p>Conservative total: US${batch.required_total_usd}. Discovery planning ceiling: US${money(batch.planning_allowance_cents)}; each selected scan holds US$1. Existing account and daily limits can stop the batch earlier. Unused or unknown scan allowances do not fund extra videos.</p>
      <p>Plan expires {new Date(batch.expires_at*1000).toLocaleString()}. Search relevance and model proposals require playback review; no advertising inventory or delivery is verified.</p>
      <ol>{batch.entries.map(entry=><li key={entry.evidence_id}>
        {entry.video_id?<a href={'https://www.youtube.com/watch?v='+entry.video_id} target="_blank" rel="noopener noreferrer">{entry.video_id}</a>:'Source unavailable'} · {entry.state}
        {entry.video_id&&completed.has(entry.state)&&<button type="button" onClick={()=>onReview(batch.shortlist_id,entry.video_id!)}>Review moments · {entry.video_id}</button>}
      </li>)}</ol>
      {batch.state==='planned'&&batch.population.selected>0&&<>
        <label htmlFor={id+'-permission'}>Batch source-use reference</label><textarea id={id+'-permission'} value={permission} maxLength={400} disabled={busy||disabled||Boolean(pending)} onChange={e=>changePermission(e.target.value)} />
        <label><input type="checkbox" checked={consent} disabled={busy||disabled||Boolean(pending)} onChange={e=>setConsent(e.target.checked)} />I confirm this exact public set may be processed by Gemini for this campaign and referenced in a creative brief</label>
        <label htmlFor={id+'-budget'}>Maximum total allowance · US$</label><input id={id+'-budget'} type="number" min="0" max="4" step="0.25" value={budget||batch.required_total_usd} disabled={busy||disabled||Boolean(pending)} onChange={e=>setBudget(e.target.value)} />
        <button type="button" disabled={busy||disabled||Boolean(pending)||!consent||!permission.trim()} onClick={authorize}>Authorize this analysis plan</button>
      </>}
      {batch.state==='authorized'&&<button type="button" disabled={busy||disabled||Boolean(pending)} onClick={run}>Run remaining approved videos</button>}
      {['planned','authorized','expired','stale','unavailable'].includes(batch.state)&&<button type="button" onClick={()=>void cancel()}>Cancel analysis batch</button>}
      {busy&&<p role="status">Working on the original analysis operation…</p>}
    </>}
    {pending&&<div role="status"><p>An original batch operation is retained for recovery. Recovery completes that operation only.</p>
      <button type="button" disabled={busy||disabled} onClick={()=>void work(async()=>{await send(pending,epoch.current);})}>Recover original batch operation</button>
      <button type="button" disabled={busy} onClick={()=>{sessionStorage.removeItem(key);setPending(null);}}>Dismiss recovery prompt</button>
      <p>Dismissing this prompt leaves saved operations and accounting intact.</p></div>}
    {error&&<p role="alert">{error}</p>}
  </details></section>;
}
