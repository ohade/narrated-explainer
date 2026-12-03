# Material: animated page or narrated deck

Read [teaching](../teaching.md) and [simplifying](../simplifying.md) first.
An animation request selects the page flow below. A tutorial or presentation selects
the deck flow at the end. Both retain narration.

You turn the user's material into a short animated story that a reader plays in any browser. The
result is one HTML file that works offline: the voice is recorded on this machine with an
open-source model and embedded in the file.

The `explainer` command does the mechanical work (recording, checking, bundling, snapshots,
video). You do the thinking: what the story is, what moves on screen, and what the narrator
says.

## 0. Check the tools

Run `explainer doctor`. If the command is missing, ask the user to clone
`https://github.com/ohade/narrated-explainer` and run `./setup.sh` (macOS or Linux) or
`./setup.ps1` (Windows, experimental). Do not continue without it; the voice and the checks need
the local models.

## 1. Understand the material

Read all of it. Then read `../simplifying.md`: it says how to cut, order and rename a
hard subject before anything is drawn. Then write down, for yourself:

- **The one takeaway**: the sentence a viewer should be able to say afterwards.
- **The audience**: what they already know. Explain every term they do not.
- **The facts in teaching order**: the minimum facts a viewer needs to reach the takeaway, each
  one using only what came before it.
- **The familiar object and its mapping, if any**: what stands for the rule, what each part
  means, and where the likeness ends.
- **The plain-word term list**: one plain word per actor, used everywhere; code names only in the
  description or a legend.
- **A requested comparison, if there is one**: show the sourced alternatives as two modes.
  Otherwise teach the correct model directly. Do not invent a wrong view or replay old questions.

Ask the user at most two questions, and only when the answer changes the story (usually the
audience or which contrast matters). Otherwise decide and state your assumption.

## 2. Storyboard before code

Create the folder with `explainer new <dir>`, then write `<dir>/storyboard.md`. It builds from
what step 1 produced: the actors take their names from the term list, the model carries the
object's mapping, and the moments follow the facts in teaching order.

1. The takeaway, the audience and the modes.
2. **Actors**: three to six things on screen (boxes, people, a stopwatch, a queue, tokens that
   travel). Each one has a place in a 1200-wide view and one job.
3. **The model**: the few numbers or states that change over story time `t`. Everything drawn is
   derived from these, so captions, labels and drawings can never disagree.
4. **Positions**: an optional intro of two or three steps that sets the scene, then five to ten
   moments. For each: `t`, what changes on screen (one change per moment), the caption, and an
   optional sound cue. More than about ten moments in one mode and level usually means two
   explainers; `explainer check` warns about it.
5. **Levels**: always start with the simple version. The first level is the whole story in three
   to five moments; each deeper level keeps those moments and adds only the details that answer
   the next question about one of them. "Layer the depth" in `../simplifying.md` gives
   the rules. Declare them in `story.json` as `levels` (shallowest first); a moment or intro step
   with a `levels` list plays only at those levels. The viewer picks a level from the start menu,
   and each level needs at least three moments and a `heart` moment.

Show the storyboard to the user when they asked to review the plan; otherwise continue.

Read `../storytelling.md` for caption and pacing rules.

## 3. Write the story

- `story.json` holds every word: title, description, modes, timing, the at-rest caption, intro
  steps and moments. Captions are the narration script. Write them to be heard: short sentences,
  present tense, concrete numbers, no abbreviations the voice would stumble on (add them to
  `pronounce`, for example `"SQL": "sequel"`; never respell with spaces between letters, see
  `references/storytelling.md`).
- `scene.js` holds the pure model `stateAt(mode, t)` and the drawing. Build every SVG node once
  in `build`, and in `draw` only change attributes from `state` and `ctx`. Use the kit's
  primitives before drawing your own. Read `../scene-authoring.md` for the kit API and
  the patterns for travel, pop-ins and the stopwatch intro.

The contract for both files is `docs/architecture.md` in the repository.

## 4. Draft without a voice

Recording is the slowest step, and every caption edit makes it stale. So draft and fix the story
silently, and record the voice once, at the end:

```bash
explainer build <dir> --no-voice      # writes <dir>/dist/<id>.html without narration
explainer check <dir> --no-voice      # story rules, layout, network calls; skips only the voice
explainer snapshots <dir> --no-voice  # every frame, plus contact sheets, in <dir>/dist/snapshots/
```

`explainer check` also verifies that the explainer fits common screens. When it warns about small
text at 1440x900 or larger, shorten or split the scene.

## 5. Look at the contact sheets

`explainer snapshots` writes one PNG per mode and position, and contact sheets (`sheet-*.png`):
up to six labelled frames each, one set per mode and level. Look at every sheet. Open a single
frame only when a sheet shows a suspect spot. Passing tests do not show overlapping labels. Fix
and repeat until all of these hold, using `../quality-checklist.md`:

- No text overlaps other text, a box edge or a token, at any position and in every mode.
- Every label is readable: at least 18 units high, a halo where it crosses a line.
- The at-rest frame alone tells the whole story.
- Each moment shows exactly the change its caption describes.
- The read-back test in `../simplifying.md` passes: every term is defined before it is
  used, no moment depends on something not yet shown, and someone new to the subject can say what
  causes the outcome and what changes if one input changes.

## 6. Record the voice and run the final check

When the captions are final:

```bash
explainer narrate <dir>    # records each caption, checks it with speech-to-text, aligns words
explainer build <dir>      # rebuilds the file with the voice
explainer check <dir>      # every check, the voice included; it is not done until this passes
```

When a caption fails the speech check, fix the text, not the threshold: add a `pronounce`
entry, rephrase, or give the moment a `say` override. A changed caption needs `narrate` again.

## 7. Deliver

Give the user the path to `dist/<id>.html` and one sentence: open it in a browser and press
Play. Offer `explainer video <dir>` when they want an MP4 to share, and
`explainer build <dir> --fragment` when they want to embed the figure in another page.

## Rules

- Never autoplay and never make sound before the viewer clicks.
- Colours carry meaning: `info` for the subject, `ok` for success, `warn` for caution, `stop` for
  failure, `ink-2` for secondary text. Use tone names, never hex values.
- Respect reduced motion: take motion from `ctx.motion(ms)`, which already returns 1 when the
  viewer prefers less motion.
- One sound cue per moment at most. Sound supports the change; it does not decorate.
- Keep the file self-contained: no web fonts, images or scripts from the network.

## Narrated tutorial deck

1. Group the source into a few concepts, then freeze an English `outline.md` using
   [the deck outline](../../templates/deck-outline-example.md). Start with the whole model,
   then zoom into its parts. Each slide has one claim and one mechanism picture.
2. Write one English narration entry per slide in `narration.json`, following
   [the narration example](../../templates/narration-example.json). Define unfamiliar terms
   before using them. Spell pronunciation in the script without changing displayed identifiers.
3. Record with `explainer deck narrate <deck>`. Reuse valid unchanged clips; a script change
   invalidates that clip. Narration remains English in both page languages.
4. Build authored sections with the packaged deck shell and its shared controls/player.
   Use [the builder brief](../../templates/deck-builder-brief.md) for a delegated build.
   The lead freezes English meaning; the same runtime's configured report builder adds Hebrew
   and assembles the final bilingual HTML. A single author can use the same engine directly.
5. Follow [delivery](../delivery.md): run the checks, inspect the actual picture states,
   test playback and reduced motion, then obtain the requested review.
