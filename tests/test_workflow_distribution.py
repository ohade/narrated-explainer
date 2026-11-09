"""An installed distribution owns the generic workflow, guides and entry templates."""
from pathlib import Path
import subprocess
import zipfile


def test_wheel_contains_generic_orchestration_and_discovery_templates(tmp_path):
    public = Path(__file__).resolve().parents[1]
    result = subprocess.run(['uv','build','--wheel','--out-dir',str(tmp_path)],cwd=public,text=True,capture_output=True)
    assert result.returncode == 0, result.stderr
    with zipfile.ZipFile(next(tmp_path.glob('*.whl'))) as wheel:
        files = set(wheel.namelist())
        required = {'narrated_explainer/resources/workflows/report-video.js',
                    'narrated_explainer/resources/workflows/claude-runtime.js',
                    'narrated_explainer/resources/entrypoints/workflow.js.tmpl',
                    'narrated_explainer/resources/skill/SKILL.md',
                    'narrated_explainer/resources/migration/dispatch.py'}
        assert required <= files, 'installed workflow must own its full public resource closure: '+repr(required-files)
