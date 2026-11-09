"""FIXTURE intake and CLI routing; backend acceptance is tested with its port."""

import importlib
import importlib.util
from pathlib import Path
import sys
from types import ModuleType

import pytest

from narrated_explainer import cli


def intake_module():
    name = "narrated_explainer.flavors"
    assert importlib.util.find_spec(name) is not None, "The fixed flavor intake must exist"
    return importlib.import_module(name)


@pytest.mark.parametrize("kind,flavor,form", [
    ("material", "material", "page"),
    ("tutorial", "material", "deck"),
    ("animation", "material", "page"),
    ("report-video", "report-video", "video"),
])
def test_intake_selects_form_and_retains_narration(kind, flavor, form):
    selection = intake_module().select_intake(kind)
    assert selection == {"flavor": flavor, "form": form, "mode": None, "narration": True}


@pytest.mark.parametrize("mode", ["by-commit", "whole-pr"])
def test_review_intake_requires_explicit_teaching_order(mode):
    intake = intake_module()
    with pytest.raises(ValueError, match="by-commit.*whole-pr"):
        intake.select_intake("code-review")
    assert intake.select_intake("code-review", mode=mode) == {
        "flavor": "code-review", "form": "deck", "mode": mode, "narration": True}


def test_explicit_flavor_wins_and_new_authoring_has_no_legacy_default():
    intake = intake_module()
    assert intake.select_intake("code-review", flavor="report-video")["flavor"] == "report-video"
    assert intake.read_review_mode({}) == "by-commit"
    with pytest.raises(ValueError, match="by-commit.*whole-pr"):
        intake.author_review_mode(None)
    for bad in (None, "typo", ""):
        with pytest.raises(ValueError):
            intake.read_review_mode({"mode": bad})


def parse(argv):
    try:
        return cli._parser().parse_args(argv)
    except SystemExit:
        pytest.fail("The requested flavor namespace and supported arguments must parse")


def backend(monkeypatch, name, function):
    """A synthetic backend records routing only; it is not render proof."""
    calls = []
    full_name = "narrated_explainer." + name
    parts = full_name.split(".")
    for end in range(2, len(parts)):
        parent = ".".join(parts[:end])
        module = ModuleType(parent)
        module.__path__ = []
        monkeypatch.setitem(sys.modules, parent, module)
    module = ModuleType(full_name)
    def record(*args, **kwargs):
        calls.append((args, kwargs))
        return 0
    setattr(module, function, record)
    monkeypatch.setitem(sys.modules, full_name, module)
    return calls


@pytest.mark.parametrize("argv,module,function,want", [
    (["deck", "narrate", "sample", "--voice", "example", "--speed", "1.2"],
     "deck.narration", "main", ["sample", "--voice", "example", "--kokoro", "http://127.0.0.1:8880", "--speed", "1.2"]),
    (["deck", "check", "sample", "--html", "slides.html"],
     "deck.checks.deck", "main", ["sample", "--html", "slides.html"]),
    (["review", "cues", "sample"], "code_review.cues", "main", ["sample"]),
])
def test_deck_and_cue_namespaces_execute_the_selected_backend(monkeypatch, argv, module, function, want):
    calls = backend(monkeypatch, module, function)
    assert cli._run(parse(argv)) == 0
    assert calls == [((want,), {})], "Routing must execute the selected backend with the supplied inputs"


@pytest.mark.parametrize("action,module,function", [
    ("build", "code_review.build", "build"),
    ("check", "code_review.verify", "run"),
])
def test_review_namespace_executes_pinned_project_backend(monkeypatch, action, module, function):
    calls = backend(monkeypatch, module, function)
    assert cli._run(parse(["review", action, "sample"])) == 0
    assert calls == [(("sample",), {})]


@pytest.mark.parametrize("action", ["new", "facts", "lint", "build", "check", "sheet", "render", "ready"])
def test_report_video_namespace_executes_command_and_keeps_options(monkeypatch, action):
    calls = backend(monkeypatch, "report_video.nvideo", "main")
    args = parse(["report-video", action, "sample", "--scenes", "s01", "--offline", "--status-json"])
    assert cli._run(args) == 0
    assert calls == [(([action, "sample", "--scenes", "s01", "--offline", "--status-json"],), {})]


def test_material_build_keeps_the_existing_page_builder_and_voice_default(monkeypatch):
    from narrated_explainer import bundle
    calls = []
    def build(*args):
        calls.append(args)
        return Path("sample/dist/example.html")
    monkeypatch.setattr(bundle, "build", build)
    assert cli._run(parse(["build", "sample"])) == 0
    assert calls == [(Path("sample"), False, False)]


@pytest.mark.parametrize("namespace", ["deck", "review", "report-video"])
def test_namespace_help_is_nonmutating_and_bad_action_is_usage(namespace, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.main([namespace, "--help"]) == 0, "Each namespace must have nonmutating help"
    with pytest.raises(SystemExit) as error:
        cli.main([namespace, "unsupported", "sample"])
    assert error.value.code == 2
    assert list(tmp_path.iterdir()) == []
