#!/usr/bin/env python3
"""Local narrated-video CLI. Success is quiet; failures have JSON detail."""
import argparse
from contextvars import ContextVar
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import traceback

from .. import __version__
from ..deck.shell import resource
from . import build_motion
from .facts import collect, contains_value, source_path, validate_prompt
from .gates import check_static, timeline

ENGINE = Path(__file__).resolve().parent
LOCAL_BINDINGS = ContextVar('report_video_local_bindings', default=None)
SCAFFOLD = '''from narrated_explainer.report_video.kit import MG, R, T, SKY, INK, tr
TITLE = "Narrated explainer"
SUBTITLE = "A picture follows its spoken words."
META = "Local narrated video"
SAY = {}
KEEP_CAPS = []

def picture():
    return (MG("s01-mark", R(80, 240, 240, 100, SKY, r=12), origin="0% 50%")
            + T(80, 180, "A picture follows its words", 32, INK, 700))

def motion(c):
    start, end = c.w(0, "picture"), c.e(0)
    return [tr("s01-mark", "sx", (start, 0), (end, 1, "l"))], [], (0, 0, 1280, 720)

SCENES = [dict(id="s01", title="A picture", color="sky", canvas=(1280, 720),
               svg=picture, motion=motion, facts=[],
               sentences=["The picture follows the words."])]
'''


class Failure(Exception):
    def __init__(self, stage, issues):
        self.stage, self.issues = stage, issues
        super().__init__(stage + " failed")


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2) + "\n")


def run(argv):
    result = subprocess.run(list(map(str, argv)), capture_output=True, text=True)
    if result.returncode:
        raise Failure("command", [{"code": "command_failed", "command": list(map(str, argv)),
                                   "exit": result.returncode, "stdout": result.stdout,
                                   "stderr": result.stderr}])
    return result.stdout


def config(project):
    local = LOCAL_BINDINGS.get() or {}
    authored = json.loads((project / "video.json").read_text())
    effective = {**local, **authored}
    effective['sensitive_terms'] = local.get('sensitive_terms', []) + authored.get('sensitive_terms', [])
    return effective


def report_root(project):
    return (project / config(project).get("report", ".")).resolve()


def load(project):
    return runpy.run_path(str(project / "storyboard.py"), init_globals=build_motion.MOTION_HELPERS)


def engine_inputs():
    paths = [p for p in ENGINE.rglob("*") if p.is_file()
             and (p.suffix in {".py", ".mjs", ".js"} or p.name in {"LICENSE", "NOTICE"})]
    paths += [ENGINE.parent / name for name in ("engines/captioned.py", "deck/shell.py", "deck/checks/design.py")]
    hashes = {"engine:" + str(path.relative_to(ENGINE.parent)): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in sorted(paths)}
    for name in ("report-tokens.css", "report-base.css"):
        hashes["resource:" + name] = hashlib.sha256(resource(name).encode()).hexdigest()
    return hashes


def fingerprint(project, selected=None):
    hashes = engine_inputs()
    hashes['config:effective'] = hashlib.sha256(json.dumps(config(project), sort_keys=True).encode()).hexdigest()
    paths = [project / "storyboard.py", project / "video.json", report_root(project) / "facts.json"]
    evidence = json.loads(paths[-1].read_text())
    paths += [source_path(report_root(project), row["file"]) for row in evidence["facts"]]
    paths += [source_path(report_root(project), file) for file in evidence.get("sources", [])]
    if config(project).get("require_factcheck"):
        paths.append(project / "factcheck.json")
    paths.append(project / "engine.json")
    paths += list((project / "scene_modules").rglob("*.py"))
    for scene in load(project).get("SCENES", []):
        if scene.get("type") == "illustration" and (not selected or scene["id"] in selected):
            paths += [asset_path(project, scene[key]) for key in ("image_path", "paths_path")]
            receipt = asset_path(project, scene["image_path"]).with_suffix(".image.json")
            if receipt.exists():
                paths.append(receipt)
    for path in sorted(set(paths)):
        hashes[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def asset_path(project, value):
    path = (project / value).resolve()
    if not path.is_relative_to(project.resolve()):
        raise ValueError("illustration assets must stay inside the video project")
    return path


def vision_command(project):
    cfg = config(project)
    return [cfg["vision_python"], ENGINE / "stroke_paths.py", "--model", cfg["vision_model"]]


def sensitive_terms(project, evidence):
    return evidence.get("names", []) + config(project).get("sensitive_terms", [])


def prepare_illustrations(project, scenes, *, offline=False):
    illustrations = [scene for scene in scenes if scene.get("type") == "illustration"]
    if not illustrations:
        return
    assets = [(scene, asset_path(project, scene["image_path"]), asset_path(project, scene["paths_path"]))
              for scene in illustrations]
    if offline:
        for scene, image, paths in assets:
            if not image.is_file() or not paths.is_file():
                raise ValueError("offline illustration requires recorded image and paths")
            gate = json.loads(paths.read_text())
            if gate.get("proof") not in {"FIXTURE", "REPLAYED"}:
                raise ValueError("offline illustration requires FIXTURE or REPLAYED paths")
        return
    # Fail before spending on an image if local extraction cannot run.
    command = vision_command(project)
    run(command + ["--check-model"])
    from .image_api import generate
    evidence = json.loads((report_root(project) / "facts.json").read_text())
    cfg = config(project)
    for scene, image, paths in assets:
        generate(scene["illustration_prompt"], image, sensitive_terms(project, evidence), model=cfg.get("image_model"))
        paths.parent.mkdir(parents=True, exist_ok=True)
        run(command + [image, paths, "--proof", "LIVE"])


def check_illustrations(project, scenes, proof):
    issues = []
    for scene in scenes:
        if scene.get("type") != "illustration":
            continue
        try:
            image, paths = [asset_path(project, scene[key]) for key in ("image_path", "paths_path")]
            stored = json.loads(paths.read_text())
            gate = stored.get("text_gate", {})
            if not gate.get("pass") or gate.get("image_sha") != hashlib.sha256(image.read_bytes()).hexdigest():
                raise ValueError("illustration text gate failed or image changed")
            if proof == "LIVE":
                # Run detection again; a hand-written passing row is insufficient.
                with tempfile.TemporaryDirectory() as folder:
                    checked = Path(folder) / "paths.json"
                    run(vision_command(project) + [image, checked, "--proof", "LIVE"])
                    if stored != json.loads(checked.read_text()):
                        raise ValueError("illustration paths differ from fresh detector output")
                generation = json.loads(image.with_suffix(".image.json").read_text())
                if generation.get("proof") != "LIVE" or generation.get("image_sha") != gate["image_sha"]:
                    raise ValueError("illustration has no matching LIVE generation receipt")
        except (Failure, ValueError, OSError, KeyError) as error:
            issues.append({"gate": "illustration", "code": "illustration_failed", "scene": scene["id"],
                           "message": str(error), "details": error.issues if isinstance(error, Failure) else None})
    return issues


def new(project):
    if project.exists():
        raise ValueError("new requires a directory that does not exist")
    sha = hashlib.sha1(json.dumps(engine_inputs(), sort_keys=True).encode()).hexdigest()
    project.mkdir(parents=True)
    (project / "storyboard.py").write_text(SCAFFOLD)
    write_json(project / "video.json", {"voice": "af_heart", "ticket": "", "report": ".",
                                         "style": "plain", "workers": 2})
    write_json(project / "engine.json", {"path": str(ENGINE), "sha": sha,
                                         "sha_kind": "package-content-sha1", "version": __version__})


def lint(project):
    ns, issues = load(project), []
    root = report_root(project)
    evidence = json.loads((root / "facts.json").read_text())
    registered = {(str(row["value"]), row["file"]) for row in evidence["facts"]}
    scenes = ns.get("SCENES", [])
    if not isinstance(scenes, list) or not 1 <= len(scenes) <= 20:
        issues.append({"code": "scene_limit", "message": "requires 1..20 scenes"})
    ids = set()
    for scene in scenes:
        sid = scene.get("id")
        if not isinstance(sid, str) or not sid or sid in ids:
            issues.append({"code": "scene_id", "scene": sid})
        ids.add(sid)
        sentences = scene.get("sentences", [])
        if not isinstance(sentences, list) or not 1 <= len(sentences) <= 8:
            issues.append({"code": "sentence_limit", "scene": sid})
        for sentence in sentences:
            text = sentence if isinstance(sentence, str) else sentence[0]
            if not isinstance(text, str) or not 1 <= len(text.split()) <= 75:
                issues.append({"code": "sentence_shape", "scene": sid})
        if not isinstance(scene.get("title"), str) or not callable(scene.get("svg")) or not callable(scene.get("motion")):
            issues.append({"code": "scene_shape", "scene": sid})
        for declaration in scene.get("facts", []):
            if not isinstance(declaration, (tuple, list)) or len(declaration) != 2:
                issues.append({"code": "fact_shape", "scene": sid})
                continue
            value, file = str(declaration[0]), declaration[1]
            try:
                if (value, file) not in registered or not contains_value(source_path(root, file).read_text(), value):
                    issues.append({"code": "fact_reference", "scene": sid, "value": value, "file": file})
            except (OSError, ValueError) as error:
                issues.append({"code": "fact_reference", "scene": sid, "message": str(error)})
        if scene.get("type") == "illustration":
            issues += [{"code": "illustration_prompt", "scene": sid, "message": message}
                       for message in validate_prompt(scene.get("illustration_prompt"), sensitive_terms(project, evidence))]
    for key in ("TITLE", "SUBTITLE", "META"):
        if not isinstance(ns.get(key), str):
            issues.append({"code": "storyboard_shape", "message": key + " must be a string"})
    write_json(project / "lint.json", {"issues": issues})
    if issues:
        raise Failure("lint", issues)
    return ns


def build(project, args):
    ns = lint(project)
    cfg = config(project)
    selected = set(args.scenes.split(",")) if args.scenes else None
    source = project / "storyboard.py"
    if selected:
        ids = {scene["id"] for scene in ns["SCENES"]}
        if not selected <= ids:
            raise ValueError("unknown selected scenes: " + ", ".join(sorted(selected - ids)))
    prepare_illustrations(project, [s for s in ns["SCENES"] if not selected or s["id"] in selected], offline=args.offline)
    with tempfile.TemporaryDirectory() as work:
        if selected:
            source = Path(work) / "selected.py"
            source.write_text("import runpy\n" +
                              f"globals().update(runpy.run_path({str(project / 'storyboard.py')!r}))\n" +
                              f"SCENES = [s for s in SCENES if s['id'] in {selected!r}]\n")
        argv = [sys.executable, "-m", "narrated_explainer.report_video.build_motion", source, project / "video.html",
                "--voice", cfg.get("voice", "af_heart"), "--speed", cfg.get("speed", 1),
                "--kokoro", cfg.get("kokoro", "http://127.0.0.1:8880"),
                "--whisper", cfg.get("whisper", "http://127.0.0.1:2022")]
        if args.offline:
            argv += ["--offline", "--timings", project / cfg.get("timings", "timings.json")]
        else:
            argv += ["--check-whisper"]
        run(argv)
    if cfg.get("style") == "watercolor":
        from .watercolor import apply
        path = project / "video.html"
        path.write_text(apply(path.read_text()))
    elif cfg.get("style", "plain") != "plain":
        raise ValueError("style must be plain or watercolor")
    write_json(project / "build.json", {"proof": "REPLAYED" if args.offline else "LIVE",
                                         "inputs": fingerprint(project, selected), "scenes": sorted(selected) if selected else None,
                                         "page_sha": hashlib.sha256((project / "video.html").read_bytes()).hexdigest()})


def check(project):
    ns = lint(project)
    receipt = json.loads((project / "build.json").read_text())
    issues = []
    page_path = project / "video.html"
    if receipt["inputs"] != fingerprint(project, receipt.get("scenes")) or receipt["page_sha"] != hashlib.sha256(page_path.read_bytes()).hexdigest():
        issues.append({"gate": "inputs", "code": "stale_build"})
    if receipt.get("scenes"):
        ns["SCENES"] = [s for s in ns["SCENES"] if s["id"] in receipt["scenes"]]
    issues += check_illustrations(project, ns["SCENES"], receipt["proof"])
    if config(project).get("require_factcheck"):
        from .storyboard_packet import packet, validate_factcheck
        issues += validate_factcheck(report_root(project), packet(project), json.loads((project / "factcheck.json").read_text()))
    hearing = None
    if receipt["proof"] == "LIVE":
        text = (project / "video.whisper.txt").read_text()
        hearing = float(text.splitlines()[0].split()[1])
    else:
        issues.append({"gate": "hearing", "code": "replayed_hearing",
                       "message": "Recorded fixtures cannot establish live hearing acceptance"})
    issues += check_static(report_root(project), ns, page_path.read_text(),
                           json.loads((project / "video.cues.json").read_text()), hearing)
    audit = subprocess.run(["node", str(ENGINE / "audit.mjs"), str(page_path)], capture_output=True, text=True)
    try:
        browser = json.loads(audit.stdout)
        issues += browser["issues"]
        session, subject = browser.get("browser_session"), browser.get("subject")
        if (browser.get("proof") != "LIVE" or not isinstance(session, dict)
                or not session.get("id") or not session.get("started_at")
                or type(session.get("pid")) is not int or session["pid"] <= 0
                or not isinstance(subject, dict) or subject.get("kind") != "LOCAL_FILE"
                or subject.get("path") != str(page_path.resolve())
                or subject.get("sha256") != hashlib.sha256(page_path.read_bytes()).hexdigest()
                or (audit.returncode and not browser["issues"])):
            issues.append({"gate": "browser", "code": "audit_receipt_invalid"})
    except json.JSONDecodeError:
        browser = {"stderr": audit.stderr}
        issues.append({"gate": "browser", "code": "audit_unavailable"})
    design = subprocess.run([sys.executable, "-m", "narrated_explainer.deck.checks.design", str(page_path)],
                            capture_output=True, text=True)
    if design.returncode:
        issues.append({"gate": "page", "code": "design_failed", "stdout": design.stdout, "stderr": design.stderr})
    result = {"pass": not issues, "proof": receipt["proof"], "inputs": receipt["inputs"],
              "page_sha": receipt["page_sha"], "scenes": receipt.get("scenes"), "issues": issues, "browser": browser}
    write_json(project / "check.json", result)
    if issues:
        raise Failure("check", issues)


def sheet(project):
    run(["node", ENGINE / "sheet.mjs", project / "video.html", project / "sheet.png", project / "transitions.png"])


def render(project):
    cfg = config(project)
    receipt = json.loads((project / "check.json").read_text())
    page = project / "video.html"
    if not receipt["pass"] or receipt["proof"] != "LIVE" or receipt["inputs"] != fingerprint(project, receipt.get("scenes")) or receipt["page_sha"] != hashlib.sha256(page.read_bytes()).hexdigest():
        raise ValueError("render requires a current, passing LIVE check.json")
    with tempfile.TemporaryDirectory() as work:
        silent = Path(work) / "silent.mp4"
        run(["node", ENGINE / "capture.mjs", page, silent, "--video", "--workers", cfg.get("workers", 2), "--fps", 15])
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", silent, "-i", project / "video.mp3",
             "-c:v", "copy", "-c:a", "aac", "-b:a", "96k", "-shortest", project / "video.mp4"])
    probe = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", project / "video.mp4"]))
    audio = json.loads(run(["ffprobe", "-v", "error", "-show_format", "-of", "json", project / "video.mp3"]))
    codecs = {stream["codec_type"]: stream["codec_name"] for stream in probe["streams"]}
    delta = abs(float(probe["format"]["duration"]) - float(audio["format"]["duration"]))
    # One video frame plus one AAC frame is the container quantisation bound.
    if codecs != {"video": "h264", "audio": "aac"} or delta > 1 / 15 + 1024 / 24000:
        raise ValueError("rendered codecs or duration do not match audio")
    write_json(project / "render.json", {"probe": probe, "mp3_duration": audio["format"]["duration"],
                                          "duration_delta": delta, "proof": "LIVE"})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["new", "facts", "lint", "build", "check", "sheet", "render", "ready"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--scenes")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--status-json", action="store_true",
                        help="emit the completed command and exit status as JSON")
    args = parser.parse_args(argv)
    project = args.directory.resolve()
    def finish(exit_code):
        if args.status_json:
            print(json.dumps({"command": args.command, "directory": str(project), "exit_code": exit_code}))
        return exit_code
    try:
        if args.command == "new":
            new(project)
        elif args.command == "facts":
            collect(project)
        elif args.command == "build":
            build(project, args)
        elif args.command == "ready":
            build(project, args)
            check(project)
            sheet(project)
        else:
            {"lint": lint, "check": check, "sheet": sheet, "render": render}[args.command](project)
    except Exception as error:
        # The CLI is the error boundary: keep console output bounded, preserve full detail in JSON.
        issues = error.issues if isinstance(error, Failure) else [{"code": "invalid_input", "message": str(error),
                                                                 "exception":type(error).__name__, "traceback":traceback.format_exc()}]
        path = project / (args.command + ".error.json") if project.is_dir() else project.parent / (project.name + ".error.json")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            write_json(path, {"stage": args.command, "issues": issues})
        except OSError as write_error:
            print(f"{args.command} failed; could not write details: {str(write_error)[:180]}", file=sys.stderr)
            return finish(1)
        print(f"{args.command} failed: {len(issues)} issue(s). Details: {path}", file=sys.stderr)
        for issue in issues[:13]:
            message = str(issue.get("message", issue.get("code", "failure"))).replace("\n", " ")[:180]
            print("  " + message, file=sys.stderr)
        return finish(1)
    return finish(0)


if __name__ == "__main__":
    sys.exit(main())
