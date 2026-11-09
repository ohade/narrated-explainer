// FIXTURE: a template-only host needs no custom-worker policy tool.
import assert from 'node:assert/strict';
import {createRuntime} from '../../workflows/claude-runtime.js';
import {run} from '../../workflows/report-video.js';

const config={host:'claude-workflow',video_cli:['fixture-explainer'],python:['fixture-python'],
  reference_dir:'/fixture/references',models:{runner:{model:'r',effort:'low'},director:{model:'d',effort:'high'},
    factchecker:{model:'f',effort:'high'},qa:{model:'q',effort:'medium'},
    worker:{model:'w',effort:'high'},refuter:{model:'x',effort:'high'}}};
let runtime;
try {
  runtime=createRuntime(config,()=>{});
}catch(error){
  assert.fail('template-only host adapter must work without custom-policy bindings: '+error.message);
}
assert.equal(runtime.delegation,undefined);
assert.throws(()=>createRuntime({...config,policy_script:'/fixture/partial-policy.py'},()=>{}),/policy bindings/);

async function exercise(kind){
  const calls=[];
  const responses={collect:{ok:true,facts_path:'/report/facts.json'},
    direct:{ok:true,scenes:[{id:'s01',kind,brief_path:'/fixture/brief.md'}]},
    factcheck:{ok:true,complete:true,rows:[{verdict:'supported',quote:'A',source:'/report/source.md'}]},
    build:{ok:true,proof:'LIVE'},qa:{ok:true,issues:[]},
    render:{ok:true,mp4:'/video/video.mp4',html:'/video/video.html',run_path:'/video/run.json'}};
  const result=await run({args:{dir:'/video',report_dir:'/report',run_key:'optional-policy'},runtime,phase:()=>{},
    agent:async(prompt,options)=>{calls.push(options.label);return responses[options.label]??null;}});
  return {result,calls};
}
const template=await exercise('template');
assert.equal(template.result.ok,true);
assert.deepEqual(template.calls,['collect','direct','factcheck','build','qa','render']);
const custom=await exercise('custom');
assert.equal(custom.result.ok,false);assert.equal(custom.result.stage,'Build');
assert.deepEqual(custom.calls,['collect','direct','factcheck']);
console.log('FIXTURE: template adapter runs without policy; partial bindings and custom dispatch stay blocked: PASS');
