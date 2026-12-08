export type Cue = {id:string;start_ms:number;end_ms:number;text:string;kind?:'visual_window';operator_description?:string};
export function rightsExpiry(value:string):number|null {
  if(!value)return null;
  const epoch=Math.floor(new Date(value).getTime()/1000);
  if(!Number.isFinite(epoch)||epoch<=0)throw new Error('Use a valid future rights expiry, or leave it empty.');
  return epoch;
}
export function parseSceneVtt(text:string):Cue[] {
  const clean=text.replace(/^\uFEFF/,'').replaceAll('\r','');
  if (!/^WEBVTT(?:\n|$)/.test(clean)) throw new Error('Attach a WebVTT timed transcript.');
  const blocks=clean.trim().split(/\n\s*\n/).slice(1);
  const time=(value:string)=>{
    if(!/^(?:\d{2}:)?\d{2}:\d{2}\.\d{3}$/.test(value))throw new Error('Use standard WebVTT timestamps.');
    const parts=value.split(':').map(Number);
    if(parts.at(-1)!>=60||parts.at(-2)!>=60)throw new Error('Use valid transcript timestamps.');
    return Math.round(parts.reduce((a,x)=>a*60+x,0)*1000);
  };
  const cues=blocks.map((block,index)=>{
    const lines=block.split('\n');
    const line=lines.findIndex(x=>x.includes(' --> '));
    if(line<0||line>1)throw new Error('Use caption cues without WebVTT styles or regions.');
    const times=lines[line].split(' --> ');
    return {id:'cue-'+(index+1),start_ms:time(times[0]),end_ms:time(times[1]),text:lines.slice(line+1).join(' ')};
  });
  let end=0;
  for(const cue of cues){
    if(cue.start_ms<end||cue.end_ms<=cue.start_ms||!cue.text.trim()||cue.text.length>400)throw new Error('Use ordered non-overlapping cues with 1–400 characters.');
    end=cue.end_ms;
  }
  if(!cues.length||cues.length>40)throw new Error('Use 1–40 transcript cues.');
  return cues;
}
export function cueVtt(cues:Cue[]):string {
  const time=(n:number)=>new Date(n).toISOString().slice(11,23);
  return 'WEBVTT\n\n'+cues.filter(c=>!c.kind).map(c=>`${time(c.start_ms)} --> ${time(c.end_ms)}\n${c.text.replaceAll('-->','→').replaceAll('<','‹')}\n`).join('\n');
}
