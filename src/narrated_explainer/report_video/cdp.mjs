// Fresh local Chrome sessions, without user browser state or dependencies.
import {spawn} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {existsSync,mkdirSync,mkdtempSync,readFileSync,readdirSync,renameSync} from 'node:fs';
import {basename,join,resolve} from 'node:path';
import {homedir,tmpdir} from 'node:os';
import {pathToFileURL} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';

export function trashTemporary(path) {
  if (!existsSync(path)) return;
  mkdirSync(join(homedir(),'.Trash'),{recursive:true});
  renameSync(path,join(homedir(),'.Trash',basename(path)));
}

function chromePath() {
  if (process.env.NVIDEO_CHROME) return process.env.NVIDEO_CHROME;
  const cache=join(homedir(),'Library/Caches/ms-playwright');
  if (existsSync(cache)) for (const entry of readdirSync(cache).filter(n=>n.startsWith('chromium_headless_shell-')).sort().reverse()) {
    for (const arch of ['mac-arm64','mac-x64']) {
      const binary=join(cache,entry,'chrome-headless-shell-'+arch,'chrome-headless-shell');
      if (existsSync(binary)) return binary;
    }
  }
  return '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
}

export async function openPage(pagePath,{width=1280,height=1000,reduce=false}={}) {
  const startedAt=new Date().toISOString();
  const profile=mkdtempSync(join(tmpdir(),'nvideo-chrome-'));
  const chrome=spawn(chromePath(),['--headless=new','--disable-gpu','--hide-scrollbars','--no-first-run',
    '--no-default-browser-check','--mute-audio','--disable-background-networking','--remote-debugging-port=0',
    `--user-data-dir=${profile}`,`--window-size=${width},${height}`,'about:blank'],{stdio:['ignore','ignore','pipe']});
  let diagnostics='',socket;
  chrome.stderr.on('data',b=>{diagnostics=(diagnostics+b.toString()).slice(-4000);});
  const close=async()=>{
    if(socket)socket.close();
    if(chrome.exitCode===null&&chrome.signalCode===null) {
      const exited=new Promise(r=>chrome.once('exit',r));chrome.kill('SIGTERM');
      const finished=await Promise.race([exited.then(()=>true),delay(2000).then(()=>false)]);
      if(!finished){chrome.kill('SIGKILL');await exited;}
    }
    trashTemporary(profile);
  };
  try {
    let port;
    for(let i=0;i<150;i++) {
      const file=join(profile,'DevToolsActivePort');
      if(existsSync(file)){port=readFileSync(file,'utf8').split('\n')[0].trim();break;}
      if(chrome.exitCode!==null||chrome.signalCode!==null)throw new Error('Chrome exited: '+diagnostics);
      await delay(100);
    }
    if(!port)throw new Error('Chrome did not open a debugging port: '+diagnostics);
    const targets=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();
    socket=new WebSocket(targets.find(t=>t.type==='page').webSocketDebuggerUrl);
    await new Promise((r,j)=>{socket.addEventListener('open',r,{once:true});socket.addEventListener('error',j,{once:true});});
    let sequence=0;
    const pending=new Map(),events=[];
    socket.addEventListener('message',event=>{
      const message=JSON.parse(event.data);
      if(message.id&&pending.has(message.id)) {
        const waiter=pending.get(message.id);pending.delete(message.id);clearTimeout(waiter.timer);
        if(message.error)waiter.reject(new Error(JSON.stringify(message.error)));else waiter.resolve(message.result);
      } else {
        events.push(message);
        if(message.method==='Fetch.requestPaused') {
          const request=message.params,allowed=/^(file:|data:|about:)/.test(request.request.url);
          send(allowed?'Fetch.continueRequest':'Fetch.failRequest',allowed?{requestId:request.requestId}:
            {requestId:request.requestId,errorReason:'BlockedByClient'}).catch(error=>events.push({method:'nvideo.error',error:String(error)}));
          if(!allowed)events.push({method:'nvideo.error',error:'page attempted network access'});
        }
      }
    });
    function send(method,params={}) {
      return new Promise((resolve,reject)=>{
        const id=++sequence,timer=setTimeout(()=>{pending.delete(id);reject(new Error('CDP timeout: '+method));},30000);
        pending.set(id,{resolve,reject,timer});socket.send(JSON.stringify({id,method,params}));
      });
    }
    const evaluate=async expression=>{
      const result=await send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});
      if(result.exceptionDetails)throw new Error('page exception: '+JSON.stringify(result.exceptionDetails));
      return result.result.value;
    };
    await send('Page.enable');await send('Runtime.enable');await send('Fetch.enable',{patterns:[{urlPattern:'*'}]});
    await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
    await send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:reduce?'reduce':'no-preference'}]});
    await send('Page.navigate',{url:pathToFileURL(resolve(pagePath)).href+'#t=0'});
    let ready=false;
    for(let i=0;i<150;i++) {
      if(await evaluate('document.readyState === "complete" && typeof window.__render === "function"')){ready=true;break;}
      await delay(100);
    }
    if(!ready)throw new Error('page did not expose window.__render(t)');
    await evaluate('document.fonts.ready');
    await evaluate(`(()=>{const style=document.createElement('style');style.textContent='.vpage{width:${width}px;max-width:none;padding:0;margin:0}.screen{border:0;border-radius:0}';document.head.appendChild(style);window.scrollTo(0,0);})()`);
    const errors=()=>events.filter(e=>e.method==='Runtime.exceptionThrown'||e.method==='nvideo.error'||
      (e.method==='Runtime.consoleAPICalled'&&['error','warning'].includes(e.params.type)));
    const render=async time=>evaluate(`window.__render(${JSON.stringify(time)});new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))`);
    const screenshot=async()=>{
      const box=await evaluate(`(()=>{const s=document.getElementById('screen').getBoundingClientRect(),c=document.getElementById('cap').getBoundingClientRect();return {x:s.left,y:s.top+scrollY,width:s.width,height:c.bottom-s.top,scale:1};})()`);
      return Buffer.from((await send('Page.captureScreenshot',{format:'png',clip:box,captureBeyondViewport:true})).data,'base64');
    };
    return {send,evaluate,render,screenshot,errors,close,
      session:{id:randomUUID(),pid:chrome.pid,started_at:startedAt}};
  } catch(error){await close();throw error;}
}
