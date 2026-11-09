// Bind the existing Workflow host; policy behavior stays in its configured tool.
function quote(value) {
  return "'"+value.replaceAll("'","'\\''")+"'";
}
function command(values) {
  if(!Array.isArray(values)||!values.length||values.some(v=>typeof v!=='string'||!v)) {
    throw new TypeError('command binding must be a nonempty argv array');
  }
  return values.map(quote).join(' ');
}

function policyCommands(config) {
  const keys=['policy_python','policy_script','worker_model_id'];
  if(!keys.some(key=>Object.hasOwn(config,key))) return undefined;
  if(!keys.every(key=>Object.hasOwn(config,key))||typeof config.policy_script!=='string'||!config.policy_script||
      typeof config.worker_model_id!=='string'||!config.worker_model_id) {
    throw new TypeError('provide complete policy bindings or omit the entire group');
  }
  const policy=command(config.policy_python)+' '+quote(config.policy_script);
  const scope='--runtime claude --role implementation-sidekick --work-type video';
  return {
    status:policy+' status '+scope+' --json',
    reserve:policy+' reserve --role implementation-sidekick --engine claude --worker-model '+quote(config.worker_model_id),
    measure:policy+' append --dry-run '+scope,
    record:policy+' append '+scope,
  };
}

export function createRuntime(config,log) {
  if(config.host!=='claude-workflow') throw new TypeError('provide the supported host');
  return {
    video_command:command(config.video_cli)+' report-video',
    packet_command:command(config.python)+' -m narrated_explainer.report_video.storyboard_packet',
    reference_dir:config.reference_dir,models:config.models,log,
    delegation:policyCommands(config),
  };
}
