import {useEffect, useId, useRef, useState} from 'react';
import type {MouseEvent} from 'react';
import {openrouter, RequestError} from './openrouter-session';

type Counts = {mature_arrivals:number; completions:number; unresolved:number};
type Decision = {id:string; action:string; reason:string; actor_id:string; decided_at:string; source:{revision:number;snapshot_id:string}; target:{revision:number;fingerprint:string}};
type Evidence = {test_id:string; creative_version:string; comparison_version:string; source_revision:number; source_fingerprint:string;
  current_assignments:{arm:string;arrivals:number;completions:number}[];
  snapshot:null | {id:string;cutoff_ms:number; protocol:{metric:string;observation_window_ms:number;eligible_source:string}; rows:{arm:string;cohorts:Record<string,Counts>}[]};
  decision:null | {action:string; mean_lift?:number; probability_worthwhile?:number; policy:{version:string;minimum_lift:number}; arms:{arm:string;alpha:number;beta:number;mean:number}[]}};
type Finding = {finding:{id:string;context_title:string;before:string;after:string;source_revision:number;snapshot_id:string};evidence:Evidence;
  status:string;explanation:string;source_current:boolean;applicable:boolean;review_token:string;can_prepare:boolean;can_keep:boolean;can_retire:boolean;
  history:Decision[];history_truncated:boolean};
type Listing = {campaign_id:string; target:null | {campaign_id:string;revision:number;fingerprint:string};findings:Finding[];experiments:Evidence[];truncated:boolean};
type Pending = {store:string;body:Record<string,unknown>};
const path='/api/campaign/learning';
const pendingKey='campaign-learning:pending-v1';
const labels:Record<string,string>={pending:'Ready for review',inapplicable:'Saved · not applicable',kept_current:'Current guidance kept',applied:'Draft prepared',retired:'Retired',superseded:'Superseded'};
const percent=(v:number)=>v>=.9995?'>99.9%':v>0&&v<.0005?'<0.1%':new Intl.NumberFormat(undefined,{style:'percent',maximumFractionDigits:1}).format(v);

function EvidenceView({value}:{value:Evidence}) {
  const snapshot=value.snapshot, decision=value.decision;
  return <>
    <p className="revision">Creative {value.creative_version} · Comparison {value.comparison_version} · Source revision {value.source_revision}</p>
    {!snapshot ? <p>No saved evidence snapshot. Participant assignments alone do not establish support.</p> : <>
      <p>Metric: completed comparisons per assigned participant visit. Observation window: {snapshot.protocol.observation_window_ms/1000} seconds.</p>
      <p className="revision">Snapshot cutoff {new Date(snapshot.cutoff_ms).toLocaleString()} · Eligible source: {snapshot.protocol.eligible_source}</p>
      <dl className="setup-details">{snapshot.rows.map(row=><div key={row.arm}><dt>{row.arm === 'original' ? 'Original wording' : 'Revised wording'}</dt>
        <dd>{row.cohorts.participant.completions} of {row.cohorts.participant.mature_arrivals} mature participant visits completed · {row.cohorts.participant.unresolved} unresolved</dd></div>)}</dl>
      <details><summary>Inspect cohorts and evidence identity</summary>
        {snapshot.rows.map(row=><div key={row.arm}><h4>{row.arm}</h4><ul>{Object.entries(row.cohorts).map(([source,c])=><li key={source}>{source}: {c.completions}/{c.mature_arrivals} mature · {c.unresolved} unresolved{source !== 'participant' ? ' · excluded from policy support' : ''}</li>)}</ul></div>)}
        <p className="revision">Test {value.test_id}<br/>Snapshot {snapshot.id}<br/>Source package {value.source_fingerprint}</p>
        <p>Metric definition: {snapshot.protocol.metric}. Counts are observations, not editable preferences.</p>
      </details>
    </>}
    {decision && <>
      <p>Policy {decision.policy.version} recommends: {decision.action.replaceAll('_',' ')}.</p>
      {decision.mean_lift != null && <p>Estimated lift {(decision.mean_lift*100).toFixed(1)} percentage points.
        {decision.probability_worthwhile != null && <> Probability of exceeding {decision.policy.minimum_lift*100} points: {percent(decision.probability_worthwhile)}.</>}</p>}
      <details><summary>Inspect uncertainty and policy parameters</summary>
        <p>Beta–Bernoulli estimates express uncertainty; a recommendation is not a guarantee of future performance.</p>
        {decision.arms.map(arm=><p key={arm.arm}>{arm.arm}: Beta({arm.alpha}, {arm.beta}) · estimated rate {percent(arm.mean)}</p>)}
        <pre>{JSON.stringify(decision.policy,null,2)}</pre>
      </details>
    </>}
    <details><summary>Current participant assignments</summary><ul>{value.current_assignments.map(row=><li key={row.arm}>{row.arm}: {row.arrivals} assigned · {row.completions} completed. Saved policy support uses the mature snapshot above.</li>)}</ul></details>
  </>;
}

export function LearningLinks({store,refresh,request,follow}:{store:string;refresh:unknown;request:<T>(path:string)=>Promise<T>;follow:(event:MouseEvent<HTMLAnchorElement>,id?:string)=>void}) {
  const [data,setData]=useState<Listing>();
  const [failed,setFailed]=useState(false);
  const [retry,setRetry]=useState(0);
  useEffect(()=>{let active=true;setData(undefined);setFailed(false);request<Listing>(path).then(v=>{if(active)setData(v);}).catch(()=>{if(active)setFailed(true);});return()=>{active=false;};},[store,refresh,request,retry]);
  if (data && !data.findings.length && !data.experiments.length && !data.truncated) return null;
  return <details className="chat-evidence"><summary>Current campaign Learning</summary>
    <p>Saved campaign findings, separate from the context supplied to earlier messages.</p>
    {failed ? <p>Learning could not be loaded. <button onClick={()=>setRetry(v=>v+1)}>Retry Learning links</button></p> : !data ? <p>Loading findings…</p> : data.findings.length ? <ul>{data.findings.map(f=><li key={f.finding.id}><a href={`/learning?finding_id=${f.finding.id}`} onClick={e=>follow(e,f.finding.id)}>{f.finding.context_title} · {labels[f.status]}</a></li>)}</ul> : <p>No saved findings for this campaign.</p>}
    <a href="/learning" onClick={e=>follow(e)}>Open campaign Learning</a>
  </details>;
}

export function CampaignLearning({store,disabled,request,onBlocked,onRefresh,initialFinding,campaignHref,onCampaign}:{
  campaignHref:string;onCampaign:(event:MouseEvent<HTMLAnchorElement>)=>void;store:string;disabled:boolean;request:<T>(path:string,body?:Record<string,unknown>)=>Promise<T>;onBlocked:(value:boolean)=>void;onRefresh:()=>Promise<unknown>;initialFinding?:string}) {
  const id=useId();
  const [listing,setListing]=useState<Listing>();
  const [selected,setSelected]=useState(initialFinding ?? '');
  const [reason,setReason]=useState('');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [pending,setPending]=useState<Pending|null>(null);
  const [invalid,setInvalid]=useState(false);
  const epoch=useRef(0);
  const blocked=Boolean(reason || pending || invalid);
  useEffect(()=>{onBlocked(blocked);},[blocked,onBlocked]);
  useEffect(()=>()=>onBlocked(false),[onBlocked]);
  async function load() {
    const current=++epoch.current;
    setError('');
    try {const value=await request<Listing>(path+(initialFinding ? `?finding_id=${encodeURIComponent(initialFinding)}` : ''));
      if(current===epoch.current) {setListing(value);setSelected(previous=>value.findings.some(f=>f.finding.id===previous)?previous:value.findings[0]?.finding.id ?? '');}}
    catch(failure){if(current===epoch.current){setListing(undefined);setError(failure instanceof Error?failure.message:'Could not load Learning.');}}
  }
  useEffect(()=>{
    void load();
    try {const raw=sessionStorage.getItem(pendingKey);if(raw){const value=JSON.parse(raw);openrouter.assertSafe(value);
      if(!value || typeof value.store!=='string' || !value.body || value.body.store_id!==value.store || !['prepare','keep','retire'].includes(value.body.action) || !/^[a-f0-9]{32}$/.test(value.body.operation_id))throw new Error('Retained Learning request cannot be verified.');
      setPending(value);}}
    catch(failure){setInvalid(true);setError(failure instanceof Error?failure.message:'Invalid retained Learning request.');}
    return()=>{epoch.current++;};
  },[store]);
  const finding=listing?.findings.find(f=>f.finding.id===selected);
  const locked=disabled || busy || Boolean(pending) || invalid;
  async function send(saved:Pending) {
    if(saved.store!==store){setError('This request belongs to another store or workspace. Recovery is blocked.');return;}
    try {openrouter.assertSafe(saved);}catch(failure){setError(failure instanceof Error?failure.message:'Unsafe retained content.');return;}
    const current=++epoch.current;
    setBusy(true);setError('');setNotice('');
    try {const result=await request<{decision:Decision;draft_revision?:number;recovered:boolean}>(path,saved.body);
      if(current!==epoch.current)return;
      sessionStorage.removeItem(pendingKey);setPending(null);setReason('');setListing(undefined);
      setNotice(`${result.recovered?'Original decision recovered. ':''}${result.decision.action==='prepare'?`Unapproved wording draft prepared at revision ${result.draft_revision}. Review and approve it in Campaign.`:result.decision.action==='keep'?'Current guidance kept; evidence counts are unchanged.':'Finding retired; evidence and history are retained.'}`);
      await onRefresh();if(current===epoch.current)await load();
    }catch(failure){if(current!==epoch.current)return;
      if(failure instanceof RequestError && failure.status<500){sessionStorage.removeItem(pendingKey);setPending(null);}
      setError(failure instanceof Error?failure.message:'Outcome unavailable. Recover the original Learning request.');
    }finally{setBusy(false);}
  }
  function command(action:'prepare'|'keep'|'retire') {
    if(locked || !finding || !listing?.target)return;
    const saved:Pending={store,body:{...listing.target,finding_id:finding.finding.id,review_token:finding.review_token,action,reason,
      operation_id:crypto.randomUUID().replaceAll('-',''),store_id:store,draft_permission:action==='prepare'?'instruction_test':'none'}};
    try {openrouter.assertSafe(reason);openrouter.assertSafe(saved);sessionStorage.setItem(pendingKey,JSON.stringify(saved));}
    catch(failure){setReason('');setError(failure instanceof Error?failure.message:'Allow session storage before deciding.');return;}
    setPending(saved);void send(saved);
  }
  return <div className="knowledge-page learning-page"><header className="campaign"><span className="label">Campaign evidence</span>
    <h1 id="page-heading" tabIndex={-1}>Learning</h1><p>Inspect observed results before deciding what to carry into the current brief.</p></header>
    {error && <p role="alert" className="error">{error}</p>}{notice && <p role="status">{notice}</p>}
    {invalid && <p>A retained request is invalid. <button onClick={()=>{sessionStorage.removeItem(pendingKey);setInvalid(false);setError('');}}>Discard invalid Learning request</button></p>}
    {pending && <section className="command-recovery" aria-label="Learning request recovery"><p>{pending.store!==store?'This request belongs to another store or workspace. Recovery is blocked.':'An original Learning request is retained. Recover its result before making another decision.'}</p>
      <button disabled={busy||disabled||pending.store!==store} onClick={()=>void send(pending)}>Recover original Learning request</button>
      <button disabled={busy} onClick={()=>{sessionStorage.removeItem(pendingKey);setPending(null);setListing(undefined);void load();}}>Discard retained Learning request</button></section>}
    {!listing && !error && !notice && <p role="status">Loading findings…</p>}
    {!listing && error && <p>Learning is unavailable. <button disabled={busy} onClick={()=>void load()}>Retry Learning</button></p>}
    {listing && <>
      <p className="revision">Campaign {listing.campaign_id} · {listing.target?`Current target revision ${listing.target.revision}`:'No campaign draft yet'}</p>
      {listing.truncated && <p>Showing the 100 most recent findings and experiments. Exact finding links remain available.</p>}
      <div className="knowledge-layout"><section aria-labelledby={`${id}-findings`}><h2 id={`${id}-findings`}>Saved findings</h2>
        {!listing.findings.length && <p>No saved findings. After an instruction test, review the evidence in Campaign. Choose “Save reuse finding” when the results support a change.</p>}
        <ul className="knowledge-list">{listing.findings.map(f=><li key={f.finding.id}><button disabled={busy||Boolean(pending)||invalid} aria-pressed={selected===f.finding.id} onClick={()=>{
          if(reason && !window.confirm('Discard the unsaved Learning reason?'))return;
          epoch.current++;setSelected(f.finding.id);setReason('');setNotice('');setError('');
          history.replaceState(null,'',`/learning?finding_id=${f.finding.id}`);
        }}>{f.finding.context_title}</button><small>{labels[f.status]}</small></li>)}</ul>
        <button disabled={locked||Boolean(reason)} onClick={()=>void load()}>Refresh Learning</button>
        <p><a href={campaignHref} onClick={onCampaign}>{campaignHref.endsWith("#results") ? "Open campaign results" : "Open campaign"}</a></p>
      </section>{listing.findings.length > 0 && <section aria-labelledby={`${id}-detail`}><h2 id={`${id}-detail`}>{finding?'Inspect finding':'Choose a finding'}</h2>
        {finding && <><p><strong>{labels[finding.status]}</strong> · {finding.explanation}</p>
          <dl className="setup-details"><div><dt>Tested baseline</dt><dd>{finding.finding.before}</dd></div><div><dt>Proposed wording</dt><dd>{finding.finding.after}</dd></div></dl>
          <EvidenceView value={finding.evidence}/>
          <p><a href={`/learning?finding_id=${finding.finding.id}`}>Permanent evidence link</a></p>
          <label htmlFor={`${id}-reason`}>Decision reason (optional)</label>
          <p id={`${id}-reason-help`}>Up to 500 characters. This records your choice; it does not add statistical support.</p>
          <textarea id={`${id}-reason`} name="reason" maxLength={500} value={reason} disabled={locked || !finding.can_prepare&&!finding.can_keep&&!finding.can_retire} aria-describedby={`${id}-reason-help`} onChange={e=>{
            try{openrouter.assertSafe(e.currentTarget.value);epoch.current++;setReason(e.currentTarget.value);}
            catch(failure){e.currentTarget.value='';setReason('');setError(failure instanceof Error?failure.message:'Keep credentials in the account field.');}
          }}/>
          {reason && <p>Unsaved Learning reason.</p>}
          <div className="package-buttons"><button disabled={locked||!finding.can_prepare} onClick={()=>command('prepare')}>Prepare wording draft</button>
            <button disabled={locked||!finding.can_keep} onClick={()=>command('keep')}>Keep current guidance</button>
            <button disabled={locked||!finding.can_retire} onClick={()=>{if(window.confirm('Retire this finding? Evidence and decision history will remain available.'))command('retire');}}>Retire finding</button>
            {reason && <button disabled={busy||Boolean(pending)} onClick={()=>setReason('')}>Discard Learning reason</button>}</div>
          {!finding.can_prepare&&!finding.can_keep&&!finding.can_retire && <p>Inspection only for this finding and your current access.</p>}
          <details><summary>Decision history · {finding.history.length}{finding.history_truncated?' most recent':''}</summary>
            {!finding.history.length && <p>No buyer decisions recorded.</p>}
            <ol>{finding.history.map(v=><li key={v.id}>{v.action} · target revision {v.target.revision} · source revision {v.source.revision}<p>{v.reason||'No reason supplied.'}</p><p className="revision">{v.actor_id} · {new Date(v.decided_at).toLocaleString()} · source snapshot {v.source.snapshot_id}</p></li>)}</ol></details>
        </>}
      </section>}</div>
      {listing.experiments.length > 0 && <section aria-labelledby={`${id}-experiments`}><h2 id={`${id}-experiments`}>Evidence awaiting a saved finding</h2>
        {listing.experiments.map(e=><details key={e.test_id}><summary>{e.creative_version} · revision {e.source_revision} · {e.decision?.action.replaceAll('_',' ')??'No saved snapshot'}</summary><EvidenceView value={e}/><p>Use campaign results to review and save a current supported finding. Learning does not collect evidence or save findings when opened.</p></details>)}
      </section>}
    </>}
  </div>;
}
