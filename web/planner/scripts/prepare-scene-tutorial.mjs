// Original procedural teaching asset. No external footage, audio or AI calls.
import {chromium} from '@playwright/test';
import {mkdtemp,readFile,rm,mkdir,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
const root=resolve(import.meta.dirname,'../../..');
const folder=join(root,'examples/scene-tutorial');
const evidence=JSON.parse(await readFile(join(folder,'evidence.json'),'utf8'));
const temp=await mkdtemp(join(tmpdir(),'original-scene-'));
const browser=await chromium.launch();
try {
  const page=await browser.newPage({viewport:{width:960,height:540},deviceScaleFactor:1});
  for(let index=0;index<5;index++) {
    const heading=['Set an eight-second clip','Shorten the narration line','Align narration and play','Pause on the completed task','Next task: adjust music'][index];
    const cue=evidence.cues[index===0?0:index<3?1:index===3?2:3];
    const line=index<2?'The room had not changed, but one small light made it feel like home.':'One small light made the room feel like home.';
    await page.setContent(`<html lang="en"><style>*{box-sizing:border-box}body{margin:0;background:#faf9f6;color:#171717;font:22px Arial;padding:42px}h1{font-size:36px;margin:18px 0}p{max-width:860px;line-height:1.4}.track{height:56px;margin:14px 0;background:#ddd;position:relative}.clip{background:#222;color:white;height:100%;padding:16px;width:80%}.voice{background:#49746b;color:white;height:100%;padding:16px;width:${index<2?96:80}%}.mark{position:absolute;left:80%;height:210px;border-right:3px solid #ad522f;top:-40px}.labels{display:flex;justify-content:space-between;font:18px monospace}small{font-size:16px}.cue{font-size:19px;border-top:1px solid #bbb;padding-top:15px}</style><body><small>ORIGINAL SILENT TUTORIAL · ILLUSTRATED WORKFLOW</small><h1>${heading}</h1><p>Example narration: “${line}”</p><div class="labels"><span>00:00</span><span>00:04</span><span>00:08 ← clip end</span><span>00:10</span></div><div class="track"><div class="clip">VIDEO · eight seconds</div><div class="mark"></div></div><div class="track"><div class="voice">NARRATION · ${index<2?'too long':'aligned'}</div></div><p class="cue">${cue.text}</p><small>Illustration only. No editor integration or generated output is being demonstrated.</small></body></html>`);
    await page.screenshot({path:join(temp,`frame-${index}.png`)});
  }
  await mkdir(folder,{recursive:true});
  execFileSync('ffmpeg',['-y','-v','error','-framerate','1/4','-i',join(temp,'frame-%d.png'),'-t','20','-r','24','-c:v','libx264','-pix_fmt','yuv420p','-movflags','+faststart',join(folder,'tutorial.mp4')]);
  const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
  await writeFile(join(folder,'manifest.json'),JSON.stringify({schema:'original-scene-tutorial/v1',evidence_sha256:hash(await readFile(join(folder,'evidence.json'))),media_sha256:hash(await readFile(join(folder,'tutorial.mp4')))},null,2)+'\n');
  await writeFile(join(folder,'README.md'),'# Original scene tutorial\n\nSilent, procedural UI illustration with independently authored timed text in `evidence.json`. It teaches fitting narration to an eight-second clip; it does not record a real editor or demonstrate live generation. The video is twenty seconds long.\n\nRegenerate from the repository root with `node web/planner/scripts/prepare-scene-tutorial.mjs` (Chromium and FFmpeg required for authoring). Ordinary serving needs no browser automation; attachment verification needs ffprobe. No external media, network or provider calls are used.\n');
} finally {await browser.close();await rm(temp,{recursive:true,force:true});}
