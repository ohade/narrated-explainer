# DelegationBrief v1 — narrated deck

Fill every placeholder in `<deck>/brief.md`. This template supports the named narrated-deck
delivery gate; it does not grant publishing, provider or external-write consent.

## Outcome

Build `<deck>/deck.html` from the frozen English outline and existing English narration.
One slide fills the viewport; the all-slides view retains every slide in outline order.

## Invariant Constraints

- Preserve every frozen claim, identifier, number, date and conclusion. Return meaning fixes to
  the lead before translation. The same runtime's configured builder owns Hebrew and final HTML.
- One full-sentence claim and one mechanism picture per slide. Follow the outline's separation,
  motion and control contracts. Implement every prescribed travel, replacement, sequence and
  persistent final state; a generic pulse is insufficient.
- Use the installed public deck shell/resources. Keep the language switch, offline CSP and
  packaged token/base/storyboard CSS. Add no personal-path reads or private engine dependency.
- Text is visible immediately. No sound or motion on load. Emit `begin="indefinite"` in SVG
  timing elements before parsing; the guarded controller starts them after interaction.
- With reduced motion, retain the meaningful semantic state without travel/fades. Narration
  remains available. Test this behavior, not merely the presence of a media-query string.
- Use inline SVG, meaningful kit colors and explicit shape fills. Label contrast annotations
  match the actual fill. Keep labels at least 15 rendered pixels; widen or split before shrinking.
- Complete English/Hebrew pairs for prose, controls, chapters, quiz questions/answers and status.
  English default, Hebrew RTL, shared English SVG labels. Technical terms retain matching isolated
  wrappers; explanatory grammar stays translated and long tokens wrap. One summary per disclosure.
- Embed existing `audio/slide-N.mp3` bytes as data URIs. `narration.json` is frozen English in both
  languages. The first clip needs Start with narration; after opt-in, navigation stops/rewinds the
  old clip and plays the selected one. Replay restarts the selected motion and clip. All-slides
  view does not autoplay. Narration-off prevents new clip playback.

## Owned Scope

- Allowed: `<absolute deck>/deck.html`, `<absolute deck>/CHECKPOINT-report-builder.md`.
- Read-only: frozen outline, narration, clips, this brief and packaged templates/resources.
- Dirty baseline: `<exact paths or none>`. One writer per file; preserve all other work.

## Non-Goals

No English meaning edits, shared engine/checker/style changes, installs, commits, publishing,
external generation or further workers. Return a broken shared component to the lead.

## Verification

Fill literal commands and a Runner (`worker` or `lead`) for each row. Use the installed public
checks' selected bilingual/design profile and exact command syntax. Every required result must run.

| Command | Directory | Expected | Runner |
| --- | --- | --- | --- |
| `<bilingual verifier command> deck.html` | `<deck>` | exit 0, complete pairs | worker |
| `<design verifier command> deck.html` | `<deck>` | exit 0 | worker |
| `explainer deck check <deck>` | `<deck>` | exit 0, frozen content and clip coverage | worker |
| `<browser checker command>` | `<deck>` | no network, correct count/order, word-cued states and playback | lead |
| `<reduced-motion checker command>` | `<deck>` | meaningful stationary states; narration works; normal Replay restored | lead |

Inspect every distinct state, long labels and one slide in each language. Tests do not prove full
translation meaning or visual quality; name those review gaps. A denied required check blocks
COMPLETE. Never weaken a verifier or claim a grep is playback proof.

## Checkpoint File

`<absolute deck>/CHECKPOINT-report-builder.md`, at most 60 lines: state, decisions, files,
actual check commands/exits, evidence class, failed checks and one next action.

## Worker Budget

`<numeric turn cap>` turns and `<numeric output cap>` output tokens including all resumptions.
Return PARTIAL at a cap; do not reset it after a pause or raise it by message. The lead measures
actual transcript use and model/effort identity through the configured host adapter.

## Tripwires

Local artifact privacy, translated meaning and deterministic playback. No auth, money, production
migration, destructive operation or external write. Unexpected boundary contact stops the worker.

## Definition of Done

Required checks passed, all slides and prescribed states are present, scope is preserved, and the
checkpoint exists. Return SidekickResult v1 with changed paths, actual exits, meaning-change requests,
risks, identity and measured/unknown budget use. The lead owns final review and delivery.
