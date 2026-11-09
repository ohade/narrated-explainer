"""Caller data stays explicit, required terms persist, and receipts bind effective settings."""
import json

from narrated_explainer.report_video import nvideo


def test_explicit_local_bindings_and_effective_config_fingerprint(tmp_path):
    assert hasattr(nvideo, 'LOCAL_BINDINGS'), 'public video needs explicit caller bindings'
    project = tmp_path / 'video'
    nvideo.new(project)
    (project / 'facts.json').write_text('{"facts":[],"names":[]}')
    (project / 'video.json').write_text('{"report":".","sensitive_terms":[],"workers":3}')
    original = (project / 'video.json').read_bytes()
    supplied = {'sensitive_terms':['ExampleCo'], 'vision_python':'caller-python', 'vision_model':'caller-model', 'workers':2}
    token = nvideo.LOCAL_BINDINGS.set(supplied)
    try:
        cfg = nvideo.config(project)
        assert cfg['sensitive_terms'] == ['ExampleCo']
        assert cfg['vision_python'] == 'caller-python' and cfg['vision_model'] == 'caller-model'
        assert cfg['workers'] == 3
        before = nvideo.fingerprint(project)
        nvideo.LOCAL_BINDINGS.set({**supplied, 'vision_model':'different-model'})
        assert nvideo.fingerprint(project) != before, 'local model binding must invalidate a prior build'
    finally:
        nvideo.LOCAL_BINDINGS.reset(token)
    assert nvideo.config(project) == {'report':'.', 'sensitive_terms':[], 'workers':3}
    assert supplied['sensitive_terms'] == ['ExampleCo']
    assert (project / 'video.json').read_bytes() == original
