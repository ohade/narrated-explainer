// Contiguous exact frame ranges. Every worker pipes its frames straight to ffmpeg.
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdirSync,mkdtempSync,readFileSync,writeFileSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import {fileURLToPath} from 'node:url';
import {openPage,trashTemporary} from './cdp.mjs';

const args=process.argv.slice(2),page=args[0],output=args[1];
const option=(name,fallback)=>{const index=args.indexOf('--'+name);return index<0?fallback:args[index+1];};
const flag=name=>args.includes('--'+name);
const fps=Number(option('fps',15)),workers=Number(option('workers',1));
if(!page||!output||!Number.isFinite(fps)||fps<=0||fps>60||!Number.isInteger(workers)||workers<1||workers>16) {
  console.error('usage: capture.mjs PAGE OUTPUT [--video] [--workers 1..16] [--fps 1..60] [--times a,b]');process.exit(2);
}
const timeline=JSON.parse(readFileSync(page,'utf8').match(/<script id="tl"[^>]*>([\s\S]*?)<\/script>/)[1]);
const begin=Number(option('from',0)),end=Number(option('to',timeline.duration));
if(!(begin>=0&&end>begin&&end<=timeline.duration)){console.error('invalid capture range');process.exit(2);}
let times=option('times')?option('times').split(',').map(Number):
  Array.from({length:Math.ceil((end-begin)*fps)},(_,i)=>Math.round((begin+i/fps)*1000000)/1000000);
if(times.some(t=>!Number.isFinite(t)||t<0||t>timeline.duration)){console.error('invalid frame time');process.exit(2);}

function command(program,argv) {
  return new Promise((resolve,reject)=>{
    const child=spawn(program,argv,{stdio:['ignore','ignore','pipe']});let stderr='';
    child.stderr.on('data',b=>{stderr=(stderr+b.toString()).slice(-8000);});
    child.once('error',reject);child.once('exit',code=>code===0?resolve():reject(new Error(program+' exit '+code+': '+stderr)));
  });
}

async function captureFrames(target,selected,encode) {
  const browser=await openPage(page,{width:Number(option('width',1280)),height:Number(option('height',1000)),reduce:option('reduce','no')==='yes'});
  let encoder,finished;
  try {
    if(encode) {
      encoder=spawn('ffmpeg',['-hide_banner','-loglevel','error','-y','-f','image2pipe','-framerate',String(fps),
        '-vcodec','png','-i','pipe:0','-an','-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2','-c:v','libx264',
        '-crf','20','-pix_fmt','yuv420p','-threads','1',target],{stdio:['pipe','ignore','pipe']});
      let diagnostics='';encoder.stderr.on('data',b=>{diagnostics=(diagnostics+b.toString()).slice(-8000);});
      finished=new Promise((r,j)=>{encoder.once('error',j);encoder.once('exit',code=>code===0?r():j(new Error('ffmpeg exit '+code+': '+diagnostics)));});
      finished.catch(()=>{}); // Awaited below, including early encoder exits.
    } else mkdirSync(target,{recursive:true});
    for(let i=0;i<selected.length;i++) {
      await browser.render(selected[i]);const png=await browser.screenshot();
      if(encode){if(!encoder.stdin.write(png))await once(encoder.stdin,'drain');}
      else writeFileSync(join(target,`f${String(i+1).padStart(5,'0')}.png`),png);
    }
    if(browser.errors().length)throw new Error('capture console errors: '+JSON.stringify(browser.errors()).slice(0,1200));
    if(encode){encoder.stdin.end();await finished;}
  } finally {
    if(encoder&&encoder.exitCode===null&&encoder.signalCode===null){encoder.kill('SIGTERM');await finished.catch(error=>console.error(String(error)));}
    await browser.close();
  }
}

try {
  const range=option('indices');
  if(range){const[first,last]=range.split(':').map(Number);times=times.slice(first,last);}
  if(flag('video')&&workers>1&&!range) {
    const work=mkdtempSync(join(tmpdir(),'nvideo-render-'));
    try {
      const chunks=[],jobs=[],count=Math.min(workers,times.length),script=fileURLToPath(import.meta.url);
      for(let i=0;i<count;i++) {
        const chunk=join(work,`part-${i}.mp4`);chunks.push(chunk);
        const first=Math.floor(i*times.length/count),last=Math.floor((i+1)*times.length/count);
        const argv=[script,page,chunk,'--video','--workers','1','--fps',String(fps),'--from',String(begin),'--to',String(end),'--indices',`${first}:${last}`];
        for(const name of ['times','width','height','reduce'])if(option(name))argv.push('--'+name,option(name));
        jobs.push(command(process.execPath,argv));
      }
      const results=await Promise.allSettled(jobs),failure=results.find(r=>r.status==='rejected');
      if(failure)throw failure.reason;
      const list=join(work,'concat.txt');writeFileSync(list,chunks.map(p=>`file '${p}'`).join('\n'));
      await command('ffmpeg',['-hide_banner','-loglevel','error','-y','-f','concat','-safe','0','-i',list,'-c','copy',resolve(output)]);
    } finally{trashTemporary(work);}
  } else await captureFrames(resolve(output),times,flag('video'));
  if(!range)console.log(JSON.stringify({frames:times.length,fps,workers,from:times[0],to:times.at(-1),output:resolve(output),console_errors:[]}));
} catch(error){console.error(String(error.stack||error));process.exitCode=1;}
