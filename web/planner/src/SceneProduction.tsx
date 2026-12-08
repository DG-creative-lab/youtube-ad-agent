import {useEffect,useId,useRef,useState} from 'react';
import {serializeIntakeCommand} from './intake-input';
import {rightsExpiry} from './scene-input';
type Asset={id:string;sha256:string;approval_reference:string;rights_reference:string;expires_at:number|null};
export type CreativeSpec={cta:string;destination_url:string;restrictions:string;asset_refs:Asset[]};
type Row=Asset&{row:string;expiry:string};
function localTime(seconds:number){const date=new Date(seconds*1000);return new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,19);}
export function SceneProduction({reviewId,saved,busy,dirty,onDirtyChange,onCommand,onError}:{reviewId:string;saved?:CreativeSpec;busy:boolean;dirty:boolean;onDirtyChange:(dirty:boolean)=>void;
  onCommand:(body:Record<string,unknown>)=>void;onError:(message:string)=>void}) {
  const id=useId();const alive=useRef(true);const versions=useRef<Record<string,number>>({});
  const [cta,setCta]=useState(saved?.cta??'Choose to try this product task; skip and resume remain available.');
  const [destination,setDestination]=useState(saved?.destination_url??'');
  const [restrictions,setRestrictions]=useState(saved?.restrictions??'Use only the exact approved assets and supported claims. Source preview rights do not grant production use.');
  const [assets,setAssets]=useState<Row[]>(()=>saved?.asset_refs.map(a=>({...a,row:crypto.randomUUID(),
    expiry:a.expires_at==null?'':localTime(a.expires_at)}))??[]);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
  function update(row:string,values:Partial<Row>){onDirtyChange(true);setAssets(current=>current.map(a=>a.row===row?{...a,...values}:a));}
  async function fingerprint(row:string,file:File|undefined){
    const generation=(versions.current[row]??0)+1;versions.current[row]=generation;update(row,{sha256:''});
    if(!file)return;
    try{
      if(file.size>20_000_000)throw new Error('Choose an asset up to 20 MB for local fingerprinting.');
      const raw=await file.arrayBuffer();const digest=await crypto.subtle.digest('SHA-256',raw);
      if(alive.current&&versions.current[row]===generation)update(row,{sha256:Array.from(new Uint8Array(digest),x=>x.toString(16).padStart(2,'0')).join('')});
    }catch(failure){if(alive.current)onError(failure instanceof Error?failure.message:'Could not fingerprint the asset.');}
  }
  function discard(){
    versions.current={}; // In-flight fingerprints cannot restore discarded edits.
    setCta(saved?.cta??'Choose to try this product task; skip and resume remain available.');
    setDestination(saved?.destination_url??'');
    setRestrictions(saved?.restrictions??'Use only the exact approved assets and supported claims. Source preview rights do not grant production use.');
    setAssets(saved?.asset_refs.map(a=>({...a,row:crypto.randomUUID(),expiry:a.expires_at==null?'':localTime(a.expires_at)}))??[]);
    onDirtyChange(false);
  }
  function save(){
    try{
      const specification:CreativeSpec={cta,destination_url:destination,restrictions,asset_refs:assets.map(({row,expiry,...a})=>{
        void row;return {...a,expires_at:rightsExpiry(expiry)};
      })};
      serializeIntakeCommand(specification);
      onCommand({action:'configure_handoff',review_id:reviewId,specification});
    }catch(failure){onError(failure instanceof Error?failure.message:'Check the production references.');}
  }
  return <details><summary>Production references and destination</summary>
    <p>Record the exact assets approved for these cuts. References are operator attestations; this does not verify asset bytes, grant campaign approval or create a playable.</p>
    <label htmlFor={id+'-cta'}>Call to action</label><input id={id+'-cta'} value={cta} maxLength={120} disabled={busy} onChange={e=>{onDirtyChange(true);setCta(e.target.value);}} />
    <label htmlFor={id+'-destination'}>Destination reference · optional HTTPS URL</label><input id={id+'-destination'} type="url" value={destination} maxLength={1000} disabled={busy} onChange={e=>{onDirtyChange(true);setDestination(e.target.value);}} />
    <p>The destination task comes from the saved campaign. A URL is a reference; availability and successful first use remain unverified.</p>
    <label htmlFor={id+'-restrictions'}>Production restrictions</label><textarea id={id+'-restrictions'} value={restrictions} maxLength={400} disabled={busy} onChange={e=>{onDirtyChange(true);setRestrictions(e.target.value);}} />
    {assets.map((asset,index)=><fieldset key={asset.row} disabled={busy}><legend>Approved asset reference {index+1}</legend>
      <label htmlFor={id+asset.row+'-ref'}>Asset name or library reference {index+1}</label><input id={id+asset.row+'-ref'} value={asset.id} maxLength={80} onChange={e=>update(asset.row,{id:e.target.value})} />
      <label htmlFor={id+asset.row+'-file'}>Fingerprint asset file {index+1} · stays on this device</label><input id={id+asset.row+'-file'} type="file" onChange={e=>void fingerprint(asset.row,e.target.files?.[0])} />
      {asset.sha256&&<p>Recorded exact asset version. File bytes are not uploaded or included in the brief.</p>}
      <label htmlFor={id+asset.row+'-approval'}>Approval reference {index+1}</label><input id={id+asset.row+'-approval'} value={asset.approval_reference} maxLength={300} onChange={e=>update(asset.row,{approval_reference:e.target.value})} />
      <label htmlFor={id+asset.row+'-rights'}>Production rights reference {index+1}</label><input id={id+asset.row+'-rights'} value={asset.rights_reference} maxLength={300} onChange={e=>update(asset.row,{rights_reference:e.target.value})} />
      <label htmlFor={id+asset.row+'-expiry'}>Asset rights valid until {index+1} · optional</label><input id={id+asset.row+'-expiry'} type="datetime-local" step="1" value={asset.expiry} onChange={e=>update(asset.row,{expiry:e.target.value})} />
      <button onClick={()=>{onDirtyChange(true);setAssets(current=>current.filter(a=>a.row!==asset.row));}}>Remove asset reference {index+1}</button>
    </fieldset>)}
    <button disabled={busy||assets.length>=10} onClick={()=>{onDirtyChange(true);setAssets(current=>[...current,{row:crypto.randomUUID(),id:'',sha256:'',approval_reference:'',rights_reference:'',expires_at:null,expiry:''}]);}}>Add approved asset reference</button>
    {!assets.length&&<p>No approved production assets are referenced. The brief will state that assets are still needed.</p>}
    {dirty&&<button type="button" disabled={busy} onClick={discard}>Discard production changes</button>}
    <button disabled={busy||!cta.trim()||!restrictions.trim()||assets.some(a=>!a.sha256||!a.id.trim()||!a.approval_reference.trim()||!a.rights_reference.trim())} onClick={save}>Save production references</button>
  </details>;
}
