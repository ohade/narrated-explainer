"""Captioned Kokoro speech, cached by the complete request identity."""
import base64
from dataclasses import dataclass
import hashlib
import io
import json
import math
from pathlib import Path
import tempfile
import urllib.request
import wave

CACHE = Path.home() / ".cache/narrated-explainer-captioned"


@dataclass(frozen=True)
class Speech:
    wav_path: Path
    words: list
    timing_adjustments: tuple = ()


def synthesize(text: str, voice: str, base: str, speed: float) -> Speech:
    if not text.strip() or not 0.25 <= speed <= 4:
        raise ValueError("speech needs non-empty text and speed between 0.25 and 4")
    endpoint = base.rstrip("/") + "/dev/captioned_speech"
    body = {"model": "kokoro", "input": text, "voice": voice, "speed": speed,
            "response_format": "wav", "stream": False, "return_timestamps": True}
    key = hashlib.sha256(json.dumps([endpoint, body], sort_keys=True).encode()).hexdigest()
    CACHE.mkdir(parents=True, exist_ok=True)
    recording, wav_path = CACHE / (key + ".json"), CACHE / (key + ".wav")
    if recording.exists():
        payload = json.loads(recording.read_text())
    else:
        request = urllib.request.Request(endpoint, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=180) as response:
            payload = json.load(response)
    audio = base64.b64decode(payload["audio"], validate=True)
    # A streamed WAV header may declare more frames than the returned PCM contains.
    with wave.open(io.BytesIO(audio), "rb") as source:
        params = source.getparams()
        pcm = source.readframes(source.getnframes())
    if (params.nchannels, params.sampwidth, params.framerate) != (1, 2, 24000):
        raise ValueError("captioned speech must return 24 kHz mono 16-bit WAV")
    duration = len(pcm) / 48000
    words = [[row["word"].strip(), float(row["start_time"]), float(row["end_time"])]
             for row in payload["timestamps"] if row["word"].strip()]
    # Intersect a finite first-word interval crossing zero with the audio start.
    # Silence trimming has no fixed bound. Keep the raw provider response intact.
    adjustments = ()
    if words and math.isfinite(words[0][1]) and words[0][1] < 0 < words[0][2]:
        adjustments = ((0, words[0][1], 0.0),)
        words[0][1] = 0.0
    if not words or any(not 0 <= start <= end <= duration + 0.1 for _, start, end in words):
        raise ValueError("captioned speech returned absent or invalid word timestamps")
    if not wav_path.exists():
        with tempfile.NamedTemporaryFile(dir=CACHE, suffix=".wav", delete=False) as temporary:
            temporary_path = Path(temporary.name)
        with wave.open(str(temporary_path), "wb") as target:
            target.setnchannels(1)
            target.setsampwidth(2)
            target.setframerate(24000)
            target.writeframes(pcm)
        temporary_path.replace(wav_path)
    if not recording.exists():
        with tempfile.NamedTemporaryFile(mode="w", dir=CACHE, delete=False) as temporary:
            json.dump(payload, temporary)
            temporary_path = Path(temporary.name)
        temporary_path.replace(recording)
    return Speech(wav_path, words, adjustments)
