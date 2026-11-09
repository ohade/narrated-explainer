// Validate the public ESM exports and the actual legacy parser shape of its entry template.
import assert from 'node:assert/strict';
import {readFileSync,mkdtempSync,writeFileSync,renameSync,mkdirSync} from 'node:fs';
import {join,basename} from 'node:path';
import {homedir,tmpdir} from 'node:os';
import {spawnSync} from 'node:child_process';
import {meta,run} from '../../workflows/report-video.js';

assert.equal(typeof run,'function');assert.equal(meta.phases.length,6);
const template=readFileSync(new URL('../../entrypoints/workflow.js.tmpl',import.meta.url),'utf8');
const source=template.replace('@METADATA@',JSON.stringify(meta,null,2)).replace('@CONFIG_PATH@',JSON.stringify('/fixture/local-config.json'));
const end=source.indexOf('\n};');
assert.ok(source.startsWith('export const meta = {')&&end>0,'metadata must be first and literal');
const metadata=source.slice(0,end+3);
assert.ok(!/\$\{|\.\.\.|=>|\b(?:new|function)\b|\w+\(/.test(metadata));
const directory=mkdtempSync(join(tmpdir(),'public-workflow-syntax-'));
try {
  const path=join(directory,'workflow.mjs');
  writeFileSync(path,metadata+'\nasync function workflowBody(){\n'+source.slice(end+3)+'\n}\n');
  const checked=spawnSync(process.execPath,['--check',path],{encoding:'utf8'});
  assert.equal(checked.status,0,checked.stderr);
  console.log('public exports and literal-metadata entry syntax: PASS');
}finally{
  const trash=join(homedir(),'.Trash');mkdirSync(trash,{recursive:true});
  renameSync(directory,join(trash,basename(directory)));
}
