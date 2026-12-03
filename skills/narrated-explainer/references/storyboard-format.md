# Report-video storyboard contract

Read [teaching](teaching.md) and [simplifying](simplifying.md) before writing `storyboard.py`.
Start with the whole picture, separate systems, state counts and keep one claim per scene.
The installed `narrated_explainer.report_video` package owns the engine, kit, templates,
illustration and capture code. A project contains data and authored scenes, not another engine.

A project holds `storyboard.py`, `video.json`, engine/source identity, then generated audio,
HTML, cue and check receipts. Define `TITLE`, `SUBTITLE`, `META`, optional `ABOUT`, `SAY` and
`KEEP_CAPS`. `SCENES` contains 1–20 dictionaries with unique `sNN` IDs, title, color, 1–8 sentences
(at most 75 words each), `facts`, `svg()` and `motion(c)`. A sentence is a string or `(text, [])`.
The canvas defaults to `(1280, 720)`; `hud` is an optional unzoomed SVG layer.

## Motion and speech

`motion(c)` returns `(tracks, camera, rest_bbox)`. `c.w(sentence_index, "word")` resolves the
heard word's time; `c.s(index)` and `c.e(index)` are sentence start/end. `tr(id, property,
(time, value), ...)` supports `x`, `y`, `sx`, `sy`, `rot`, `o`, `draw` and `count`; `"l"` means
linear interpolation. Setup may be constant at zero, but actual change waits for the scene's
first sentence. Every sentence needs a cue on one of its own words. Extend reveals over speech.
Camera travel does not count toward the scene's movement share.

Use `SAY` for explicit pronunciation, such as `{"SQL": "sequel"}` (never spaced letters; see `storytelling.md`). Never narrate a filesystem
path. Cues resolve through pronunciation, so an identifier can cue its spoken form. Use color
by meaning and keep crisp SVG text above watercolor graphics. Label an inference visibly and
say “we infer” when making one. Preserve the source's claim and uncertainty.

## Facts and templates

Run `explainer report-video facts <project>` before authoring data pictures. Every shown number
declares the exact `(value, source_file)` in `facts`, indexed with its whole value in the source.
Dates and identifiers stay whole; their digit fragments are not separate facts. Count-up
intermediates are animation states; key values still require declarations. Templates never
invent labels, formatted values or evidence.

For example, with a synthetic `report.md` that states “The count is 12”:

```python
from narrated_explainer.report_video.templates import bars
from narrated_explainer.report_video.kit import SKY

TITLE, SUBTITLE, META = "A count", "Speech controls the reveal", "Synthetic example"
SAY, KEEP_CAPS = {}, []
parts = bars("s01", {
    "variant": "single", "max": 12,
    "items": [{"value": 12, "label": "Count", "text": "12", "color": SKY}],
    "facts": [("12", "report.md")],
}, [{"sentence": 0, "word": "count"}])
SCENES = [dict(id="s01", title="A count", color="sky",
               sentences=["The count is twelve."], **parts)]
```

`bars(prefix, data, reveal)` supports `single`, `range` (`low/high`), `stacked` and `ranked`.
Supply `max`, `value`, `label`, `text`, and one `{sentence, word}` reveal per item. `unit_grid`
uses `total`, `active`, optional `columns`, and supplied labels/text. A percent waffle uses
`total=100` with an exact declared active value. `time_axis` uses `start/end`, `timeline` or
`gantt`, and items with explicit intervals, labels and text. `inference` and `stamp` are overlays.
The caller owns every visible string.

## Custom scenes and source checking

A custom scene lives in `scene_modules/sNN.py` and exports `svg()` and `motion(c)`. Load it
lazily so lint can inspect the frozen scene before its drawing exists. Freeze claims, labels
and cues before dispatching a [scene-worker brief](scene-worker-brief.md).

For illustrated scenes, `illustration.scene_spec` receives the title, sentences, prompt, asset
paths, reveal, overlays and facts. Construct absolute asset paths under the project. Assets load
at build time. Provider generation requires scoped consent. Prompts contain no digits, tickets,
indexed private names, identifiers or paths. A text/digit detector must pass before generated
paths enter the page; missing/broken dependencies or detector failure block the scene. Preserve
the actual provider/detector receipts; do not hand-author a LIVE success row. Outline masks and
color wipes animate the image while crisp labels stay above it.

The storyboard packet exposes sentence claims, indexed source paths and `semantic_sha` to a
blind checker. Its `factcheck.json` has that hash and one supported, quoted row per sentence.
Workflow projects set `video.json.require_factcheck=true`. Checking rejects stale meaning,
missing/duplicate rows and quotations absent from the indexed source. Do not weaken that gate.
