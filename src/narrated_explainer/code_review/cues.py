#!/usr/bin/env python3
"""Cue anchors: narration word -> clip time. Data in, data out; no deck imports.

A cue is (id, word, occurrence). Each cue's word is the first match after the previous cue (case and
punctuation ignored); `occurrence` skips earlier matches. A missing word is an error, never a guess.
The voice may say a written word as several words ("1,024", "A/B"); such a word takes the time its spoken
form starts. A plain cue word the voice did not say as written is an error.

Library use:
  locate(text, cues)                  -> word positions in the narration text (raises CueError)
  resolve(narration, spec, timings)   -> {slide: [{'id','word','t'}]}; timings(text) -> [(word, start_s)]
CLI (needs Kokoro word timings): cues.py <pr-dir> [slide numbers]   writes <pr-dir>/cues.json
"""
import difflib
import json
import re
import sys
from pathlib import Path


class CueError(Exception):
    pass


def norm(word):
    return re.sub(r"[^a-z0-9-]", "", word.lower())


def locate(text, cues):
    written = [norm(w) for w in text.split()]
    written = [w for w in written if w]
    position, found = 0, []
    for cue_id, word, occurrence in cues:
        seen = 0
        for index in range(position, len(written)):
            if written[index] == norm(word):
                seen += 1
                if seen == occurrence:
                    found.append(index)
                    position = index + 1
                    break
        else:
            raise CueError("cue %s: word %r (occurrence %d) not found after word %d" % (cue_id, word, occurrence, position))
    return found


def resolve(narration, spec, timings, only=()):
    out = {}
    for slide, cues in spec.items():
        if only and slide not in only:
            continue
        words = timings(narration[slide])
        spoken_idx = [i for i, (w, _) in enumerate(words) if norm(w)]
        spoken = [norm(words[i][0]) for i in spoken_idx]
        written = [w for w in (norm(w) for w in narration[slide].split()) if w]
        start_of, said_as_written = align(written, spoken)
        positions = locate(narration[slide], cues)
        for (cue_id, word, _), p in zip(cues, positions):
            if not said_as_written[p] and not respoken(word):
                raise CueError("slide %s: cue %s word %r is not spoken as written" % (slide, cue_id, word))
        out[slide] = [{"id": cid, "word": norm(word), "t": round(words[spoken_idx[start_of[p]]][1], 3)}
                      for (cid, word, _), p in zip(cues, positions)]
    return out


def respoken(word):
    """True when the voice is expected to say a written word differently: a number or a respelled word."""
    from narrated_explainer.speech import spoken_text
    return any(ch.isdigit() for ch in word) or spoken_text(word) != word


def align(written, spoken):
    """Map each written word to the spoken word where it starts, and say whether it was spoken as written."""
    start_of, said_as_written = [0] * len(written), [False] * len(written)
    for tag, i1, i2, j1, _ in difflib.SequenceMatcher(a=written, b=spoken, autojunk=False).get_opcodes():
        for i in range(i1, i2):
            start_of[i] = j1 + (i - i1) if tag == "equal" else min(j1, len(spoken) - 1)
            said_as_written[i] = tag == "equal"
    return start_of, said_as_written


def cue_spec(content, order):
    spec = {str(order.code_num(content.OVERVIEW["slide"])): list(content.OVERVIEW["cues"])}
    spec.update({str(order.code_num(st["slide"])): [(c, w, o) for c, w, o, _ in st["cues"]] for st in content.STOPS})
    spec.update({str(order.num[('hl', n)]): list(data['cues'])
                 for n, data in getattr(content, 'HL', {}).items() if data.get('cues')})
    return spec


def main(argv=None):
    from . import loader
    argv = sys.argv[1:] if argv is None else argv
    pr = Path(argv[0]).resolve()
    only = argv[1:]
    content, order = loader.load(pr)
    from narrated_explainer.deck.narration import speak
    narration = json.loads((pr / "narration.json").read_text())
    existing = json.loads((pr / "cues.json").read_text()) if only and (pr / "cues.json").exists() else {}
    out = resolve(narration, cue_spec(content, order),
                  lambda text: [(w, start) for w, start, *_ in speak(text, "af_heart", "http://127.0.0.1:8880", 1.0).words], only)
    existing.update(out)
    existing = dict(sorted(existing.items(), key=lambda kv: int(kv[0])))
    (pr / "cues.json").write_text(json.dumps(existing, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    main()
