// FIXTURE: independent Refuter probes. No policy command or model runs.
import assert from 'node:assert/strict';
import {run} from '../../workflows/report-video.js';
const models={runner:{model:'r',effort:'low'},director:{model:'d',effort:'high'},factchecker:{model:'f',effort:'high'},qa:{model:'q',effort:'medium'},worker:{model:'w',effort:'high',agentType:'implementation-sidekick'},refuter:{model:'x',effort:'high'}};
const runtime={video_command:'fixture-explainer report-video',packet_command:'fixture-packet',reference_dir:'/fixture',log:()=>{},models,delegation:{status:'fixture-status',reserve:'fixture-reserve',measure:'fixture-measure',record:'fixture-record'}};
async function invoke(overrides={},binding=runtime,scenes=[{id:'s01',kind:'custom',brief_path:'/brief/s01'}]){
 const calls=[];
 const replies={collect:{ok:true,facts_path:'/facts'},direct:{ok:true,scenes},factcheck:{ok:true,complete:true,rows:[{verdict:'supported',quote:'A',source:'/source'}]},'custom-status':{ok:true},'custom-s01':{ok:true,transcript_path:'/fixture/non-read.jsonl',checkpoint:'/checkpoint'},'custom-usage-s01':{ok:true,turns:1,output_tokens:1},'refute-s01':{ok:true,issues:[],severity:'none'},'custom-log-s01':{ok:true},build:{ok:true,proof:'LIVE'},qa:{ok:true,issues:[]},render:{ok:true,mp4:'/v',html:'/h',run_path:'/r'},...overrides};
 const result=await run({args:{dir:'/project',report_dir:'/report',run_key:'fixture'},phase:()=>{},runtime:binding,agent:async(p,o)=>{calls.push(o.label);return replies[o.label]??null;}});
 return {result,calls};
}
let cases=0;
for(const key of ['status','reserve','measure','record']){
 const binding={...runtime,delegation:{...runtime.delegation,[key]:undefined}};
 const {result,calls}=await invoke({},binding);assert.equal(result.stage,'Build');assert.equal(result.ok,false);assert.deepEqual(calls,['collect','direct','factcheck']);cases++;
}
for(const role of ['worker','refuter'])for(const key of ['model','effort']){
 const binding={...runtime,models:{...models,[role]:{...models[role],[key]:undefined}}};
 const {result,calls}=await invoke({},binding);assert.equal(result.stage,'Build');assert.deepEqual(calls,['collect','direct','factcheck']);cases++;
}
for(const role of ['runner','director','factchecker','qa']){
 const {result,calls}=await invoke({},{...runtime,models:{...models,[role]:undefined}});assert.equal(result.stage,'inputs');assert.equal(calls.length,0);cases++;
}
const {result:template,calls:tc}=await invoke({},{...runtime,models:{runner:models.runner,director:models.director,factchecker:models.factchecker,qa:models.qa},delegation:undefined},[{id:'s01',kind:'template'}]);assert.equal(template.ok,true);assert.equal(tc.length,6);cases++;
for(const [key,value,forbidden] of [['custom-status',{ok:false},'custom-s01'],['custom-usage-s01',{ok:false,turns:0,output_tokens:0},'custom-log-s01'],['custom-log-s01',{ok:false},'build'],['custom-s01',{ok:false,transcript_path:'/fixture/non-read.jsonl',checkpoint:'/checkpoint'},'refute-s01']]){
 const {result,calls}=await invoke({[key]:value});assert.equal(result.ok,false);assert.ok(!calls.includes(forbidden));assert.ok(!calls.includes('render'));cases++;
}
for(const usage of [{turns:0,output_tokens:1},{turns:1.5,output_tokens:1},{turns:1,output_tokens:-1},{turns:1,output_tokens:1.5},{turns:40,output_tokens:1},{turns:1,output_tokens:20000}]){
 const {result,calls}=await invoke({'custom-usage-s01':{ok:true,...usage}});assert.equal(result.ok,false);assert.ok(!calls.includes('refute-s01'));assert.ok(!calls.includes('render'));cases++;
}
for(const proof of ['FIXTURE','REPLAYED']){
 const {result,calls}=await invoke({build:{ok:true,proof}});assert.equal(result.ok,false);assert.ok(!calls.includes('qa'));assert.ok(!calls.includes('render'));cases++;
}
console.log(`FIXTURE: ${cases} independent missing-binding, OFF/template, partial, usage-boundary and LIVE-gate assertions passed; no model or policy command ran.`);
