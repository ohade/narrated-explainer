"""Template discovery can omit custom-worker policy bindings entirely."""
import importlib.util
import json
from pathlib import Path
import subprocess

import pytest


def test_generated_template_entry_needs_no_custom_policy(tmp_path):
    public = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location('entry_generator',public/'tools/migration/entries.py')
    entries = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entries)
    config = dict(schema=1,host='claude-workflow',
        public_skill=str(public/'skills/narrated-explainer/SKILL.md'),
        workflow_url=(public/'workflows/report-video.js').as_uri(),
        adapter_url=(public/'workflows/claude-runtime.js').as_uri(),
        reference_dir=str(public/'skills/narrated-explainer/references'),
        video_cli=['fixture-explainer'],python=['fixture-python'],cue_check_url='file:///fixture/check.mjs',
        local_config_path=str(tmp_path/'skills/explain/local-config.json'),
        workflow_entry_path=str(tmp_path/'project-git/workflows/explainer-video.js'),
        models={name:dict(model='fixture-'+name,effort='high') for name in ('runner','director','factchecker','qa')})
    try:
        outputs = entries.render(config,public)
    except KeyError as error:
        pytest.fail('template-only entry generation must support wholly absent policy bindings: '+str(error))
    for filename,content in outputs.items():
        path = tmp_path/filename
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(content)
    bindings = json.loads(Path(config['local_config_path']).read_text())
    assert not {'policy_python','policy_script','worker_model_id'} & bindings.keys()
    with pytest.raises(ValueError,match='policy bindings'):
        entries.render(dict(config,policy_script='/fixture/partial-policy.py'),public)
    result = subprocess.run(['node',str(public/'tests/workflows/entry.test.mjs'),'--entry',config['workflow_entry_path'],
                             '--config',config['local_config_path']],capture_output=True,text=True)
    assert result.returncode == 0, 'generated template-only host entry must run: '+result.stderr
