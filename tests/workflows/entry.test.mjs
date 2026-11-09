// FIXTURE: execute a generated entry with a synthetic host, never a model/tool service.
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync,mkdtempSync,mkdirSync,renameSync} from 'node:fs';
import {join,basename} from 'node:path';
import {tmpdir,homedir} from 'node:os';
import {meta} from '../../workflows/report-video.js';
import {createRuntime} from '../../workflows/claude-runtime.js';

const after=flag=>process.argv.includes(flag)?process.argv[process.argv.indexOf(flag)+1]:null;
const scratch=mkdtempSync(join(tmpdir(),'workflow-entry-'));
try {
  const config=after('--config')?JSON.parse(readFileSync(after('--config'),'utf8')):{
    host:'claude-workflow',workflow_url:new URL('../../workflows/report-video.js',import.meta.url).href,
    adapter_url:new URL('../../workflows/claude-runtime.js',import.meta.url).href,
    video_cli:['fixture-explainer'],python:['fixture-python'],policy_python:['fixture-policy-python'],
    policy_script:'/fixture/policy.py',worker_model_id:'fixture-worker',reference_dir:'/fixture/references',
    models:{runner:{model:'fixture-runner',effort:'low'},director:{model:'fixture-director',effort:'high'},
      factchecker:{model:'fixture-checker',effort:'high'},qa:{model:'fixture-checker',effort:'medium'}},
  };
  const configPath=join(scratch,'local-config.json');writeFileSync(configPath,JSON.stringify(config));
  const template=readFileSync(new URL('../../entrypoints/workflow.js.tmpl',import.meta.url),'utf8');
  const source=after('--entry')?readFileSync(after('--entry'),'utf8'):
    template.replace('@METADATA@',JSON.stringify(meta,null,2)).replace('@CONFIG_PATH@',JSON.stringify(configPath));
  const end=source.indexOf('\n};');assert.ok(end>0&&source.startsWith('export const meta = {'));
  assert.ok(!source.includes('Mechanical Collector:')&&!source.includes('One Director correction round'));
  const calls=[],phases=[];
  const responses={collect:{ok:true,facts_path:'/report/facts.json'},direct:{ok:true,scenes:[{id:'s01',kind:'template'}]},
    factcheck:{ok:true,complete:true,rows:[{scene:'s01',sentence:0,quote:'A',source:'report.md',verdict:'supported'}]},
    build:{ok:true,proof:'LIVE'},qa:{ok:true,issues:[]},render:{ok:true,mp4:'/video/video.mp4',html:'/video/video.html',run_path:'/video/run.json'}};
  const AsyncFunction=Object.getPrototypeOf(async function(){}).constructor;
  const result=await new AsyncFunction('args','phase','agent','log',source.slice(end+3))(
    {dir:'/video',report_dir:'/report',run_key:'synthetic-host'},name=>phases.push(name),
    async(prompt,opts)=>{calls.push({prompt,opts});return responses[opts.label];},()=>{});
  assert.equal(result.ok,true);assert.deepEqual(phases,meta.phases.map(p=>p.title));
  assert.deepEqual(calls.map(c=>c.opts.label),['collect','direct','factcheck','build','qa','render']);
  const runtime=createRuntime(config,()=>{});
  assert.ok(calls.find(c=>c.opts.label==='build').prompt.includes(runtime.video_command+' ready /video --status-json'));
  assert.equal(calls[0].opts.model,config.models.runner.model);
  console.log('FIXTURE: generated entry executes public stages through explicit host bindings: PASS');
}finally{
  const trash=join(homedir(),'.Trash');mkdirSync(trash,{recursive:true});renameSync(scratch,join(trash,basename(scratch)));
}
