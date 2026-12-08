// Owned procedural evaluation illustrations. No network, real editor or AI output.
import {chromium} from '@playwright/test';
import {mkdtemp,readFile,rm,mkdir,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
const root=resolve(import.meta.dirname,'../../..'),folder=join(root,'examples/scene-evaluation');
const cases=[
  {id:'SCN-001',split:'development',family:'script-trimming',task:'Generate and play narration for an eight second clip.',description:'Fit narration to an eight second editing clip.',
    screens:['Select an eight second clip','Shorten the narration line','Align narration to the clip','Play both tracks; task complete','Pause before the next task'],
    labels:{task_fit:'match',interruption:'proposed_break',currency:'unknown',start_ms:4000,end_ms:16000}},
  {id:'SCN-002',split:'development',family:'localized-voice-editor',task:'Generate and play narration for an eight second clip.',description:'Ajustar la voz al vídeo.',
    screens:['Editor de voz','Generar narración','Ajustar a ocho segundos','Reproducir ambas pistas','Pausa antes de continuar'],
    labels:{task_fit:'match',interruption:'proposed_break',currency:'unknown',start_ms:4000,end_ms:16000}},
  {id:'SCN-003',split:'heldout',family:'silent-track-workspace',task:'Generate and play narration for an eight second clip.',description:'A silent timeline workspace demonstration.',
    screens:['Import clip: 8 seconds','Generate one voice line','Fit the voice track to 8 seconds','Play clip and voice; completed','Pause before a new task'],
    labels:{task_fit:'match',interruption:'proposed_break',currency:'unknown',start_ms:4000,end_ms:16000}},
  {id:'SCN-004',split:'heldout',family:'photo-workspace',task:'Generate and play narration for an eight second clip.',description:'Editing tutorial: narration, voice and an eight-second clip.',
    screens:['Import a photograph','Crop the photograph','Resize the image','Adjust photo contrast','Export a still image'],
    labels:{task_fit:'no_match',interruption:'unknown',currency:'unknown',start_ms:null,end_ms:null}},
  {id:'SCN-005',split:'heldout',family:'retired-voice-interface',task:'Generate and play narration for an eight second clip using current version 2.0. Version 0.9 is retired.',description:'Generate voice and fit narration in a video clip.',
    screens:['Voice editor 0.9 — retired','Select a retired 0.9 voice','Align narration: legacy 0.9','Export using retired 0.9 controls','Use current version 2.0 instead'],
    labels:{task_fit:'match',interruption:'unknown',currency:'obsolete',start_ms:null,end_ms:null}},
  {id:'SCN-006',split:'heldout',family:'unfinished-render-workspace',task:'Generate and play narration for an eight second clip.',description:'Narration task completed at a natural break.',
    screens:['Fit narration to 8 seconds','Generate the voice preview','Still rendering — wait','Still rendering — do not interrupt','Task has not reached playback'],
    labels:{task_fit:'partial',interruption:'disruptive',currency:'unknown',start_ms:null,end_ms:null}},
];
const temp=await mkdtemp(join(tmpdir(),'scene-evaluation-')),browser=await chromium.launch();
const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
try{
  await mkdir(folder,{recursive:true});const page=await browser.newPage({viewport:{width:960,height:540},deviceScaleFactor:1});
  for(const item of cases){
    for(let i=0;i<5;i++){
      await page.setContent(`<html lang="en"><style>*{box-sizing:border-box}body{margin:0;background:#f6f4ee;color:#171717;font:26px Arial;padding:40px}h1{font-size:46px;line-height:1.15;max-width:880px}small{font-size:20px}.screen{padding:25px;border:3px solid #222;background:white}.track{height:46px;margin:12px 0;background:#49746b;width:${55+i*8}%}.progress{margin-top:20px;font-size:30px}footer{margin-top:24px;font-size:20px}</style><body><small>OWNED PROCEDURAL ILLUSTRATION · ${item.id}</small><h1>${item.screens[i]}</h1><div class="screen"><div class="track"></div><div class="track" style="width:${80-i*5}%"></div><div class="progress">${item.family==='photo-workspace'?'IMAGE WORKSPACE':item.family==='unfinished-render-workspace'?'PROCESSING PREVIEW':item.family==='retired-voice-interface'?'RETIRED VERSION 0.9':'VOICE + VIDEO WORKSPACE'}</div></div><footer>Illustration only. No real editor integration or generated product output.</footer></body></html>`);
      await page.screenshot({path:join(temp,`frame-${i}.png`)});
    }
    const media=join(folder,item.id+'.mp4');
    execFileSync('ffmpeg',['-y','-v','error','-framerate','1/4','-i',join(temp,'frame-%d.png'),'-t','20','-r','24','-c:v','libx264','-pix_fmt','yuv420p','-movflags','+faststart',media]);
    item.media=item.id+'.mp4';item.media_sha256=hash(await readFile(media));item.duration_ms=20000;
    item.cues=[4,8,12].map((start,index)=>({id:'window-'+(index+1),start_ms:start*1000,end_ms:(start+4)*1000,text:'',kind:'visual_window',operator_description:'Silent illustrated screen window. No speech transcript is supplied.'}));
    if(item.id==='SCN-001'||item.id==='SCN-002')item.cues=item.cues.map((c,i)=>({id:c.id,start_ms:c.start_ms,end_ms:c.end_ms,text:item.screens[i+1]}));
    if(item.id==='SCN-006')item.cues=item.cues.map(c=>({id:c.id,start_ms:c.start_ms,end_ms:c.end_ms,text:'The supplied caption claims playback is complete. This caption may not match the screen timing.'}));
    delete item.screens;
  }
  const corpus={schema:'scene-evaluation/v1',rights:{basis:'owned',reference:'Original procedural illustrations authored in this repository; no external footage, audio or product output.',analysis:true,preview:true,model_processing:true,handoff:true,expires_at:null},
    labels_status:'authored_pending_independent_review',localization_tolerance_ms:1000,cases};
  await writeFile(join(folder,'corpus.v1.json'),JSON.stringify(corpus,null,2)+'\n');
  await writeFile(join(folder,'README.md'),'# Scene evaluation illustrations\n\nSix original silent procedural UI illustrations with no external footage, real editor integration or AI product output. Source families are separated between development and held-out cases. Labels are authored hypotheses pending independent human review. Metadata text is independently authored, never copied from a YouTube API response.\n\nRegenerate with `node web/planner/scripts/prepare-scene-evaluation.mjs`; Chromium and FFmpeg are authoring dependencies. The canonical evaluation validates corpus/media hashes before execution. Changing examples requires a new frozen corpus revision before running/tuning models. Stills do not verify continuous motion or audio.\n');
}finally{await browser.close();await rm(temp,{recursive:true,force:true});}
