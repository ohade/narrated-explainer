# Orchestration and local bindings

The public workflow is `workflows/report-video.js`. It exports `meta` and
`run({args, phase, agent, runtime})`. The host supplies stage callbacks, explicit
model/effort profiles, commands, reference paths and its existing policy tools.
There is no model CLI fallback. The engine and CLI also work without a Workflow tool.
Codex uses native orchestration; this package does not give it Claude's Workflow tool.

`runtime` contains `video_command`, `packet_command`, `reference_dir`, `log` and
`models`. The model profiles are `runner`, `director`, `factchecker`, `qa`,
`worker` and `refuter`; each names the actual model and effort. Only custom scenes
need `delegation.status`, `reserve`, `measure` and `record` command bindings.
Template-only runs do not require a custom-worker admission binding. Missing
required bindings stop before dispatch; no default model or private path is inferred.

The optional `claude-runtime.js` adapter binds the existing Claude Workflow policy
commands. It takes explicit argv arrays, the existing policy-tool path and model
catalog. It preserves status, reservation, transcript measurement and append flags.
It never edits policy or treats a model's success claim as an actual policy receipt.
Keep machine/account values in a local config. Never publish credentials there.

Run `python -m narrated_explainer.installation` to read source/installed resource
paths. `tools/migration/entries.py --help` describes generating the thin local skill
and Workflow discovery entries. Preview them, preserve originals, then apply only
to the chosen local root. A wheel includes the workflow, guides, templates and
migration harness; a public installation needs no private engine directory.

## Stages and gates

1. Collect from a finished report. Index only its intended local evidence and scaffold
   a missing project. Do not query live data or overwrite an existing storyboard.
2. Direct the story in English. Freeze claims, labels, values, sources, reveal words
   and color meanings. Use 1–20 scenes, 1–8 sentences each, at most 75 words each.
3. Blind source check: provide only the sanitized storyboard packet and declared
   source files. Check every sentence, including its meaning. Return one supported
   row and verbatim quote per sentence, plus the unchanged semantic hash. Unsupported
   meaning gets at most one Director correction and one fresh check.
4. Build after fact acceptance. A custom scene gets an immutable lead-owned brief,
   explicit dirty state and allowed paths, exact checks and a plausible wrong case.
   Its worker gets at most 40 turns/20,000 output tokens across at most two correction
   rounds. The actual host policy can stop dispatch sooner; never weaken it.
   Read actual identity and measure the completed transcript, rather than trusting
   estimates. A separate Refuter reads the diff and reruns checks without the worker
   transcript. Record real usage, outcome and review; missing identity, usage or
   recording stops later dispatch. At the cap, record PARTIAL and stop.
5. Whole-project `ready` builds, checks and makes sheets. A worker's
   `ready --scenes sNN` is only a focused check. Require current input/page hashes,
   a fresh browser process/subject receipt, hearing, motion, layout and source gates.
   REPLAYED or FIXTURE checks cannot authorize a LIVE render.
6. Visual QA reads the contact and transitions sheets plus the scene claims. At most
   one geometry correction preserves accepted meaning and requires a fresh build
   and QA. Inspect an individual frame only when a sheet or gate identifies it.
7. Before render, independently require whole-project `check.json` with `scenes:null`,
   current hashes and accepted QA bound to the current HTML and both sheets. Check
   that embedded audio equals the MP3 being muxed. These lead checks remain necessary;
   the engine's render command alone does not prove whole-project/hash-bound QA.
   Require H.264/AAC, 15 fps and its audio/container duration bound; probe/decode the
   actual output. Deliver the observed MP4, HTML and run receipts.

Append `--status-json` to engine commands and wait for the completed command result.
Require `exit_code:0`; a refusal or an unrun command is not completion. A synthetic
input stays FIXTURE even when a fresh process creates a LIVE runtime receipt.

Image generation needs consent for provider, action, target and generic prompt scope.
Keep source identifiers, names, tickets, digits and source data out of the prompt.
One authorized request has no automatic retry/provider switch. Preserve generation
and native text-detector receipts. Migration itself invokes no image provider.

## Recovery and revision

Keep a short task-state line with original task, source/project paths, voice,
constraints, semantic hash, engine identity and current stage. A notification does
not replace that task. Confirm the previous writer released ownership. Report a
stopped Workflow as stopped even when a later CLI recovery succeeds.

When a Workflow tool or command stage is unavailable, run mechanical CLI steps
locally. Preserve blind fact review, custom-scene review, admission and correction
limits. A reservation failure stops worker dispatch. Unexpected paths stop a worker;
its brief must anticipate later fact-check/build receipts and earlier scene outputs.

Geometry-only revision reuses frozen claims, narration, labels, values, sources and
valid cached speech. Change the semantic-stage input/hash and obtain a fresh fact
check when meaning changes. Final acceptance always uses a fresh whole-project run.
Cost savings require a like-for-like measured run; missing usage remains unknown.

The captioned adapter preserves raw responses and intersects only a first nonblank
word that crosses zero with zero. Later invalid intervals still fail. Do not invent
a timing tolerance or rewrite narration to avoid a bad timestamp. A cache key covers
endpoint/request identity, not provider version. Retain raw-response/WAV hashes when
an adjustment matters; ordinary video build receipts do not yet carry that adjustment.

## Language, review and delivery

For decks/reports, freeze English first. The investigator does not translate; the
same runtime's configured builder adds Hebrew and builds the final bilingual HTML.
An unavailable builder leaves an English intermediate and an explicit block.
English intermediates are exempt from bilingual completeness. Videos stay English.

Run the [delivery checks](delivery.md), including actual picture states and reduced
motion. Use the host's review tool when required. Meaning notes return to the English
source, then the builder rebuilds. Local preview/link commands are explicit host
bindings; check their health and do not invent a URL. External publication retains
its own consent gate. No private source, artifact or account binding belongs in a
public example.
