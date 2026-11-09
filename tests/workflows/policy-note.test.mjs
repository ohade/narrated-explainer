// FIXTURE workflow, optionally checked against a real policy CLI's read-only help.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {run} from '../../workflows/report-video.js';
const policy=process.argv[2];
let help='usage: append [--note NOTE]';
if(policy){
  const result=spawnSync('python3',[policy,'append','--help'],{encoding:'utf8'});
  assert.equal(result.status,0,result.stderr);help=result.stdout;
}
const model={model:'fixture',effort:'high'};
const runtime={video_command:'fixture-video',packet_command:'fixture-packet',reference_dir:'/fixture',log:()=>{},
  models:{runner:model,director:model,factchecker:model,qa:model,worker:model,refuter:model},
  delegation:{status:'fixture-status',reserve:'fixture-reserve',measure:'fixture-measure',record:'fixture-record'}};
const responses={collect:{ok:true},direct:{ok:true,scenes:[{id:'s01',kind:'custom',brief_path:'/fixture/brief.md'}]},
  factcheck:{ok:true,complete:true,rows:[{verdict:'supported',quote:'A',source:'/fixture/source.md'}]},
  'custom-status':{ok:true},'custom-s01':{ok:false,transcript_path:'/fixture/non-read.jsonl'},
  'custom-usage-s01':{ok:true,turns:1,output_tokens:1},'custom-log-s01':{ok:true}};
let record='';
const result=await run({args:{dir:'/video',report_dir:'/report',run_key:'note-contract'},runtime,phase:()=>{},
  agent:async(prompt,options)=>{if(options.label==='custom-log-s01')record=prompt;return responses[options.label]??null;}});
assert.equal(result.ok,false);
assert.match(record,/Outcome PARTIAL/);assert.match(record,/review-defects 0, severity none/);
const flag=record.match(/record this in (--[a-z-]+)/)?.[1];
assert.ok(flag&&help.includes(flag+' '),'partial-result recording must request a supported policy note flag; got '+flag);
console.log('FIXTURE partial-result prompt uses a supported note flag'+(policy?' (real CLI help checked)':'')+': PASS');
