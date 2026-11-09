// FIXTURE: synthetic stage boundaries; installed host acceptance is separate.
import assert from 'node:assert/strict';
import {readFileSync,existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {test} from 'node:test';

const path=fileURLToPath(new URL('../../workflows/report-video.js',import.meta.url));
const baseline=process.argv.includes('--baseline')?process.argv[process.argv.indexOf('--baseline')+1]:null;
const AsyncFunction=Object.getPrototypeOf(async function(){}).constructor;
const models={runner:{model:'fixture-runner',effort:'low'},director:{model:'fixture-director',effort:'high'},
  factchecker:{model:'fixture-checker',effort:'high'},qa:{model:'fixture-checker',effort:'medium'},
  worker:{model:'fixture-worker',effort:'high',agentType:'implementation-sidekick'},
  refuter:{model:'fixture-refuter',effort:'high'}};
const runtime={video_command:'fixture-explainer report-video',packet_command:'fixture-python -m narrated_explainer.report_video.storyboard_packet',
  reference_dir:'/fixture/public/references',models,log:()=>{},delegation:{
    status:'fixture-policy status',reserve:'fixture-policy reserve',measure:'fixture-policy append --dry-run',
    record:'fixture-policy append'}};
async function invoke(inputs) {
  if(existsSync(path)) return (await import(new URL('../../workflows/report-video.js',import.meta.url))).run(inputs);
  assert.ok(baseline,'supply an explicit original workflow only for the pre-port RED run');
  const source=readFileSync(baseline,'utf8'),end=source.indexOf('\n};');
  return new AsyncFunction('args','agent','phase','log',source.slice(end+3))(
    inputs.args,inputs.agent,inputs.phase,()=>{});
}
async function run(overrides={},args={}) {
  const calls=[],phases=[];
  const responses={
    collect:{ok:true,facts_path:'/report/facts.json'},
    direct:{ok:true,scenes:[{id:'s01',kind:'template'}]},
    factcheck:{ok:true,complete:true,rows:[{scene:'s01',sentence:0,quote:'The picture grows.',source:'report.md',verdict:'supported'}]},
    build:{ok:true,proof:'LIVE',check_path:'/video/check.json',sheet:'/video/sheet.png',transitions:'/video/transitions.png'},
    qa:{ok:true,issues:[]},
    render:{ok:true,mp4:'/video/video.mp4',html:'/video/video.html',run_path:'/video/run.json'},
    'custom-usage-s01':{ok:true,turns:1,output_tokens:100},
    'custom-usage-s01-fix1':{ok:true,turns:1,output_tokens:100},
    'custom-usage-s01-fix2':{ok:true,turns:1,output_tokens:100},
    ...overrides,
  };
  const agent=async(prompt,opts)=>{
    calls.push({prompt,opts});
    const key=opts.label;
    const result=responses[key];
    return typeof result==='function'?result(calls):result??null;
  };
  const result=await invoke({args:{dir:'/video',report_dir:'/report',run_key:'fixture',...args},agent,phase:t=>phases.push(t),runtime});
  return {result,calls,phases};
}

test('happy path pins all models and returns delivery receipts',async()=>{
  const {result,calls}=await run();
  assert.equal(result.ok,true);
  assert.deepEqual(calls.map(c=>c.opts.label),['collect','direct','factcheck','build','qa','render']);
  assert.deepEqual(calls.map(c=>[c.opts.model,c.opts.effort]),[['fixture-runner','low'],['fixture-director','high'],['fixture-checker','high'],['fixture-runner','low'],['fixture-checker','medium'],['fixture-runner','low']]);
  assert.ok(calls.every(c=>c.opts.schema?.type==='object'));
});
test('dead Director stops before fact checking and rendering',async()=>{
  const {result,calls}=await run({direct:null});
  assert.equal(result.ok,false);
  assert.deepEqual(calls.map(c=>c.opts.label),['collect','direct']);
});
test('fact repair has one round, then stops on unsupported meaning',async()=>{
  const bad={ok:false,complete:true,rows:[{scene:'s01',sentence:0,source:'report.md',quote:'Quote',verdict:'overstated'}]};
  const {result,calls}=await run({factcheck:bad,'fact-fix':{ok:true},'factcheck-recheck':bad});
  assert.equal(result.ok,false);
  assert.deepEqual(calls.map(c=>c.opts.label),['collect','direct','factcheck','fact-fix','factcheck-recheck']);
});
test('blind checker sees no Director reasoning bundle',async()=>{
  const {calls}=await run({direct:{ok:true,reasoning:'SECRET_DIRECTOR_REASONING',scenes:[{id:'s01',kind:'template'}]}});
  const prompt=calls.find(c=>c.opts.label==='factcheck').prompt;
  assert.ok(!prompt.includes('SECRET_DIRECTOR_REASONING'));
  assert.match(prompt,/sentences/);
  assert.match(prompt,/source/);
});
test('second blocking QA stops before render',async()=>{
  const bad={ok:false,issues:[{scene:'s01',blocking:true,message:'Unreadable'}]};
  const {result,calls}=await run({qa:bad,'qa-fix':{ok:true},'build-recheck':{ok:true,proof:'LIVE'},'qa-recheck':bad});
  assert.equal(result.ok,false);
  assert.equal(calls.filter(c=>c.opts.label==='qa-fix').length,1);
  assert.ok(!calls.some(c=>c.opts.label==='render'));
});
test('recorded build cannot enter LIVE render',async()=>{
  const {result,calls}=await run({build:{ok:true,proof:'REPLAYED'}});
  assert.equal(result.ok,false);
  assert.ok(!calls.some(c=>c.opts.label==='render'));
});
test('scene revision preserves the cached prefix exactly',async()=>{
  const a=await run();
  const b=await run({}, {scenes:['s01'],revision:'Make the mark wider'});
  assert.deepEqual(a.calls.slice(0,3),b.calls.slice(0,3));
  assert.notEqual(a.calls[3].prompt,b.calls[3].prompt);
});
test('custom worker is bounded and rejected after two correction rounds',async()=>{
  const worker={ok:true,transcript_path:'/fixture/transcript.jsonl',checkpoint:'/video/s01.checkpoint.md',turns:1,output_tokens:100};
  const reject={ok:false,issues:['bad geometry'],severity:'medium'};
  const {result,calls}=await run({
    direct:{ok:true,scenes:[{id:'s01',kind:'custom',brief_path:'/video/briefs/s01.md'}]},
    'custom-status':{ok:true},'custom-s01':worker,'refute-s01':reject,
    'custom-s01-fix1':worker,'refute-s01-fix1':reject,
    'custom-s01-fix2':worker,'refute-s01-fix2':reject,'custom-log-s01':{ok:true},
  });
  assert.equal(result.ok,false);
  const workers=calls.filter(c=>c.opts.agentType==='implementation-sidekick');
  assert.equal(workers.length,3);
  assert.ok(workers.every(c=>c.opts.model==='fixture-worker'&&c.opts.effort==='high'));
  assert.ok(workers.every(c=>/40 turns/.test(c.prompt)&&/20000 output tokens/.test(c.prompt)));
  assert.ok(!calls.some(c=>c.opts.label==='render'));
});
test('custom scene cannot receive another dispatch after exhausting its total budget',async()=>{
  const worker={ok:true,transcript_path:'/fixture/transcript.jsonl',checkpoint:'/video/s01.checkpoint.md',turns:40,output_tokens:100};
  const reject={ok:false,issues:['bad geometry'],severity:'medium'};
  const {result,calls}=await run({direct:{ok:true,scenes:[{id:'s01',kind:'custom',brief_path:'/video/briefs/s01.md'}]},
    'custom-status':{ok:true},'custom-s01':worker,'refute-s01':reject,'custom-log-s01':{ok:true},
    'custom-usage-s01':{ok:true,turns:40,output_tokens:100},
    'custom-s01-fix1':worker,'refute-s01-fix1':reject,'custom-s01-fix2':worker,'refute-s01-fix2':reject});
  assert.equal(result.ok,false);
  assert.equal(calls.filter(c=>c.opts.agentType==='implementation-sidekick').length,1);
});
test('premerge Workflow reads references from the candidate path',async()=>{
  const {calls}=await run({}, {reference_dir:'/candidate/skills/explain/reference'});
  const direct=calls.find(c=>c.opts.label==='direct');
  assert.match(direct.prompt,/\/candidate\/skills\/explain\/reference\/storyboard-format.md/);
});
test('a worker over the cap cannot be accepted even when it reports COMPLETE',async()=>{
  for (const usage of [{turns:41,output_tokens:100},{turns:1,output_tokens:20001}]) {
    const worker={ok:true,transcript_path:'/fixture/transcript.jsonl',checkpoint:'/video/s01.checkpoint.md',...usage};
    const {result,calls}=await run({
      direct:{ok:true,scenes:[{id:'s01',kind:'custom',brief_path:'/video/briefs/s01.md'}]},
      'custom-status':{ok:true},'custom-s01':worker,'refute-s01':{ok:true,issues:[],severity:'none'},
      'custom-log-s01':{ok:true},
      'custom-usage-s01':{ok:true,...usage},
    });
    assert.equal(result.ok,false,'over-budget worker must stop the workflow');
    assert.ok(!calls.some(c=>c.opts.label==='refute-s01'));
    assert.ok(!calls.some(c=>c.opts.label==='render'));
    const record=calls.find(c=>c.opts.label==='custom-log-s01');
    assert.match(record.prompt,/Outcome PARTIAL/);
  }
});
test('transcript usage at the cap overrides the workers smaller report',async()=>{
  for (const actual of [{turns:40,output_tokens:100},{turns:1,output_tokens:20000}]) {
    const worker={ok:true,transcript_path:'/fixture/transcript.jsonl',checkpoint:'/video/s01.checkpoint.md',turns:1,output_tokens:100};
    const {result,calls}=await run({
      direct:{ok:true,scenes:[{id:'s01',kind:'custom',brief_path:'/video/briefs/s01.md'}]},
      'custom-status':{ok:true},'custom-s01':worker,'custom-usage-s01':{ok:true,...actual},
      'refute-s01':{ok:true,issues:[],severity:'none'},'custom-log-s01':{ok:true},
    });
    assert.equal(result.ok,false,'actual transcript usage must control the cap');
    assert.ok(!calls.some(c=>c.opts.label==='refute-s01'));
    assert.match(calls.find(c=>c.opts.label==='custom-log-s01').prompt,/Outcome PARTIAL/);
    assert.ok(!calls.some(c=>c.opts.label==='render'));
  }
});
test('usage probe maps the logger output bucket to the Workflow result',async()=>{
  const {calls}=await run({
    direct:{ok:true,scenes:[{id:'s01',kind:'custom',brief_path:'/video/briefs/s01.md'}]},
    'custom-status':{ok:true},
    'custom-s01':{ok:true,transcript_path:'/fixture/transcript.jsonl',checkpoint:'/video/s01.checkpoint.md'},
    'refute-s01':{ok:true,issues:[],severity:'none'},'custom-log-s01':{ok:true},
  });
  const prompt=calls.find(c=>c.opts.label==='custom-usage-s01').prompt;
  assert.match(prompt,/tokens\.output\b(?!_)/,'read the real logger bucket');
  assert.match(prompt,/output_tokens result field/,'map it to the Workflow schema');
  assert.ok(!prompt.includes('tokens.output_tokens'),'the logger has no output_tokens bucket');
});
test('a skipped Refuter records no invented review finding',async()=>{
  const {calls}=await run({
    direct:{ok:true,scenes:[{id:'s01',kind:'custom',brief_path:'/video/briefs/s01.md'}]},
    'custom-status':{ok:true},
    'custom-s01':{ok:true,transcript_path:'/fixture/transcript.jsonl',checkpoint:'/video/s01.checkpoint.md'},
    'custom-usage-s01':{ok:true,turns:40,output_tokens:100},'custom-log-s01':{ok:true},
  });
  const prompt=calls.find(c=>c.opts.label==='custom-log-s01').prompt;
  assert.match(prompt,/review-defects 0, severity none/);
  assert.match(prompt,/Review not performed/);
});
test('missing Refuter severity cannot produce a COMPLETE record',async()=>{
  const {result,calls}=await run({
    direct:{ok:true,scenes:[{id:'s01',kind:'custom',brief_path:'/video/briefs/s01.md'}]},
    'custom-status':{ok:true},
    'custom-s01':{ok:true,transcript_path:'/fixture/transcript.jsonl',checkpoint:'/video/s01.checkpoint.md'},
    'refute-s01':{ok:true,issues:[]},'custom-log-s01':{ok:true},
  });
  assert.equal(result.ok,false);
  assert.ok(!calls.some(c=>c.opts.label==='custom-log-s01'));
  assert.ok(!calls.some(c=>c.opts.label==='render'));
});
test('headless stages request an explicit command status without a shell follow-up',async()=>{
  const {calls}=await run();
  for(const label of ['collect','direct','build','render']) {
    assert.match(calls.find(c=>c.opts.label===label).prompt,/--status-json/);
  }
  const prompt=calls.find(c=>c.opts.label==='build').prompt;
  assert.match(prompt,/report-video ready .* --status-json/);
  assert.match(prompt,/ready performs build, check and sheet/);
  assert.match(prompt,/exit_code/);
});
// Observed defect, 2026-10-20 (wf_63004cc2-9a9): the Director froze briefs before Fact-check
// wrote factcheck.json, so the first worker stopped on an undisclosed path, and each brief
// required a whole-project ready that cannot pass until every custom module exists.
function twoCustomScenes() {
  const worker=id=>({ok:true,transcript_path:`/fixture/${id}.jsonl`,checkpoint:`/video/${id}.checkpoint.md`});
  const pass={ok:true,issues:[],severity:'none'};
  return {
    direct:{ok:true,scenes:[{id:'s01',kind:'custom',brief_path:'/video/briefs/s01.md'},
      {id:'s02',kind:'custom',brief_path:'/video/briefs/s02.md'}]},
    'custom-status':{ok:true},
    'custom-s01':worker('s01'),'refute-s01':pass,'custom-log-s01':{ok:true},
    'custom-s02':worker('s02'),'custom-usage-s02':{ok:true,turns:1,output_tokens:100},
    'refute-s02':pass,'custom-log-s02':{ok:true},
  };
}
test('each worker expects the Fact-check output and earlier scenes, nothing else',async()=>{
  const {calls}=await run(twoCustomScenes());
  const s01=calls.find(c=>c.opts.label==='custom-s01').prompt;
  const s02=calls.find(c=>c.opts.label==='custom-s02').prompt;
  for (const prompt of [s01,s02]) {
    assert.match(prompt,/\/video\/factcheck\.json/);
    assert.match(prompt,/Any other unexpected path stops work/);
  }
  assert.match(s02,/scene_modules\/s01\.py/);
  assert.match(s02,/s01\.checkpoint\.md/);
  assert.ok(!s01.includes('scene_modules/s02.py'),'a later scene is not expected state yet');
});
test('a worker checks its own scene and the Builder keeps whole-project acceptance',async()=>{
  const {calls}=await run(twoCustomScenes());
  const s01=calls.find(c=>c.opts.label==='custom-s01').prompt;
  assert.match(s01,/report-video ready \/video --scenes s01 --status-json/);
  const build=calls.find(c=>c.opts.label==='build').prompt;
  assert.match(build,/report-video ready \/video --status-json/);
  assert.ok(!build.includes('--scenes'),'final acceptance covers every scene');
  const direct=calls.find(c=>c.opts.label==='direct').prompt;
  assert.match(direct,/--scenes sNN/);
  assert.match(direct,/factcheck\.json/);
});

test('public workflow honors explicit commands and reads no private engine or guide',async()=>{
  const {result,calls}=await run();
  assert.equal(result.ok,true);
  assert.ok(calls.every(c=>!c.prompt.includes('playground-private')&&!c.prompt.includes('/.claude/')));
  assert.match(calls.find(c=>c.opts.label==='build').prompt,/fixture-explainer report-video ready/);
  assert.match(calls.find(c=>c.opts.label==='factcheck').prompt,/fixture-python -m narrated_explainer.report_video.storyboard_packet/);
  assert.match(calls.find(c=>c.opts.label==='direct').prompt,/\/fixture\/public\/references\/storyboard-format.md/);
});
test('a supported synthetic host runs templates without a delegation binding',async()=>{
  const calls=[];
  const result=await invoke({args:{dir:'/video',report_dir:'/report',run_key:'no-custom'},phase:()=>{},
    runtime:{...runtime,delegation:undefined},agent:async(prompt,opts)=>{
      calls.push(opts.label);
      if(opts.label==='collect')return {ok:true,facts_path:'/report/facts.json'};
      if(opts.label==='direct')return {ok:true,scenes:[{id:'s01',kind:'template'}]};
      if(opts.label==='factcheck')return {ok:true,complete:true,rows:[{scene:'s01',sentence:0,source:'report.md',quote:'A',verdict:'supported'}]};
      if(opts.label==='build')return {ok:true,proof:'LIVE'};
      if(opts.label==='qa')return {ok:true,issues:[]};
      return {ok:true,mp4:'/video/video.mp4',html:'/video/video.html',run_path:'/video/run.json'};
    }});
  assert.equal(result.ok,true);assert.equal(calls.length,6);
});
test('missing runtime binding fails before any stage dispatch',async()=>{
  let calls=0;
  const result=await invoke({args:{dir:'/video',report_dir:'/report',run_key:'bad-host'},phase:()=>{},
    runtime:{},agent:async()=>{calls++;return {ok:true,complete:true,proof:'LIVE',issues:[],
      scenes:[{id:'s01',kind:'template'}],rows:[{scene:'s01',sentence:0,source:'report.md',quote:'A',verdict:'supported'}],
      facts_path:'/report/facts.json',mp4:'/video/video.mp4',html:'/video/video.html',run_path:'/video/run.json'};}});
  assert.equal(result.ok,false);assert.equal(result.stage,'inputs');assert.equal(calls,0);
});
