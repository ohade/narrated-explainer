"""Record one cached captioned speech clip per slide, encoded as mono MP3."""
import argparse
import json
from pathlib import Path
import subprocess
import wave

from ..engines.captioned import synthesize
from ..speech import spoken_text


def speak(text: str, voice: str, kokoro: str, speed: float):
    """Record one narration text, after the shared respellings, with word timings."""
    return synthesize(spoken_text(text), voice, kokoro, speed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("deck_dir", type=Path)
    parser.add_argument("--voice", default="af_heart")
    parser.add_argument("--kokoro", default="http://127.0.0.1:8880")
    parser.add_argument("--speed", type=float, default=1.0)
    args = parser.parse_args(argv)
    narration = {k: v for k, v in json.loads((args.deck_dir / "narration.json").read_text()).items()
                 if not k.startswith("_")}
    out = args.deck_dir / "audio"
    out.mkdir(exist_ok=True)
    total = 0.0
    for slide in sorted(narration, key=int):
        speech = speak(narration[slide], args.voice, args.kokoro, args.speed)
        with wave.open(str(speech.wav_path), "rb") as clip:
            seconds = clip.getnframes() / clip.getframerate()
        mp3 = out / f"slide-{slide}.mp3"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(speech.wav_path),
                        "-ac", "1", "-b:a", "64k", str(mp3)], check=True)
        total += seconds
        print(f"slide {slide}: {seconds:5.1f}s  {mp3.stat().st_size // 1024} KB  words={len(speech.words)}")
    print(f"total {total / 60:.1f} min")
    return 0
