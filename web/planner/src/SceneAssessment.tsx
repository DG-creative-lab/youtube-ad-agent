import {useEffect,useId,useRef,useState} from 'react';
import {assertCredentialFreeText,serializeIntakeCommand} from './intake-input';
import {cueVtt,parseSceneVtt,rightsExpiry} from './scene-input';
import type {Cue} from './scene-input';
import {SceneRubric} from './SceneRubric';
import type {RubricReference} from './SceneRubric';
import {SceneProduction} from './SceneProduction';
import type {CreativeSpec,ProductionForm} from './SceneProduction';
export type SceneArtifact={analysis_rubric?:RubricReference;id:string;kind:string;title:string;status:string;availability:string;evidence_id?:string;shortlist_id?:string;assessment_id?:string;review_id?:string;decision?:string;mode?:string;
  source?:{title:string;duration_ms:number;cues:Cue[];rights:{basis:string;reference:string;model_processing:boolean;handoff:boolean;expires_at:number|null};authored_example:boolean;video_id:string;source_kind?:string;url?:string;coverage?:string};
  result?:{task_fit:string;interruption:string;currency:string;reason:string;cue_ids:string[];frame_ids?:string[];start_ms:number|null;end_ms:number|null;selectable:boolean;note:string};
  inspection?:{cue_ids:string[];coverage:string;frames:{id:string;at_ms:number;sha256:string}[]};specification?:CreativeSpec;
  handoff?:Record<string,unknown>};
type Candidate={shortlist_id:string;video_id:string;authored:boolean};
export function SceneAssessment({campaign,artifacts,candidate,busy,model,claims,onCommand,onModel,onYoutube,onError}: {
  campaign:string;artifacts:SceneArtifact[];candidate:Candidate|null;busy:boolean;model:boolean;claims:string[];
  onCommand:(body:Record<string,unknown>,download?:boolean)=>string|undefined;onModel:(id:string,inspection?:string)=>void;onError:(text:string)=>void;
  onYoutube:(id:string)=>void;
}) {
  const id=useId();const video=useRef<HTMLVideoElement>(null);
  const heading=useRef<HTMLHeadingElement>(null);const attachmentEpoch=useRef(0);
  const [chosen,setChosen]=useState('');
  const sources=artifacts.filter(a=>a.kind==='scene_evidence'&&(!candidate||a.shortlist_id===candidate.shortlist_id&&(a.source?.video_id===candidate.video_id||a.id===chosen&&a.availability!=='available')));
  const source=sources.find(s=>s.id===(chosen||sources.at(-1)?.id));
  const [chosenAssessment,setChosenAssessment]=useState('');
  const assessments=artifacts.filter(a=>a.kind==='scene_assessment'&&a.evidence_id===source?.id);
  const assessment=assessments.find(a=>a.id===chosenAssessment)??assessments.at(-1);
  const publicVideo=source?.source?.source_kind==='youtube_url';
  const [youtubePreview,setYoutubePreview]=useState('');
  const [urlPermission,setUrlPermission]=useState('');const [urlConsent,setUrlConsent]=useState(false);
  const inspection=artifacts.filter(a=>a.kind==='scene_inspection'&&a.evidence_id===source?.id&&a.status==='current'&&a.availability==='available').at(-1);
  const reviewed=artifacts.filter(a=>a.kind==='scene_review'&&a.assessment_id===assessment?.id&&a.status==='current').at(-1);
  const reviewRecord=artifacts.filter(a=>a.kind==='scene_review'&&a.assessment_id===assessment?.id).at(-1);
  const handoff=artifacts.filter(a=>a.kind==='creative_handoff'&&a.assessment_id===assessment?.id&&a.status==='current').at(-1);
  const specification=artifacts.filter(a=>a.kind==='creative_spec'&&a.review_id===reviewRecord?.id).at(-1);
  const productionKey=reviewRecord?.id??'';
  const [productionDraft,setProductionDraft]=useState<{key:string;value:ProductionForm}|null>(null);
  const [productionSave,setProductionSave]=useState<{key:string;operationId:string}|null>(null);
  const productionDirty=productionDraft?.key===productionKey;
  const [frames,setFrames]=useState<{id:string;at_ms:number;image_url:string}[]>([]);
  const [media,setMedia]=useState('');const [captions,setCaptions]=useState('');const [previewed,setPreviewed]=useState(false);
  const [title,setTitle]=useState('');const [reference,setReference]=useState('');const [basis,setBasis]=useState('owned');
  const [permitted,setPermitted]=useState(false);const [external,setExternal]=useState(false);const [handoffAllowed,setHandoffAllowed]=useState(false);
  const [mediaFile,setMediaFile]=useState<File|null>(null);const [transcript,setTranscript]=useState<File|null>(null);
  const [uploading,setUploading]=useState(false);const [duration,setDuration]=useState(0);
  const [expiry,setExpiry]=useState('');const [now,setNow]=useState(Date.now());
  const [visual,setVisual]=useState(false);const [visualStart,setVisualStart]=useState('0');const [visualEnd,setVisualEnd]=useState('');const [visualDescription,setVisualDescription]=useState('');
  const rightsLive=source?.source?.rights.expires_at==null||source.source.rights.expires_at*1000>now;
  const specificationLive=specification?.specification?.asset_refs.every(a=>a.expires_at==null||a.expires_at*1000>now)??true;
  const [cueStart,setCueStart]=useState('');const [cueEnd,setCueEnd]=useState('');
  const [claimIndices,setClaimIndices]=useState<number[]>([]);
  useEffect(()=>{
    // Only the current artifact for this editor's exact submitted operation acknowledges its save.
    if(productionSave?.key===productionKey&&specification?.id===productionSave.operationId
      &&specification.status==='current'&&specification.availability==='available'){
      setProductionDraft(current=>current?.key===productionKey?null:current);
      setProductionSave(current=>current?.operationId===productionSave.operationId?null:current);
    }
  },[productionSave,productionKey,specification?.id,specification?.status,specification?.availability]);
  useEffect(()=>{if(!chosen&&source)setChosen(source.id);},[chosen,source?.id]);
  useEffect(()=>{attachmentEpoch.current++;heading.current?.focus();return ()=>{attachmentEpoch.current++;};},[candidate?.shortlist_id,candidate?.video_id]);
  useEffect(()=>{setPreviewed(false);setClaimIndices([]);},[source?.id,assessment?.id]);
  useEffect(()=>{setChosenAssessment('');setYoutubePreview('');},[source?.id]);
  useEffect(()=>{const times=[source?.source?.rights.expires_at,...(specification?.specification?.asset_refs.map(a=>a.expires_at)??[])];
    const expires=Math.min(...times.filter((t):t is number=>t!=null&&t*1000>now));if(!Number.isFinite(expires))return;
    const timer=setTimeout(()=>setNow(Date.now()),Math.max(0,Math.min(86400000,expires*1000-Date.now())));return ()=>clearTimeout(timer);
  },[source?.id,source?.source?.rights.expires_at,specification?.id,now]);
  useEffect(()=>{
    setFrames([]);
    if(!inspection||!source?.source||source.availability!=='available'||!rightsLive)return;
    const controller=new AbortController();
    void fetch(`/api/campaign/intake/${encodeURIComponent(campaign)}/scene-frames/${inspection.id}`,{
      headers:{'X-Local-Operator':sessionStorage.getItem('placement-review:operator')??''},signal:controller.signal
    }).then(async response=>{if(!response.ok)throw new Error();return response.json();}).then(data=>{
      if(!controller.signal.aborted)setFrames(data.frames.filter((f:{image_url:string})=>f.image_url.startsWith('data:image/jpeg;base64,')));
    }).catch(()=>{if(!controller.signal.aborted)onError('The sampled frames are unavailable. Inspect the current source again.');});
    return()=>controller.abort();
  },[campaign,inspection?.id,source?.id,source?.availability,rightsLive,onError]);
  useEffect(()=>{
    setMedia('');setCaptions('');setDuration(0);setCueStart('');setCueEnd('');
    if(!source?.source||source.availability!=='available'||!rightsLive||publicVideo)return;
    const controller=new AbortController();let objectUrl='';
    const captionUrl=source.source.cues.some(c=>!c.kind)?URL.createObjectURL(new Blob([cueVtt(source.source.cues)],{type:'text/vtt'})):'';setCaptions(captionUrl);
    void fetch(`/api/campaign/intake/${encodeURIComponent(campaign)}/scene-media/${source.id}`,{
      headers:{'X-Local-Operator':sessionStorage.getItem('placement-review:operator')??''},signal:controller.signal
    }).then(async response=>{if(!response.ok)throw new Error('Source media is unavailable. Reopen or attach a fresh source.');return response.blob();})
      .then(blob=>{if(!controller.signal.aborted){objectUrl=URL.createObjectURL(blob);setMedia(objectUrl);}})
      .catch(()=>{if(!controller.signal.aborted)onError('Could not load the private scene preview.');});
    return ()=>{controller.abort();URL.revokeObjectURL(captionUrl);if(objectUrl)URL.revokeObjectURL(objectUrl);};
  },[campaign,source?.id,source?.availability,rightsLive,publicVideo]);
  function safe(value:string,set:(v:string)=>void){try{assertCredentialFreeText(value);set(value);}catch{set('');onError('Keep provider credentials out of scene evidence.');}}
  async function attach(){
    if(!candidate||!mediaFile||(!visual&&!transcript)||!permitted)return;
    const epoch=attachmentEpoch.current;
    setUploading(true);
    try{
      if(mediaFile.size>3_000_000||(transcript?.size??0)>24_000)throw new Error('Use an MP4 up to 3 MB and a timed transcript up to 24 KB.');
      const cues:Cue[]=visual?[{id:'visual-1',start_ms:Math.round(Number(visualStart)*1000),end_ms:Math.round(Number(visualEnd)*1000),text:'',kind:'visual_window',operator_description:visualDescription}]:parseSceneVtt(await transcript!.text());
      if(visual&&(!visualDescription.trim()||!Number.isFinite(cues[0].start_ms)||!Number.isFinite(cues[0].end_ms)||cues[0].start_ms<0||cues[0].end_ms<=cues[0].start_ms))throw new Error('Describe a visual window with valid start and end times. No captions will be invented.');
      const expiresAt=rightsExpiry(expiry);
      if(expiresAt!==null&&expiresAt*1000<=Date.now())throw new Error('The source rights have already expired.');
      const raw=await mediaFile.arrayBuffer();
      const bytes=new Uint8Array(raw);let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
      // Duration is confirmed by ffprobe server-side; this preliminary value
      // comes from an isolated browser media element and never grants authority.
      const url=URL.createObjectURL(mediaFile);const probe=document.createElement('video');probe.preload='metadata';probe.src=url;
      const ms=await new Promise<number>((resolve,reject)=>{const timer=window.setTimeout(()=>reject(new Error('Could not read MP4 duration.')),5000);
        probe.onloadedmetadata=()=>{clearTimeout(timer);resolve(Math.round(probe.duration*1000));};probe.onerror=()=>{clearTimeout(timer);reject(new Error('Use a playable MP4.'));};}).finally(()=>{probe.removeAttribute('src');probe.load();URL.revokeObjectURL(url);});
      const body={action:'attach',shortlist_id:candidate.shortlist_id,video_id:candidate.video_id,
        evidence:{title,duration_ms:ms,cues,rights:{basis,reference,analysis:true,preview:true,model_processing:external,handoff:handoffAllowed,expires_at:expiresAt}},media_base64:btoa(binary)};
      if(!Number.isFinite(ms)||ms<1000||ms>600000||cues.at(-1)!.end_ms>ms)throw new Error('Use media between one second and ten minutes, with all cues inside its duration.');
      serializeIntakeCommand(body);if(attachmentEpoch.current===epoch)onCommand(body);
    }catch(error){if(attachmentEpoch.current===epoch)onError(error instanceof Error?error.message:'Could not attach this source.');}
    finally{if(attachmentEpoch.current===epoch)setUploading(false);}
  }
  const disabled=busy||uploading;
  const available=source?.availability==='available'&&source.status==='current'&&rightsLive;
  const assessed=assessment?.status==='current'&&assessment.availability==='available';
  return <section className="scene-assessment" aria-label="Scene evidence and creative handoff">
    <h2 ref={heading} tabIndex={-1}>Scene evidence and creative handoff</h2>
    <p>Objective: verified product first use. Evidence supports a proposed task; operator preview judges the visual moment and interruption.</p>
    {candidate&&<details open={!sources.length}><summary>Analyse the public YouTube URL</summary>
      <p>Analyse the publisher video at <a href={'https://www.youtube.com/watch?v='+candidate.video_id} target="_blank" rel="noopener noreferrer">youtube.com/watch?v={candidate.video_id}</a>. No ownership or media upload is required.</p>
      <label htmlFor={id+'-url-reference'}>Public source-use reference</label><input id={id+'-url-reference'} value={urlPermission} maxLength={400} disabled={disabled} onChange={e=>safe(e.target.value,setUrlPermission)} />
      <label><input type="checkbox" checked={urlConsent} disabled={disabled} onChange={e=>setUrlConsent(e.target.checked)} />I confirm this public source may be processed by the selected provider for this campaign and referenced in a creative brief</label>
      <p>This records your source-use attestation, not ownership or production rights. Gemini access and scene quality need verification.</p>
      <button type="button" disabled={disabled||!urlConsent||!urlPermission.trim()} onClick={()=>onCommand({action:'attach_url',shortlist_id:candidate.shortlist_id,video_id:candidate.video_id,permission_reference:urlPermission,expires_at:null})}>Use public YouTube URL</button>
    </details>}
    {candidate&&<details open={!sources.length}><summary>Attach permitted evidence for {candidate.video_id}</summary>
      {candidate.authored&&candidate.video_id==='demoEdit001'&&<button disabled={disabled} onClick={()=>onCommand({action:'example',shortlist_id:candidate.shortlist_id,video_id:candidate.video_id})}>Load original tutorial example</button>}
      <p>Supply media independently of YouTube. Record permission for each use. No URL fetching or caption scraping occurs.</p>
      <label htmlFor={id+'-title'}>Source title</label><input id={id+'-title'} value={title} maxLength={120} disabled={disabled} onChange={e=>safe(e.target.value,setTitle)} />
      <label htmlFor={id+'-basis'}>Rights basis</label><select id={id+'-basis'} value={basis} disabled={disabled} onChange={e=>setBasis(e.target.value)}><option value="owned">Owned</option><option value="creator_supplied">Creator supplied</option><option value="licensed">Licensed</option></select>
      <label htmlFor={id+'-reference'}>Permission or license reference</label><input id={id+'-reference'} value={reference} maxLength={400} disabled={disabled} onChange={e=>safe(e.target.value,setReference)} />
      <label htmlFor={id+'-expiry'}>Rights valid until · optional</label><input id={id+'-expiry'} type="datetime-local" value={expiry} disabled={disabled} onChange={e=>setExpiry(e.target.value)} />
      <label><input type="checkbox" checked={permitted} disabled={disabled} onChange={e=>setPermitted(e.target.checked)} />I have permission for private analysis and preview</label>
      <label><input type="checkbox" checked={external} disabled={disabled} onChange={e=>setExternal(e.target.checked)} />External model processing is permitted</label>
      <label><input type="checkbox" checked={handoffAllowed} disabled={disabled} onChange={e=>setHandoffAllowed(e.target.checked)} />A creative production brief may reference this source</label>
      <label htmlFor={id+'-media'}>Source video · MP4, up to 3 MB</label><input id={id+'-media'} type="file" accept="video/mp4,.mp4" disabled={disabled} onChange={e=>setMediaFile(e.target.files?.[0]??null)} />
      <label><input type="checkbox" checked={visual} disabled={disabled} onChange={e=>setVisual(e.target.checked)} />Use a visual window without supplied captions</label>
      {visual&&<><label htmlFor={id+'-visual-start'}>Visual window start · seconds</label><input id={id+'-visual-start'} type="number" min="0" step="0.001" value={visualStart} disabled={disabled} onChange={e=>setVisualStart(e.target.value)} />
        <label htmlFor={id+'-visual-end'}>Visual window end · seconds</label><input id={id+'-visual-end'} type="number" min="0" step="0.001" value={visualEnd} disabled={disabled} onChange={e=>setVisualEnd(e.target.value)} />
        <label htmlFor={id+'-visual-description'}>Operator description of the visual window · not a transcript</label><textarea id={id+'-visual-description'} value={visualDescription} maxLength={400} disabled={disabled} onChange={e=>safe(e.target.value,setVisualDescription)} /></>}
      <label htmlFor={id+'-vtt'}>Timed transcript · WebVTT, up to 40 cues</label><input id={id+'-vtt'} type="file" accept=".vtt,text/vtt" disabled={disabled} onChange={e=>setTranscript(e.target.files?.[0]??null)} />
      <button disabled={disabled||!title.trim()||!reference.trim()||!permitted||!mediaFile||(!visual&&!transcript)||visual&&(!visualDescription.trim()||!visualEnd)} onClick={()=>void attach()}>{uploading?'Checking source…':'Attach scene evidence'}</button>
    </details>}
    {sources.length>0&&<><label htmlFor={id+'-source'}>Saved scene evidence</label><select id={id+'-source'} value={source?.id??''} disabled={disabled} onChange={e=>setChosen(e.target.value)}>{sources.map(s=><option key={s.id} value={s.id}>{s.source?.title??s.title} · {s.status}</option>)}</select></>}
    {source&&!available&&<p role="status">This scene evidence is stale or unavailable. Attach a new version against the current brief and shortlist.</p>}
    {source?.source&&available&&<>
      {assessment&&<SceneRubric rubric={assessment.analysis_rubric} />}
      {publicVideo?<><p>Public publisher video · {source.source.coverage}</p>
        <p>One Gemini AI Studio scan. Maximum reservation: US$1 from your OpenRouter account; actual usage may be lower. Full model input capacity is reserved. Playback and exact timing remain subject to review.</p>
        <button type="button" disabled={disabled||assessments.length>0} onClick={()=>onYoutube(source.id)}>Analyse YouTube URL with Gemini</button>
        <button type="button" disabled={disabled} onClick={()=>setYoutubePreview('https://www.youtube-nocookie.com/embed/'+source.source!.video_id+'?rel=0')}>Load publisher playback</button>
        {youtubePreview&&<iframe title="Publisher YouTube playback" width="960" height="540" src={youtubePreview} loading="lazy" referrerPolicy="strict-origin-when-cross-origin" allow="fullscreen; encrypted-media" allowFullScreen />}
        <p><a href={source.source.url+(assessment?.result?.start_ms!=null?'&t='+Math.floor(assessment.result.start_ms/1000)+'s':'')} target="_blank" rel="noopener noreferrer">Open publisher video on YouTube for playback review</a>. Playback is operator-attested; an unavailable embed does not confirm the scene.</p>
      </>:<>
      <p>{source.source.authored_example?'Original authored example · silent illustrated tutorial. This is not a model-quality result.':'Independent operator-supplied source. Permission is recorded by the operator.'}</p>
      <details><summary>Source permissions</summary><p>{source.source.rights.basis}: {source.source.rights.reference}</p>
        <p>External model processing: {source.source.rights.model_processing?'permitted':'not permitted'}. Creative handoff: {source.source.rights.handoff?'permitted':'not permitted'}.
          {source.source.rights.expires_at!=null&&<> Expires {new Date(source.source.rights.expires_at*1000).toISOString()}.</>}</p></details>
      {media&&<video ref={video} controls width={960} height={540} preload="metadata" playsInline aria-label="Private tutorial preview" aria-describedby={id+'-windows'} src={media} onLoadedMetadata={e=>setDuration(Math.round(e.currentTarget.duration*1000))}>
        {captions&&<track kind="captions" label="Supplied timed transcript" srcLang="und" src={captions} default />}</video>}
      <ol id={id+'-windows'}>{source.source.cues.map(c=><li key={c.id}>{(c.start_ms/1000).toFixed(1)}–{(c.end_ms/1000).toFixed(1)}s · {c.kind?'Operator description, not supplied captions: ':''}{c.text||c.operator_description}</li>)}</ol>
      <button disabled={disabled} onClick={()=>onCommand({action:'assess',evidence_id:source.id})}>Prepare keyless scene assessment</button>
      {model&&<button disabled={disabled||!source.source.rights.model_processing||source.source.cues.some(c=>c.kind)&&!inspection} onClick={()=>onModel(source.id,inspection?.id)}>{inspection?'Assess sampled frames with campaign model':'Assess with campaign model'}</button>}
      <details><summary>Propose a window after reviewing the evidence</summary>
        <label htmlFor={id+'-start'}>First supporting cue</label><select id={id+'-start'} value={cueStart} disabled={disabled} onChange={e=>setCueStart(e.target.value)}><option value="">Choose cue</option>{source.source.cues.map(c=><option key={c.id} value={c.id}>{c.id} · {c.start_ms/1000}s</option>)}</select>
        <label htmlFor={id+'-end'}>Last supporting cue</label><select id={id+'-end'} value={cueEnd} disabled={disabled} onChange={e=>setCueEnd(e.target.value)}><option value="">Choose cue</option>{source.source.cues.map(c=><option key={c.id} value={c.id}>{c.id} · {c.end_ms/1000}s</option>)}</select>
        <p>This records your proposed task match and possible break, with workflow currency unknown. It is a human judgment, not a model result.</p>
        <button disabled={disabled} onClick={()=>{
          const cues=source.source!.cues;const first=cues.findIndex(c=>c.id===cueStart),last=cues.findIndex(c=>c.id===cueEnd);
          const ids=first>=0&&last>=first?cues.slice(first,last+1).map(c=>c.id):assessment?.result?.cue_ids.length?assessment.result.cue_ids:cues.slice(0,6).map(c=>c.id);
          onCommand({action:'inspect',evidence_id:source.id,cue_ids:ids});
        }}>Inspect selected moment</button>
        <button disabled={disabled||!cueStart||!cueEnd} onClick={()=>{
          const cues=source.source!.cues;const start=cues.findIndex(c=>c.id===cueStart);const end=cues.findIndex(c=>c.id===cueEnd);
          onCommand({action:inspection?'propose_visual':'propose',evidence_id:source.id,...(inspection&&{inspection_id:inspection.id}),proposal:{task_fit:'match',interruption:'proposed_break',currency:'unknown',reason:'task_demonstrated',cue_ids:cues.slice(start,end+1).map(c=>c.id),...(inspection&&{frame_ids:inspection.inspection!.frames.map(f=>f.id)})}});
        }}>Save operator scene proposal</button>
      </details>
      {inspection?.inspection&&<article aria-label="Sampled scene evidence"><h3>Sampled scene evidence</h3><p>{inspection.inspection.coverage}</p>
        <div className="scene-frames">{frames.map(f=><figure key={f.id}><img width={320} height={180} src={f.image_url} alt={'Scene sample at '+f.at_ms/1000+' seconds; '+source.source!.title} /><figcaption>Decoded presentation time: {f.at_ms/1000}s · {f.id}</figcaption></figure>)}</div>
      </article>}
      </>}
    </>}
    {source&&<button disabled={disabled} onClick={()=>onCommand({action:'forget',evidence_id:source.id})}>Withdraw and erase this scene source</button>}
    {publicVideo&&assessments.length>1&&<><label htmlFor={id+'-proposal'}>Video scene proposal</label><select id={id+'-proposal'} value={assessment?.id??''} disabled={disabled} onChange={e=>setChosenAssessment(e.target.value)}>{assessments.map((a,i)=><option key={a.id} value={a.id}>Proposal {i+1} · {a.result?.task_fit} · {a.result?.start_ms==null?'no supported moment':a.result.start_ms/1000+'s'}</option>)}</select></>}
    {assessment&&<article aria-label="Saved scene assessment"><h3>Scene assessment · {assessment.status}</h3><p>Mode: {assessment.mode?.replaceAll('_',' ')}.</p>
      <p>Task fit: {assessment.result?.task_fit}. Interruption: {assessment.result?.interruption}. Workflow currency: {assessment.result?.currency}.</p>
      <p>{assessment.result?.note}</p>
      {assessment.result?.start_ms!=null&&<p>Proposed window: {assessment.result.start_ms/1000}–{assessment.result.end_ms!/1000}s. Supporting cues: {assessment.result.cue_ids.join(', ')}.</p>}
      {!assessment.result?.selectable&&<p>No selectable moment is supported by this assessment. Supply better evidence or review and propose a supported window.</p>}
      {available&&assessed&&<>
        <button disabled={disabled||(!publicVideo&&(!media||!duration))||assessment.result?.start_ms==null} onClick={()=>{if(publicVideo&&assessment.result?.start_ms!=null){setYoutubePreview('https://www.youtube-nocookie.com/embed/'+source!.source!.video_id+'?start='+Math.floor(assessment.result.start_ms/1000)+'&end='+Math.ceil(assessment.result.end_ms!/1000)+'&rel=0');}else if(video.current&&assessment.result?.start_ms!=null){video.current.currentTime=assessment.result.start_ms/1000;video.current.focus();}}}>Go to proposed moment</button>
        <label><input type="checkbox" checked={previewed} disabled={disabled||(!publicVideo&&(!media||Math.abs(duration-source!.source!.duration_ms)>250))} onChange={e=>setPreviewed(e.target.checked)} />I previewed the moment and reviewed the task fit and interruption</label>
        {claims.length>0?<fieldset disabled={disabled}><legend>Approved claims supported for this scene and task · select only applicable wording</legend>{claims.slice(0,10).map((claim,index)=><label key={index}><input type="checkbox" checked={claimIndices.includes(index)} onChange={e=>setClaimIndices(current=>e.target.checked?[...current,index]:current.filter(i=>i!==index))} />{claim}</label>)}</fieldset>:<p>No approved advertising claims are available. The brief will carry no claim wording.</p>}
        <button disabled={disabled||!previewed||!assessment.result?.selectable} onClick={()=>onCommand({action:'review',assessment_id:assessment.id,decision:'select',previewed:true,claim_indices:claimIndices})}>Select this moment</button>
        <button disabled={disabled} onClick={()=>onCommand({action:'review',assessment_id:assessment.id,decision:'reject',previewed:false,claim_indices:[]})}>Reject this moment</button>
      </>}
    </article>}
    {reviewed&&<p role="status">Current review: {reviewed.decision==='select'?'selected for creative preparation':'rejected'}.</p>}
    {/* Keep unsaved local fields through a denied-command refresh, hidden until current authority returns. */}
    {reviewRecord?.decision==='select'&&<div hidden={!available||reviewed?.id!==reviewRecord.id}><SceneProduction key={productionKey} reviewId={reviewRecord.id} saved={specification?.specification} busy={disabled||!available||reviewed?.id!==reviewRecord.id} draft={productionDraft?.key===productionKey?productionDraft.value:undefined}
      onDraftChange={change=>setProductionDraft(current=>({key:productionKey,value:change(current?.key===productionKey?current.value:null)}))}
      onDiscard={()=>{setProductionDraft(null);setProductionSave(null);}}
      onCommand={body=>{const operationId=onCommand(body);if(operationId)setProductionSave({key:productionKey,operationId});}} onError={onError} /></div>}
    {productionDirty&&available&&reviewed?.decision==='select'&&<p role="status">Save or discard unsaved production references before preparing or downloading a handoff.</p>}
    {!specificationLive&&<p role="status">An asset reference has expired. Update production references before exporting.</p>}
    {reviewed?.decision==='select'&&available&&<button disabled={disabled||Boolean(productionDirty)||!source?.source?.rights.handoff||!specificationLive} onClick={()=>{if(!productionDirty)onCommand({action:'export',review_id:reviewed.id});}}>Prepare reviewed creative handoff</button>}
    {handoff?.handoff&&handoff.availability==='available'&&available&&specificationLive&&<article aria-label="Reviewed creative handoff"><h3>Reviewed creative handoff</h3>
      <p>{String(handoff.handoff.product_task)}</p><p>Unapproved production brief. Live product generation, package approval and delivery remain separate.</p>
      <details><summary>Inspect production and test details</summary><pre>{JSON.stringify(handoff.handoff,null,2)}</pre></details>
      <button disabled={disabled||Boolean(productionDirty)} onClick={()=>{if(!productionDirty)onCommand({action:'export',review_id:reviewed!.id},true);}}>Download creative brief</button></article>}
  </section>;
}
