// Execute unchanged HyperFrames audits at word cues and camera extrema.
import {readFileSync,existsSync,writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {openPage} from './cdp.mjs';

const page=process.argv[2],resultPath=process.argv[3];
const here=dirname(fileURLToPath(import.meta.url));
// Evidence method and source subject differ: a fresh browser can check synthetic data.
const report={proof:null,subject:null,browser_session:null,samples:[],issues:[],console_errors:[]};
let browser;
try {
  if(!page)throw new Error('usage: audit.mjs PAGE [RESULT.json]');
  const html=readFileSync(page,'utf8');
  report.subject={kind:'LOCAL_FILE',path:resolve(page),sha256:createHash('sha256').update(html).digest('hex')};
  const timeline=JSON.parse(html.match(/<script[^>]*id="tl"[^>]*>([\s\S]*?)<\/script>/)[1]);
  const cuesPath=page.replace(/\.html$/,'.cues.json');
  const cues=existsSync(cuesPath)?JSON.parse(readFileSync(cuesPath,'utf8')):{beats:[]};
  const samples=new Set([0,...cues.beats.map(beat=>beat.time)]);
  timeline.scenes.forEach((scene,index)=>{
    samples.add(timeline.t[scene.first][0]);
    const camera=timeline.motion.scenes[index].cam;
    for(const key of camera)samples.add(key[0]);
    if(camera.length)samples.add(camera.reduce((a,b)=>a[1][2]*a[1][3]<b[1][2]*b[1][3]?a:b)[0]);
  });
  report.samples=[...samples].filter(t=>Number.isFinite(t)&&t>=0&&t<timeline.duration).sort((a,b)=>a-b);
  if(!report.samples.length)throw new Error('audit has no runtime samples');
  browser=await openPage(page);
  report.browser_session=browser.session;
  await browser.evaluate(`(()=>{const root=document.getElementById('screen');root.setAttribute('data-composition-id','nvideo');root.setAttribute('data-width','1280');root.setAttribute('data-height','720');})()`);
  for(const script of ['layout-audit.browser.js','contrast-audit.browser.js'])
    await browser.evaluate(readFileSync(join(here,'vendor/hyperframes',script),'utf8'));
  const blocked=new Set(['clipped_text','text_box_overflow','canvas_overflow','text_occluded',
    'content_overlap','text_not_painted']);
  for(const time of report.samples) {
    await browser.render(time);
    const layout=await browser.evaluate(`window.__hyperframesLayoutAudit({time:${time},tolerance:2})`);
    report.issues.push(...layout.filter(issue=>blocked.has(issue.code)).map(issue=>({...issue,gate:'layout'})));
    const bounds=await browser.evaluate(`(()=>{
      const root=document.getElementById('screen'),frame=root.getBoundingClientRect(),out=[];
      function visible(element){for(let e=element;e&&e!==root.parentElement;e=e.parentElement){const s=getComputedStyle(e);if(s.display==='none'||s.visibility==='hidden'||Number(s.opacity)<0.05)return false;}return true;}
      for(const element of root.querySelectorAll('svg text')) {
        if(!visible(element)||!element.textContent.trim())continue;
        const box=element.getBoundingClientRect(),matrix=element.getScreenCTM();
        if(!box.width||!box.height||!matrix)continue;
        const height=parseFloat(getComputedStyle(element).fontSize)*Math.hypot(matrix.c,matrix.d);
        if(height<22-0.01)out.push({code:'small_label',text:element.textContent,height});
        if(box.left<frame.left-2||box.right>frame.right+2||box.top<frame.top-2||box.bottom>frame.bottom+2)
          out.push({code:'text_out_of_frame',text:element.textContent,box:{left:box.left,right:box.right,top:box.top,bottom:box.bottom}});
      }return out;
    })()`);
    report.issues.push(...bounds.map(issue=>({...issue,time,gate:'layout'})));
    const candidates=await browser.evaluate(`window.__contrastAuditPrepare().filter(candidate=>{const element=document.querySelector(candidate.selector);return element&&element.closest('#screen');})`);
    try {
      const screenshot=(await browser.send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false})).data;
      const contrast=await browser.evaluate(`window.__contrastAuditFinish(${JSON.stringify(screenshot)},${time},${JSON.stringify(candidates)})`);
      report.issues.push(...contrast.filter(row=>!row.wcagAA).map(row=>({...row,gate:'contrast',code:'low_contrast'})));
    } finally {await browser.evaluate('window.__contrastAuditRestoreIfPending()');}
  }
  report.console_errors=browser.errors();
  if(report.console_errors.length)report.issues.push({gate:'page',code:'console_error',details:report.console_errors});
  if(createHash('sha256').update(readFileSync(page)).digest('hex')!==report.subject.sha256)
    throw new Error('page changed during audit');
  report.proof='LIVE';
} catch(error) {
  report.issues.push({gate:'browser',code:'audit_unavailable',message:String(error.stack||error)});
} finally {
  if(browser)await browser.close();
}
if(resultPath)writeFileSync(resultPath,JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify(report));
process.exitCode=report.issues.length?1:0;
