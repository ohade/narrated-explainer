// One labelled 4x4 sheet plus a separate sheet of every scene transition.
import {readFileSync,writeFileSync} from 'node:fs';
import {openPage} from './cdp.mjs';

const [page,output,transitions]=process.argv.slice(2);
let browser;
try {
  if(!page||!output||!transitions)throw new Error('usage: sheet.mjs PAGE SHEET.png TRANSITIONS.png');
  const timeline=JSON.parse(readFileSync(page,'utf8').match(/<script[^>]*id="tl"[^>]*>([\s\S]*?)<\/script>/)[1]);
  const scenes=timeline.scenes.map((scene,index)=>({title:scene.title,index,
    start:timeline.t[scene.first][0],end:index+1<timeline.scenes.length?timeline.t[timeline.scenes[index+1].first][0]:timeline.duration}));
  // Observed 2026-10-08: audio lead-in samples produced Scene NaN in Workflow QA.
  const firstStart=scenes[0]?.start;
  if(!Number.isFinite(firstStart)||timeline.duration<=firstStart)throw new Error('sheet has no active scene interval');
  const pick=time=>{
    const scene=scenes.find(s=>s.start<=time&&s.end>time);
    if(!scene)throw new Error('sheet sample has no scene: '+time);
    return {...scene,time};
  };
  const sample=fraction=>firstStart+(timeline.duration-firstStart)*fraction;
  let times=scenes.map(s=>pick((s.start+s.end)/2));
  if(times.length>16)times=Array.from({length:16},(_,i)=>pick(sample((i+0.5)/16)));
  for(let i=0;times.length<16;i++)times.push(pick(sample((i+0.5)/16)));
  const edges=scenes.slice(1).flatMap(scene=>[pick(Math.max(firstStart,scene.start-0.1)),pick(Math.min(timeline.duration-0.001,scene.start+0.1))]);
  if(!edges.length)edges.push(pick(firstStart),pick(timeline.duration-0.001));
  browser=await openPage(page);
  async function capture(samples){
    const images=[];
    for(const sample of samples){await browser.render(sample.time);images.push({...sample,png:(await browser.screenshot()).toString('base64')});}
    return images;
  }
  const contact=await capture(times),boundary=await capture(edges);
  if(browser.errors().length)throw new Error('contact capture console errors: '+JSON.stringify(browser.errors()));
  async function compose(images,path,rows){
    const width=1600,height=rows*280;
    await browser.send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
    await browser.evaluate(`(async()=>{
      const images=${JSON.stringify(images)},canvas=document.createElement('canvas');
      canvas.width=${width};canvas.height=${height};document.body.replaceChildren(canvas);document.body.style.margin='0';
      const ctx=canvas.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,canvas.width,canvas.height);
      for(let i=0;i<images.length;i++){
        const item=images[i],img=new Image();img.src='data:image/png;base64,'+item.png;await img.decode();
        const x=(i%4)*400,y=Math.floor(i/4)*280;
        ctx.drawImage(img,x+8,y+8,384,230);ctx.fillStyle='#17212b';ctx.font='17px sans-serif';
        ctx.fillText('Scene '+(item.index+1)+' · '+item.time.toFixed(2)+'s',x+8,y+254,384);
        ctx.fillText(item.title,x+8,y+276,384);
      }return true;
    })()`);
    const image=(await browser.send('Page.captureScreenshot',{format:'png',clip:{x:0,y:0,width,height,scale:1},captureBeyondViewport:true})).data;
    writeFileSync(path,Buffer.from(image,'base64'));
  }
  await compose(contact,output,4);
  await compose(boundary,transitions,Math.ceil(boundary.length/4));
} catch(error){console.error(String(error.stack||error));process.exitCode=1;}
finally{if(browser)await browser.close();}
