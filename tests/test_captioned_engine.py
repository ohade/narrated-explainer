"""FIXTURE protocol/cache checks and a fresh public deck-narration process."""

import base64
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import threading
import wave

import pytest


def adapter():
    name = "narrated_explainer.engines.captioned"
    assert importlib.util.find_spec(name) is not None, "Captioned speech must be available in the public package"
    return importlib.import_module(name)


def response(rows=None, channels=1):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\0\0" * 24000 * channels)
    return {"audio": base64.b64encode(buffer.getvalue()).decode(),
            "timestamps": rows if rows is not None else [
                {"word": "Hello", "start_time": 0.1, "end_time": 0.9}]}


def mock_provider(monkeypatch, tmp_path, payload):
    speech = adapter()
    calls = []
    def request(req, *, timeout):
        calls.append((req.full_url, json.loads(req.data), timeout))
        return io.BytesIO(json.dumps(payload).encode())
    monkeypatch.setattr(speech, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(speech.urllib.request, "urlopen", request)
    return speech, calls


@pytest.mark.parametrize("changed", [
    ("Hello", "voice", "http://localhost:2222", 1.0),
    ("Hello", "other", "http://localhost:1111", 1.0),
    ("Hello", "voice", "http://localhost:1111", 1.1),
    ("Hello again", "voice", "http://localhost:1111", 1.0),
])
def test_complete_request_identity_and_valid_cache_reuse(monkeypatch, tmp_path, changed):
    speech, calls = mock_provider(monkeypatch, tmp_path, response())
    first = speech.synthesize("Hello", "voice", "http://localhost:1111/", 1.0)
    again = speech.synthesize("Hello", "voice", "http://localhost:1111", 1.0)
    assert first == again and first.wav_path.is_file()
    assert calls == [("http://localhost:1111/dev/captioned_speech", {
        "model": "kokoro", "input": "Hello", "voice": "voice", "speed": 1.0,
        "response_format": "wav", "stream": False, "return_timestamps": True}, 180)]
    assert speech.synthesize(*changed).wav_path != first.wav_path
    assert len(calls) == 2, "Endpoint, voice, speed and text each belong to request identity"


def test_first_word_intersection_preserves_raw_response(monkeypatch, tmp_path):
    payload = response([{"word": "Hello", "start_time": -0.2, "end_time": 0.4}])
    speech, _ = mock_provider(monkeypatch, tmp_path, payload)
    result = speech.synthesize("Hello", "voice", "http://localhost:1111", 1.0)
    assert result.words == [["Hello", 0.0, 0.4]]
    assert result.timing_adjustments == ((0, -0.2, 0.0),)
    assert json.loads(next(speech.CACHE.glob("*.json")).read_text()) == payload
    with wave.open(str(result.wav_path), "rb") as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()) == (1, 2, 24000, 24000)


@pytest.mark.parametrize("rows", [
    [],
    [{"word": "Hello", "start_time": -0.2, "end_time": -0.1}],
    [{"word": "Hello", "start_time": -0.2, "end_time": 0}],
    [{"word": "Hello", "start_time": 0.5, "end_time": 0.4}],
    [{"word": "Hello", "start_time": 0.1, "end_time": 1.2}],
    [{"word": "Hello", "start_time": float("nan"), "end_time": 0.4}],
    [{"word": "Hello", "start_time": 0, "end_time": 0.2},
     {"word": "again", "start_time": -0.1, "end_time": 0.4}],
])
def test_invalid_timestamps_do_not_become_valid_recordings(monkeypatch, tmp_path, rows):
    speech, _ = mock_provider(monkeypatch, tmp_path, response(rows))
    with pytest.raises(ValueError, match="invalid word timestamps"):
        speech.synthesize("Hello", "voice", "http://localhost:1111", 1.0)
    assert list(speech.CACHE.iterdir()) == []


def test_wrong_wav_format_is_rejected(monkeypatch, tmp_path):
    speech, _ = mock_provider(monkeypatch, tmp_path, response(channels=2))
    with pytest.raises(ValueError, match="24 kHz mono 16-bit"):
        speech.synthesize("Hello", "voice", "http://localhost:1111", 1.0)


@contextmanager
def fixture_server():
    calls = []
    payload = json.dumps(response()).encode()
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((self.path, body))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", calls
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_public_deck_narration_runs_without_private_source(tmp_path):
    project = tmp_path / "deck"
    project.mkdir()
    (project / "narration.json").write_text(json.dumps({"_note": "FIXTURE", "1": "Hello"}))
    home = tmp_path / "home"
    home.mkdir()
    package = Path(__file__).resolve().parents[1] / "src"
    env = {**os.environ, "HOME": str(home), "PYTHONPATH": str(package), "PYTHONDONTWRITEBYTECODE": "1"}
    with fixture_server() as (base, calls):
        result = subprocess.run(["explainer", "deck", "narrate",
                                 str(project), "--kokoro", base], env=env, cwd=tmp_path,
                                capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, "Public deck narration must work without private source: " + result.stderr
    assert (project / "audio/slide-1.mp3").stat().st_size > 100
    assert calls == [("/dev/captioned_speech", {"model": "kokoro", "input": "Hello", "voice": "af_heart",
                     "speed": 1.0, "response_format": "wav", "stream": False, "return_timestamps": True})]
    cache = home / ".cache/narrated-explainer-captioned"
    assert len(list(cache.glob("*.wav"))) == len(list(cache.glob("*.json"))) == 1
