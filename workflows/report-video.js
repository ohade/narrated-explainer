export const meta = {
  name: 'explainer-video',
  description: 'Build an English narrated motion video from a finished, source-backed report',
  phases: [
    {title:'Collect'}, {title:'Direct'}, {title:'Fact-check'},
    {title:'Build'}, {title:'QA'}, {title:'Render'},
  ],
};

export async function run({args,phase,agent,runtime}) {


// Ported stage gates; host paths, model identities and policy commands are explicit bindings.
const ENGINE = runtime?.video_command;
const PACKET = runtime?.packet_command;
const REFERENCES = args?.reference_dir || runtime?.reference_dir;
const log = runtime?.log;
const boolean = {type:'boolean'}, string = {type:'string'};
function schema(properties,required=Object.keys(properties)) {
  return {type:'object',properties,required,additionalProperties:false};
}
const OK = schema({ok:boolean,detail:string},['ok']);
const SCENES = {type:'array',minItems:1,maxItems:20,items:schema({
  id:string,kind:{type:'string',enum:['template','custom','illustration']},brief_path:string,
},['id','kind'])};
const DIRECT = schema({ok:boolean,scenes:SCENES,detail:string},['ok','scenes']);
const FACT = schema({ok:boolean,complete:boolean,semantic_sha:string,rows:{type:'array',minItems:1,items:schema({
  scene:string,sentence:{type:'integer',minimum:0},quote:string,source:string,
  verdict:{type:'string',enum:['supported','overstated','unsupported']},
})}});
const BUILD = schema({ok:boolean,proof:{type:'string',enum:['LIVE','REPLAYED','FIXTURE']},
  check_path:string,sheet:string,transitions:string,detail:string},['ok','proof']);
const QA = schema({ok:boolean,issues:{type:'array',items:schema({scene:string,blocking:boolean,message:string})}});
const WORKER = schema({ok:boolean,transcript_path:string,checkpoint:string,turns:{type:'integer'},
  output_tokens:{type:'integer'},detail:string},['ok','transcript_path','checkpoint']);
const USAGE = schema({ok:boolean,turns:{type:'integer',minimum:0},output_tokens:{type:'integer',minimum:0}});
const REFUTE = schema({ok:boolean,issues:{type:'array',items:string},severity:{type:'string',enum:['none','low','medium','high']}});
const RENDER = schema({ok:boolean,mp4:string,html:string,run_path:string,detail:string},['ok','mp4','html','run_path']);
const completed=[];
function stop(stage,detail) {return {ok:false,stage,detail,completed};}
function supported(result) {
  return Boolean(result?.ok&&result.complete&&result.rows?.length&&
    result.rows.every(row=>row.verdict==='supported'&&row.quote.trim()&&row.source.trim()));
}
function readable(result) {return Boolean(result?.ok&&Array.isArray(result.issues)&&!result.issues.some(i=>i.blocking));}
function options(label,phaseName,profile,outputSchema) {
  return {label,phase:phaseName,...runtime.models[profile],schema:outputSchema};
}
function profileReady(name) {
  const p=runtime?.models?.[name];
  return typeof p?.model==='string'&&p.model.length>0&&typeof p.effort==='string'&&p.effort.length>0;
}
function customReady() {
  return ['worker','refuter'].every(profileReady)&&['status','reserve','measure','record'].every(
    name=>typeof runtime?.delegation?.[name]==='string'&&runtime.delegation[name].length>0);
}
function context(a) {
  return `Engine: ${ENGINE}. Project: ${a.dir}. Finished report: ${a.report_dir}. Run key: ${a.run_key}.
No SQL, KQL, live data queries or internal API reads. Use only this finished report.
Run commands to completion; no sleeps or polling, no package installs, no hooks/settings changes.
For nvideo commands append --status-json and read the returned exit_code; success requires 0
and a completed Bash tool result. Run one command per Bash call, without an echo follow-up.
A refusal, replay or mock never counts as LIVE execution. A synthetic source stays labelled FIXTURE
when fresh commands and browser processes produce LIVE runtime receipts.`;
}
function factPrompt(base) {
  return `${base}
You are the blind Fact checker. Run ${PACKET} ${args.dir} to get only
sentences and declared source paths. Never read storyboard.py text, Director comments, reasoning or briefs.
Read the named source files. Check EVERY sentence, including nonnumeric meaning. Return exactly one row
per (scene, sentence), a verbatim source quote and supported/overstated/unsupported verdict.
Write ${args.dir}/factcheck.json. complete is true only when the packet's entire sentence set is covered.
Include the packet's semantic_sha unchanged; nvideo check validates coverage and verbatim quotes.
Do not edit the storyboard. Unsupported inference must be explicitly labelled and stated as we infer.`;
}
function buildPrompt(base) {
  return `${base}
Run ${ENGINE} ready ${args.dir} --status-json. ready performs build, check and sheet
for the whole project. Read check.json and all command/error JSON.
Return ok only on exit 0, pass true, proof LIVE and current input/page hashes. Do not weaken a gate.
The check validates current hashes and a fresh browser_session bound to its LOCAL_FILE subject.
Build the entire video, including unchanged scenes; speech uses its content-bound cache.
Selected scenes: ${JSON.stringify(args.scenes||[])}. Geometry revision: ${JSON.stringify(args.revision||'')}.
Return labelled ${args.dir}/sheet.png and ${args.dir}/transitions.png. Do not read individual frames
unless a gate names the frame. Stop on a concrete blocker.`;
}
function qaPrompt(base) {
  return `${base}
Read ${args.dir}/sheet.png, ${args.dir}/transitions.png and the scene claims from
${PACKET} ${args.dir}. Review clutter, empty area, misleading legend,
unreadable labels and whether pictures explain the claims. Do not query data or alter claims.
Write ${args.dir}/qa.json; return each issue with scene, blocking and message. No single-frame reads
unless a sheet or gate points at one. ok is true only when no blocking issue remains.`;
}

if (!runtime||typeof ENGINE!=='string'||!ENGINE||typeof PACKET!=='string'||!PACKET||
    typeof phase!=='function'||typeof agent!=='function'||typeof log!=='function'||
    !['runner','director','factchecker','qa'].every(profileReady)) {
  return stop('inputs','Provide explicit public commands, model profiles, log and host callbacks.');
}
if (!args||typeof args.dir!=='string'||!args.dir.startsWith('/')||typeof args.report_dir!=='string'||
    !args.report_dir.startsWith('/')||typeof args.run_key!=='string'||!args.run_key) {
  return stop('inputs','Provide absolute dir and report_dir, and a stable run_key.');
}
if (args.scenes&&(!Array.isArray(args.scenes)||args.scenes.some(s=>!/^s\d{2}$/.test(s)))) {
  return stop('inputs','scenes must be an array of exact scene ids, for example s05.');
}
if (typeof REFERENCES!=='string'||!REFERENCES.startsWith('/')) return stop('inputs','reference_dir must be absolute.');
const base=context(args);
phase('Collect');
const collector=await agent(`${base}
Mechanical Collector: verify the report exists and is complete. Run ${ENGINE} facts ${args.report_dir} --status-json.
Run ${ENGINE} new ${args.dir} only if the project is absent; do not overwrite an existing storyboard.
Set video.json report to ${args.report_dir}, voice ${args.voice||'af_heart'}, style ${args.style||'plain'}, require_factcheck true.
Keep the engine pinned in engine.json. Recheck each collected value/file/line against its source.
Return facts_path; do not make a model-run analysis. No model judgement is needed here.`,
  options('collect','Collect','runner',schema({ok:boolean,facts_path:string,detail:string},['ok','facts_path'])));
if (!collector?.ok) return stop('Collect',collector?.detail||'Collector did not complete.');
completed.push('Collect');

phase('Direct');
const director=await agent(`${base}
Read report text, facts.json and ${REFERENCES}/storyboard-format.md. Write storyboard.py only, plus
lead-owned briefs for custom scenes using ${REFERENCES}/scene-worker-brief.md. Freeze every claim,
label, number, source, reveal word and colour meaning. Use 1..20 scenes, 1..8 sentences each, <=75 words each.
English only, full clear sentences, charts/infographics carry the explanation. The plum Inference pill
requires we infer in narration. SAY drops DEV-, reads ids digit by digit, dates as words, never paths.
Prefer scale-correct bars, grid or time_axis templates. Custom SVG/motion functions load their scene
module lazily so lint works before a worker writes it. Each custom brief permits only its module and tests,
captures dirty state, also expects the files later stages write (factcheck.json from Fact-check, nvideo
receipts, earlier scenes' modules, tests and checkpoints), pins exact checks including a naive-wrong case,
checks its scene with ${ENGINE} ready <project> --scenes sNN --status-json (whole-project ready belongs to the
Build stage), and caps 40 turns/20000 output tokens.
Illustration scenes are allowed only when images_authorized=${Boolean(args.images_authorized)}; their prompts
must be generic, contain no digits/tickets/names from facts.json, and their assets stay under the project.
${args.template_only?'Use only templates; exactly two scenes for this explicitly labelled acceptance fixture.':''}
Content revision: ${JSON.stringify(args.content_revision||'')}. Run ${ENGINE} lint with --status-json; return ok only at exit 0.
Return each scene id/kind and its brief_path for a custom scene; no reasoning bundle in this result.`,
  options('direct','Direct','director',DIRECT));
if (!director?.ok) return stop('Direct',director?.detail||'Director did not complete.');
const ids=new Set(director.scenes.map(s=>s.id));
if (ids.size!==director.scenes.length||args.scenes?.some(s=>!ids.has(s))) return stop('Direct','Duplicate or unknown scene ids.');
if (director.scenes.some(s=>s.kind==='illustration')&&!args.images_authorized) return stop('Direct','Image generation is not authorized.');
completed.push('Direct');

phase('Fact-check');
let checked=await agent(factPrompt(base),options('factcheck','Fact-check','factchecker',FACT));
if (!supported(checked)) {
  if (!checked) return stop('Fact-check','Fact checker did not return.');
  const fixed=await agent(`${base}\nOne Director correction round. Read factcheck.json, repair the unsupported
sentences in storyboard.py without changing sourced values, then run ${ENGINE} lint.\nIssues: ${JSON.stringify(checked.rows)}`,
    options('fact-fix','Fact-check','director',OK));
  if (!fixed?.ok) return stop('Fact-check','Director correction failed.');
  checked=await agent(factPrompt(base),options('factcheck-recheck','Fact-check','factchecker',FACT));
  if (!supported(checked)) return stop('Fact-check','Unsupported or uncovered sentences remain after one correction.');
}
completed.push('Fact-check');

phase('Build');
const custom=director.scenes.filter(s=>s.kind==='custom'&&(!args.scenes?.length||args.scenes.includes(s.id)));
if (custom.length&&!customReady()) return stop('Build','Custom scenes require explicit admission, usage, recording and worker/refuter bindings.');
const customIds=director.scenes.filter(s=>s.kind==='custom').map(s=>s.id);
// Briefs are frozen before Fact-check and before earlier workers run; a selected-scene revision
// keeps every other accepted scene on disk.
function expectedState(id) {
  const earlier=args.scenes?.length?customIds.filter(s=>s!==id):customIds.slice(0,customIds.indexOf(id));
  const scenes=earlier.map(s=>`scene_modules/${s}.py, tests/test_${s}.py, ${s}.checkpoint.md, ${s}.review.json`);
  return `Expected pipeline state, written after the brief: ${args.dir}/factcheck.json from the Fact-check
stage; nvideo receipts lint.json, build.json, check.json, video.html, video.mp3, video.cues.*, video.spoken.txt,
video.whisper.txt, sheet.png, transitions.png and *.error.json${scenes.length?`; earlier scenes' ${scenes.join('; ')}`:''}.
Read them as context and never edit them. Any other unexpected path stops work.`;
}
for (const scene of custom) {
  if (!scene.brief_path) return stop('Build',`Missing lead-owned brief for ${scene.id}.`);
  let accepted=false,usedTurns=0,usedTokens=0;
  for (let round=0;round<=2;round++) {
    if (usedTurns>=40||usedTokens>=20000) return stop('Build',`Custom scene ${scene.id} exhausted its total budget.`);
    const suffix=round?`-fix${round}`:'';
    const status=await agent(`${base}\nBefore dispatch ${scene.id}${suffix}, run ${runtime.delegation.status}. Exit 3 is demoted; exit 2 is
unavailable identity/telemetry; exit 4 is probation, which allows one correction round where this workflow
allows two. Each blocks this dispatch; never reenable or relabel. On exit 0, reserve the dispatch:
${runtime.delegation.reserve} --task "report-video ${args.run_key} ${scene.id}${suffix}" --brief ${scene.brief_path}. Return ok only when status exited 0
and reserve exited 0.`,
      options('custom-status','Build','runner',OK));
    if (!status?.ok) return stop('Build','Custom-scene delegation status blocks dispatch.');
    const worker=await agent(`${base}\nImplement exactly ${scene.id}. Read the immutable lead-owned brief ${scene.brief_path}.
This dispatch is round ${round}; the total cap is two correction rounds. Worker budget: 40 turns and
20000 output tokens; stop PARTIAL at either cap.
This dispatch has at most ${40-usedTurns} turns and ${20000-usedTokens} output tokens remaining.
Do not write the brief, storyboard, hooks, settings, enforcement or release/bypass markers.
Read effective model/effort from your fresh transcript before edits;
they must be ${runtime.models.worker.model}/${runtime.models.worker.effort} as dispatched. Unexpected scope stops work. ${expectedState(scene.id)}
Check your scene with ${ENGINE} ready ${args.dir} --scenes ${scene.id} --status-json; the
whole-project ready runs in the Build stage after every custom scene exists. Fix-round findings live
in ${args.dir}/${scene.id}.review.json. Run every exact check and code-style self-check. Write the bounded
checkpoint. Return your actual transcript path. Optional turn/token counts are only estimates;
the next stage measures the completed transcript. Do not commit or communicate with the user.`,
      options(`custom-${scene.id}${suffix}`,'Build','worker',WORKER));
    if (!worker) return stop('Build',`Worker ${scene.id} did not return; lead must inspect its lane.`);
    const measured=await agent(`${base}\nMeasure completed worker ${scene.id}${suffix}, transcript ${worker.transcript_path}.
Run ${runtime.delegation.measure}
with task report-video ${args.run_key} ${scene.id}${suffix}, outcome PARTIAL, --worker-transcript,
and actual worker/lead model IDs from their fresh transcripts. This is a read-only usage probe.
Return the printed row's turns and map tokens.output to the output_tokens result field,
never the worker's estimates.
ok requires exit 0, evidence transcript, model_mismatch false, malformed_lines zero and nonzero turns.
Missing identity or usage returns ok false with zero counts; never guess or record a result here.`,
      options(`custom-usage-${scene.id}${suffix}`,'Build','runner',USAGE));
    if (!measured?.ok||!Number.isInteger(measured.turns)||measured.turns<1||
        !Number.isInteger(measured.output_tokens)||measured.output_tokens<0) {
      return stop('Build','Worker transcript usage could not be measured; no further dispatch.');
    }
    usedTurns+=measured.turns; usedTokens+=measured.output_tokens;
    const overBudget=usedTurns>=40||usedTokens>=20000;
    const refuter=worker.ok&&!overBudget?await agent(`${base}\nIndependently refute ${scene.id} against ${scene.brief_path}.
Read the diff and rerun the exact checks; do not read the worker transcript or edit implementation.
Write ${args.dir}/${scene.id}.review.json with blocking findings inside the brief. Outside-brief findings
are a new scope for the lead, never a correction. Return ok only when all invariants and commands pass.`,
      options(`refute-${scene.id}${suffix}`,'Build','refuter',REFUTE)):null;
    if (refuter&&!['none','low','medium','high'].includes(refuter.severity)) {
      return stop('Build','Refuter severity is missing; worker result remains unrecorded.');
    }
    const recorded=await agent(`${base}\nRecord worker ${scene.id}${suffix}, transcript ${worker.transcript_path},
using ${runtime.delegation.record}.
Task: report-video ${args.run_key} ${scene.id}${suffix}. Read actual identity/model/effort and use
--worker-transcript; use actual lead model. Outcome ${worker.ok&&refuter?.ok?'COMPLETE':'PARTIAL'},
rounds ${round}, review-defects ${refuter?.issues?.length||0}, severity ${refuter?.severity||'none'}.
${refuter?'Review completed; use only returned findings.':'Review not performed; record this in --note.'}
No invented cost/usage/model or runtime receipt. Return ok only at exit 0; an unrecordable result stops further dispatch.`,
      options(`custom-log-${scene.id}`,'Build','runner',OK));
    if (!recorded?.ok) return stop('Build','Worker result could not be recorded.');
    if (overBudget) return stop('Build',`Custom scene ${scene.id} exceeded its total budget.`);
    if (!worker.ok) return stop('Build',`Worker ${scene.id} returned partial or blocked.`);
    if (refuter?.ok) {accepted=true;break;}
    if (!refuter) return stop('Build','Refuter did not return.');
  }
  if (!accepted) return stop('Build',`Custom scene ${scene.id} failed after two correction rounds.`);
}
if (args.revision) {
  const revision=await agent(`${base}\nApply this geometry-only revision to ${JSON.stringify(args.scenes||[])}:
${JSON.stringify(args.revision)}. Preserve all claims, narration, labels, values and sources exactly.
No new data or external request. Run ${ENGINE} lint and focused checks; if meaning would change, stop and
require a new content_revision/run_key. One correction pass, no scope expansion.`,
    options('revision','Build','director',OK));
  if (!revision?.ok) return stop('Build','Scene revision failed.');
}
let built=await agent(buildPrompt(base),options('build','Build','runner',BUILD));
if (!built?.ok||built.proof!=='LIVE') return stop('Build',built?.detail||'A passing LIVE build is required.');
completed.push('Build');

phase('QA');
let qa=await agent(qaPrompt(base),options('qa','QA','qa',QA));
if (!readable(qa)) {
  if (!qa) return stop('QA','Visual reviewer did not return.');
  const fixed=await agent(`${base}\nOne visual correction pass from qa.json. Preserve the accepted claims,
narration, fact declarations and colour meanings; fix only the listed scene geometry/layout.
No external generation or new dependencies. Run lint and all affected checks.\nIssues: ${JSON.stringify(qa.issues)}`,
    options('qa-fix','QA','director',OK));
  if (!fixed?.ok) return stop('QA','Visual correction failed.');
  built=await agent(buildPrompt(base),options('build-recheck','QA','runner',BUILD));
  if (!built?.ok||built.proof!=='LIVE') return stop('QA','Corrected video failed its LIVE gates.');
  qa=await agent(qaPrompt(base),options('qa-recheck','QA','qa',QA));
  if (!readable(qa)) return stop('QA','Blocking visual issues remain after one correction.');
}
completed.push('QA');

phase('Render');
const rendered=await agent(`${base}\nRun ${ENGINE} render ${args.dir} --status-json and wait for the command.
Do not poll. Check render.json: video h264, audio aac, 15 fps, duration within one video plus AAC frame of MP3.
Write run.json with the exact engine SHA, source/input hashes, factcheck/check/QA/render paths, proof LIVE,
MP4 and HTML paths, scene selection, and observed stage receipts. Keep unsupported cost/usage unknown.
Return ok only on exit 0 and all named files existing; do not publish externally.`,
  options('render','Render','runner',RENDER));
if (!rendered?.ok) return stop('Render',rendered?.detail||'Render did not complete.');
completed.push('Render');
log('Video and interactive HTML are ready for delivery.');
return {ok:true,completed,...rendered};

}
