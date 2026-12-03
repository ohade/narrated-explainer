# Code-review flavor

Read [teaching](../teaching.md) first. Resolve `by-commit` or `whole-pr` once from the request;
ask once when absent. Narration and animation-before-code are part of both modes.
The brief records the resolved format and mode; it does not override the user's request.

Freeze the repository, comparison base, target, head and ordered commit SHAs in `review.json`
before scene work. Record why the comparison base was chosen. Every displayed excerpt is checked
against its pinned ref, path and line range, allowing only the common display dedent. A substring
found elsewhere on the page does not prove placement. A moved branch must not change a rebuild.

## Opening and ending

Teach in two parts, and never start mid-story. A first slide that plays a scenario before it says
what the change is for fails the read-back test.

1. **Design meeting, no code panels.** The first slide states the goal (what the change is trying to
   do), the approach (how) and where in the system it acts, plus the work's status (what is built,
   what is still missing). Then one whole-system picture, then one slide per part, each one level
   deeper than the last: its states, its rules, its place in the lifecycle, its guards. Stop when a
   reader could sketch the mechanism without the code. A summary of the plan is not this part; it
   explains the mechanism.
2. **Pair code review.** The frozen source range and the code-mark legend, then code stops in the
   chosen order, each with the red arrow, cyan bar, green added-line strip and side card below. The
   narration walks the code the way a colleague would at one screen: what this line does, why it is
   here, what would break without it. When the design needs a call the branch has not written yet,
   give it a stop on the unchanged code, labeled as planned, with an arrow at the planned point and the
   failing test that demands it. Never present a planned call as written code.

End with a self-check and the actual evidence limits: what tests prove at the pinned head, what was
rerun for this deck, and what is not proven. Use [the review outline](../../templates/code-review-outline.md).

## By commit

Follow the frozen commit list. For each commit, show its narrated behavior animation before its
narrated code stops. Code comes from that commit's ref. Explain intermediate behavior as
intermediate, including when a later commit changes it. A slide covering several commits goes
before the first of them. Name merge/comment-only commits in the overview without inventing stops.

The tree shows net changed files with review-wide badges, bolds the current commit's changed
files with that commit's badge, and highlights the current code file at the same narration cue.
A historical file absent from the final diff is labeled as historical context.

## Whole PR

Show the final behavior once as an animated narrated story, then walk final-head source in runtime
order: entry, decisions, calls, writes, failure/recovery and tests. Name independent paths separately.
Author stable stop IDs and an explicit flow list; neither commit order nor alphabetical file order
defines the walk. Validate the flow against the pinned head. An exceptional historical excerpt has
its own pinned ref and an explicit historical label.

The tree shows net changed files, review-wide badges and the current file. It has no “this commit”
emphasis. Links and stop numbers derive from stable IDs. A reviewer's flow map is input only after
it has been checked against source; no additional reviewer pipeline is required.

In `content.py`, give every code stop an `id`, `section`, `chapter`, `role` and optional `links`
to other stop IDs. Set `FLOW = ['entry', 'decision', 'write', 'tests']` using exactly the IDs
in that project, once each. Existing numeric `slide` values remain source-data keys; displayed
stop numbers and link destinations come from `FLOW`. Use the pinned head's short SHA for every
ordinary stop. Historical exceptions set `historical=True` and a visible `historical_label`,
and still name a ref pinned in `review.json`.

Put the final-behavior high-level scenes at `where='intro'` in their authored insertion order.
Only a scene declared `static=True`, such as a self-check, may use `where='outro'`. The code-mark
legend sits between the behavior story and the code flow. Green source strips and tree badges
describe the net base-to-head comparison.

## Pictures, code and cues

Use actor zones and traveling tokens for behavior. Each code stop shows one file, one active target,
and a Dracula code panel. A red arrow/frame names the current code; a cyan bar identifies the
explained statement; a green strip marks added lines; a side card explains why, an example or result.
Use route cards for calls. Keep code at least 16 rendered pixels, with
no horizontal scrolling at 1600×1000 and 1440×900. Split long stops instead of shrinking code.

Resolve cue IDs from the clip's word timings. Marks, side cards, tree highlights and high-level
stages follow audio time, including pause, seek, replay and navigation. Do not guess delays.
Changing a semantic claim also changes a picture that expresses that claim. Declare reused clip
hashes and preserve their bytes; name re-recorded clips explicitly.

For a reused high-level scene, put ordered `(id, word, occurrence)` tuples in its `HL` entry's
`cues` list. Its `targets` map uses the same IDs and the exact, unique opening SVG tag to mark.
For example, `cues=[('dispatch', 'dispatch', 1)]` can name
`targets={'dispatch': '<rect x="20" y="30" width="120" height="60">'}` from the source picture.
Each target must occur once inside that picture. The adapter adds only `data-cue`; it keeps the
original geometry, labels and clip. Run `review cues` to resolve the named words, then rebuild.
Scenes without authored cues remain static. Legacy SVG delays do not supply missing word cues.
The cue buttons keep narration paused, and reduced motion shows the same selected stage.

## Controls and layout

The packaged deck shell draws every control; do not author your own. A left rail holds tactile
icon keys. The shown slide's keys sit at the top: play or pause (the largest key), replay, then
previous cue, the cue count and next cue. The deck keys sit at the bottom: slide list, all slides,
narration on or off, previous slide, the slide counter and next slide. Each key shows its name on
hover and keyboard focus, and gives a soft click when pressed (synthesized in the page; nothing
sounds before the first press). A slide list on the right shows every slide under its chapter's name.
It opens by default on windows 1600 px wide or more, then stays as the reader left it. There is no
header band: the slide uses the full width between the rail and the list. The builders pass the
chapter names to the shell, and the list takes each slide's title from its first heading.

## Project and commands

Keep `review.json`, frozen English `outline.md`, authored `content.py`, `cues.json` and `audio/`
in the project. Generated output is `code/`, `build/`, `narration.json` and `deck.html`.
New manifests contain `mode: by-commit` or `mode: whole-pr`; only legacy rebuilds may omit it.

Run `explainer review build <project>`, `explainer review cues <project>` and
`explainer review check <project>`. Follow [delivery](../delivery.md) for deck, bilingual/design
and browser acceptance. English source and intermediate checks do not close final delivery.
