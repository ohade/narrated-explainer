"""Read public discovery paths from an installed wheel or a source checkout."""
from importlib.resources import files
import json
from pathlib import Path


def resource_paths():
    package = Path(str(files('narrated_explainer')))
    resources = package/'resources'
    if resources.is_dir():
        workflow,skill = resources/'workflows',resources/'skill'
    else:
        source = package.parent.parent
        workflow,skill = source/'workflows',source/'skills/narrated-explainer'
    paths = {'workflow_url':workflow/'report-video.js','adapter_url':workflow/'claude-runtime.js',
             'public_skill':skill/'SKILL.md','cue_check_url':package/'code_review/cue-check.mjs'}
    if not all(path.is_file() for path in paths.values()):
        raise RuntimeError('public discovery resources are incomplete; rebuild the distribution')
    return {key:(path.resolve().as_uri() if key.endswith('_url') else str(path.resolve()))
            for key,path in paths.items()} | {'reference_dir':str((skill/'references').resolve())}


if __name__ == '__main__':
    print(json.dumps(resource_paths()))
