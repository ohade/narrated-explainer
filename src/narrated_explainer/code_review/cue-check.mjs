// Headless check of a code-review deck's playback and cue sync (generic: no PR constant).
// Seeks every slide clip to every cue in cues.json (beside the deck), reads the drawn marks, compares them with the
// embedded cue map, and saves one frame per cue. Also checks, at every cue: the changed-files tree (one lit row = the
// code panel's file, visible in the tree; file count = the count its own header states), code text >= 16px, no
// horizontal scroll (page, code panel, tree). Playback rules (manual stepping, pause keeps position, Replay restarts from
// neutral) are tried on one code slide: --playback-slide N, default the last cue slide with 3 or more cues.
// The tree's file count leaves out the final-head context row (an unchanged file a planned-call stop shows);
// a tree hidden while a before/after card shows is not measured for sideways scroll.
// Usage: node cue-check.mjs <deck.html> <out-dir> [--reduce] [--size 1440x900] [--noshots] [--playback-slide N]
// Env: CHROME = path of the Chrome binary (default: the macOS application).
import {spawn} from 'node:child_process';
import {existsSync,mkdtempSync,readFileSync,writeFileSync,renameSync,mkdirSync} from 'node:fs';
import {join,resolve,basename} from 'node:path';
import {homedir,tmpdir} from 'node:os';
import {pathToFileURL} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';

const [page,out]=process.argv.slice(2), reduce=process.argv.includes('--reduce');
const sz=(process.argv[process.argv.indexOf('--size')+1]||'');const [W,H]=process.argv.includes('--size')?sz.split('x').map(Number):[1600,1000];
const argAfter=f=>process.argv.includes(f)?process.argv[process.argv.indexOf(f)+1]:null;
const noshots=process.argv.includes('--noshots'), tag=(reduce?'-reduce':'')+(process.argv.includes('--size')?'-'+W+'x'+H:'');
const profile=mkdtempSync(join(tmpdir(),'deckcheck-'));
const chrome=spawn(process.env.CHROME||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',['--headless=new','--disable-gpu',
  '--hide-scrollbars','--no-first-run','--no-default-browser-check','--mute-audio','--autoplay-policy=no-user-gesture-required',
  '--disable-background-networking','--remote-debugging-port=0',`--user-data-dir=${profile}`,`--window-size=${W},${H}`,'about:blank'],
  {stdio:['ignore','ignore','pipe']});
let port;
for(let i=0;i<150&&!port;i++){const f=join(profile,'DevToolsActivePort');if(existsSync(f))port=readFileSync(f,'utf8').split('\n')[0].trim();else await delay(100);}
const targets=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const ws=new WebSocket(targets.find(t=>t.type==='page').webSocketDebuggerUrl);
await new Promise(r=>ws.addEventListener('open',r,{once:true}));
let seq=0;const pend=new Map(),events=[];
ws.addEventListener('message',e=>{const m=JSON.parse(e.data);if(m.id&&pend.has(m.id)){const p=pend.get(m.id);pend.delete(m.id);m.error?p.j(new Error(JSON.stringify(m.error))):p.r(m.result);}else events.push(m);});
const send=(method,params={})=>new Promise((r,j)=>{const id=++seq;pend.set(id,{r,j});ws.send(JSON.stringify({id,method,params}));});
const ev=async x=>{const r=await send('Runtime.evaluate',{expression:x,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw new Error(JSON.stringify(r.exceptionDetails).slice(0,600));return r.result.value;};
const shot=async name=>writeFileSync(join(out,name),Buffer.from((await send('Page.captureScreenshot',{format:'png'})).data,'base64'));
await send('Page.enable');await send('Runtime.enable');
await send('Emulation.setDeviceMetricsOverride',{width:W,height:H,deviceScaleFactor:1,mobile:false});
await send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:reduce?'reduce':'no-preference'}]});
const url=pathToFileURL(resolve(page)).href;
const result={reduce,slides:{},mismatches:[],suppressed:[]};
const allCues=JSON.parse(readFileSync(join(resolve(page,'..'),'cues.json'),'utf8'));
mkdirSync(join(out,'frames'),{recursive:true});
try{
  for(const n of Object.keys(allCues).map(Number).sort((x,y)=>x-y)){
    await send('Page.navigate',{url:url+'#slide-'+n});
    for(let i=0;i<100;i++){if(await ev('document.readyState==="complete"'))break;await delay(100);}
    await delay(700);
    const read=`(()=>{const s=document.querySelector('[data-slide="${n}"]');const svg=s.querySelector('svg.ov');
      const vis=[...s.querySelectorAll('[data-at]')].filter(e=>!e.hidden).map(e=>e.className.replace('sd-item ','')+' | '+(e.textContent||'').trim().slice(0,50));
      const rp=s.querySelector('.replay');
      return {now:s.getAttribute('data-cue-now'),crumb:(s.querySelector('.crumbtxt')||{}).textContent||null,count:(s.querySelector('.cuecount')||{}).textContent||null,
        spot:[...s.querySelectorAll('.ln.spot')].map(e=>+e.dataset.line),drawn:svg?JSON.parse(svg.getAttribute('data-drawn')||'{}'):null,side:vis,
        on:[...s.querySelectorAll('.cue-on')].map(e=>e.getAttribute('data-cue')),replayShown:!!rp&&getComputedStyle(rp).display!=='none',
        scrollTop:(s.querySelector('.codepanel')||{}).scrollTop||0,
        tree:(()=>{const t=s.querySelector('.ftree:not(.ft-sample) .ft-scroll');if(!t)return null;const tr=t.getBoundingClientRect();
          const cur=[...t.querySelectorAll('.ft-file.ft-cur')];const c0=cur[0]&&cur[0].getBoundingClientRect();
          const wrap=s.querySelector('.codewrap');
          return {fileNow:s.getAttribute('data-file-now'),panel:wrap&&wrap.getAttribute('data-path'),cur:cur.map(e=>e.dataset.path),
            curVisible:!!c0&&c0.top>=tr.top-1&&c0.bottom<=tr.bottom+1,files:t.querySelectorAll('.ft-file:not(.ft-context)').length,headerCount:+((s.querySelector('.ftree:not(.ft-sample) .ft-h b')||{}).textContent||0),
            bold:[...t.querySelectorAll('.ft-file.ft-on')].map(e=>e.dataset.path),treeHScroll:getComputedStyle(t).visibility!=='hidden'&&t.scrollWidth>t.clientWidth+1};})(),
        codeFont:(()=>{const b=s.querySelector('.codebody');return b?parseFloat(getComputedStyle(b).fontSize):null;})(),
        codeHScroll:(()=>{const p=s.querySelector('.codepanel');return !!p&&p.scrollWidth>p.clientWidth+1;})(),
        pageHScroll:document.documentElement.scrollWidth>innerWidth+1,
        fit:(()=>{const p=s.querySelector('.codepanel');if(!p)return null;return {panelBottom:Math.round(p.getBoundingClientRect().bottom),viewBottom:innerHeight};})(),
        minFont:(()=>{let m=99,w='';for(const e of s.querySelectorAll('*')){if(![...e.childNodes].some(c=>c.nodeType===3&&c.textContent.trim()))continue;if(!e.getClientRects().length)continue;const f=parseFloat(getComputedStyle(e).fontSize);if(f<m){m=f;w=e.tagName+'.'+e.className+' '+e.textContent.trim().slice(0,30);}}return [m,w];})()};})()`;
    const map=await ev(`JSON.parse(document.getElementById('cuemap').textContent)["${n}"]||{}`);
    const r={rest:await ev(read)};
    if(!reduce&&!noshots)await shot(`frames/slide${n}-rest.png`);
    await ev(`(async()=>{const a=document.querySelector('[data-slide="${n}"] audio');await a.play();a.pause();return true;})()`);
    r.cues=[];
    for(const c of allCues[String(n)]){
      const t=c.t+0.05;
      await ev(`new Promise(res=>{const a=document.querySelector('[data-slide="${n}"] audio');a.addEventListener('seeked',()=>requestAnimationFrame(()=>requestAnimationFrame(()=>res(true))),{once:true});a.currentTime=${t};})`);
      await delay(260);
      const st=await ev(read);r.cues.push({id:c.id,t:c.t,state:st});
      const exp=map[c.id],bad=[];
      if(st.now!==c.id)bad.push('active '+st.now);
      if(st.minFont[0]<15)bad.push('text below 15px: '+st.minFont[0]+' '+st.minFont[1]);
      if(!st.replayShown)bad.push('replay hidden');
      if(st.tree){
        if(st.tree.cur.length!==1||st.tree.cur[0]!==st.tree.panel||st.tree.fileNow!==st.tree.panel)bad.push('tree highlight '+JSON.stringify(st.tree.cur)+' panel '+st.tree.panel);
        if(!st.tree.curVisible)bad.push('tree highlight not in view');
        if(st.tree.files!==st.tree.headerCount)bad.push('tree files '+st.tree.files+' header '+st.tree.headerCount);
        if(st.tree.treeHScroll)bad.push('tree scrolls horizontally');
      }
      if(st.codeFont!==null&&st.codeFont<16)bad.push('code text '+st.codeFont+'px');
      if(st.codeHScroll)bad.push('code panel scrolls horizontally');
      if(st.pageHScroll)bad.push('page scrolls horizontally');
      if(exp){
        const ws=[];(exp.spot||[]).forEach(([a,b])=>{for(let x=a;x<=b;x++)ws.push(x);});
        if(JSON.stringify([...st.spot].sort((x,y)=>x-y))!==JSON.stringify(ws.sort((x,y)=>x-y)))bad.push('spot '+st.spot+' want '+ws);
        if(exp.frame&&!(st.drawn.frames||[]).includes(exp.frame))bad.push('frame missing '+exp.frame);
        if(exp.frame&&!st.drawn.rects)bad.push('frame has no rects');
        if(exp.arrow&&st.drawn.arrow!==exp.arrow){if(st.drawn.suppressed===exp.arrow)result.suppressed.push(n+' '+c.id+' '+exp.arrow);else bad.push('arrow missing '+exp.arrow);}
        if(st.drawn.outside)bad.push('mark outside viewport x'+st.drawn.outside);
        if(st.drawn.cue!==c.id)bad.push('overlay drawn for '+st.drawn.cue);
      }
      if(bad.length)result.mismatches.push(n+' '+c.id+': '+bad.join('; '));
      if(!reduce&&!noshots)await shot(`frames/slide${n}-${c.id}.png`);
    }
    result.slides[n]=r;
  }
  /* playback rules on one code slide: manual stepping, narration off keeps position, Replay restarts from neutral */
  const pbSlide=+(argAfter('--playback-slide')||Object.keys(allCues).map(Number).filter(k=>allCues[k].length>=3).sort((x,y)=>x-y).pop());
  result.playbackSlide=pbSlide;
  await send('Page.navigate',{url:url+'#slide-'+pbSlide});await send('Page.reload');await delay(1500);
  result.behaviour=await ev(`(async()=>{const s=document.querySelector('[data-slide="${pbSlide}"]'),a=s.querySelector('audio');const q=c=>s.querySelector(c);const o={};
    const w=ms=>new Promise(r=>setTimeout(r,ms));
    o.rest=s.getAttribute('data-cue-now');q('.cuenext').click();q('.cuenext').click();q('.cuenext').click();await w(150);
    o.afterThreeNext=[s.getAttribute('data-cue-now'),a.paused,+a.currentTime.toFixed(3),q('.cuecount').textContent];
    q('.cueprev').click();await w(150);o.afterPrev=[s.getAttribute('data-cue-now'),+a.currentTime.toFixed(3)];
    await a.play();await w(400);const narr=document.getElementById('narrbtn');narr.click();await w(150);
    o.narrOff=[a.paused,+a.currentTime.toFixed(2),s.getAttribute('data-cue-now'),narr.getAttribute('aria-pressed')];narr.click();await w(200);a.pause();
    a.currentTime=30;await w(300);const rp=q('.replay');o.replayDisplay=getComputedStyle(rp).display;rp.click();await w(60);
    o.afterReplay=[s.getAttribute('data-cue-now'),+a.currentTime.toFixed(2),!a.paused];a.pause();return o;})()`);
  result.errors=events.filter(e=>e.method==='Runtime.exceptionThrown'||(e.method==='Runtime.consoleAPICalled'&&['error','warning'].includes(e.params.type))).map(e=>JSON.stringify(e.params).slice(0,300));
  writeFileSync(join(out,`result${tag}.json`),JSON.stringify(result,null,1));
  console.log('ok',join(out,`result${tag}.json`),'errors',result.errors.length,'mismatches',result.mismatches.length,'suppressed',result.suppressed.length);
}finally{
  ws.close();chrome.kill('SIGTERM');await delay(500);
  mkdirSync(join(homedir(),'.Trash'),{recursive:true});renameSync(profile,join(homedir(),'.Trash',basename(profile)));
}
