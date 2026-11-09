import assert from 'node:assert/strict';
import {test} from 'node:test';
import {createRuntime} from '../../workflows/claude-runtime.js';

const config={host:'claude-workflow',video_cli:['fixture-explainer'],python:['fixture-python'],
  policy_python:['fixture-policy-python'],policy_script:"/fixture/owner's policy.py",worker_model_id:'fixture-worker',
  reference_dir:'/fixture/references',models:{worker:{model:'fixture-worker',effort:'high'}}};
test('host binding preserves status, reserve, transcript measurement and recording contracts',()=>{
  const runtime=createRuntime(config,()=>{});
  assert.equal(runtime.video_command,"'fixture-explainer' report-video");
  assert.match(runtime.delegation.status,/status --runtime claude --role implementation-sidekick --work-type video --json$/);
  assert.match(runtime.delegation.reserve,/reserve --role implementation-sidekick --engine claude --worker-model 'fixture-worker'$/);
  assert.match(runtime.delegation.measure,/append --dry-run --runtime claude/);
  assert.match(runtime.delegation.record,/append --runtime claude/);
  assert.ok(runtime.delegation.status.includes("owner'\\''s policy.py"));
  assert.equal(runtime.models,config.models);
});
test('unsupported hosts and missing command identities fail closed',()=>{
  assert.throws(()=>createRuntime({...config,host:'unknown'},()=>{}),/supported host/);
  assert.throws(()=>createRuntime({...config,video_cli:[]},()=>{}),/argv/);
  assert.throws(()=>createRuntime({...config,worker_model_id:''},()=>{}),/policy bindings/);
});
