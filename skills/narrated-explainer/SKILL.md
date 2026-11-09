---
name: narrated-explainer
description: Build narrated animated pages, tutorial decks, code-review walkthroughs, and videos of finished reports. Use for an animated explanation, narrated tutorial or presentation, a code walkthrough, or a report video.
---

# Narrated Explainer

Use one public engine with three flavors. A flavor chooses the teaching order and
required checks; page, deck and video are rendering forms. Narration stays throughout.
The engine consumes finished evidence; it does not perform the underlying research or live analysis.

## Select the flavor and form

An explicit flavor wins. Otherwise use this fixed table, based on the request's purpose:

| Request | Flavor | Form and guide |
| --- | --- | --- |
| Explain material as an animation or visual walkthrough | material | [Animated page](references/flavors/material.md) |
| Teach material as a tutorial or presentation | material | [Narrated deck](references/flavors/material.md#narrated-tutorial-deck) |
| Teach a pull request or commit range | code-review | [Narrated code-review deck](references/flavors/code-review.md) |
| Make a video of a finished report | report-video | [Continuous narrated video](references/flavors/report-video.md) |

For code review, explicit “by commit” selects `by-commit`; “whole PR” or “final behavior”
selects `whole-pr`. If neither was named, ask once which order is wanted. Do not infer it
from files on disk or silently choose one. New `review.json` files require an explicit mode;
historical files without one retain `by-commit` for rebuilds.

For example: “animate how a queue works” is a material page; “make a tutorial about a queue”
is a material deck; “teach this PR by commit” is a by-commit review deck; “explain this PR”
needs the one mode question; “make a video of this finished report” is report-video.

Host adapters can call `narrated_explainer.flavors.select_intake` with the resolved purpose
(`material`, `tutorial`, `animation`, `code-review` or `report-video`), optional explicit flavor
and review mode. It implements this fixed table; it does not interpret language or inspect files.
`author_review_mode` validates new authoring; `read_review_mode` preserves legacy rebuilds.

## Teach and build

Read [teaching](references/teaching.md), then [simplifying](references/simplifying.md)
before outlining or storyboard work. Read only the selected flavor guide. State the audience,
one takeaway, sourced claims, resolved form and review mode in the project brief.

Run `explainer doctor` before recording or building. Existing page commands keep their syntax:
`new`, `narrate`, `build`, `check`, `snapshots` and `video`. Other forms use these namespaces:

- `explainer deck narrate|check <directory>`
- `explainer review build|cues|check <directory>`
- `explainer report-video new|facts|lint|build|check|sheet|render|ready <directory>`

Use subcommand `--help` for supported options. Local speech endpoints, paths, accounts and
runtime policy bindings belong in local configuration, not in a copied engine or public example.
No provider generation, publishing or external write follows merely from selecting a flavor.

Follow [delivery](references/delivery.md) before handing off the result. Source tests,
fixture responses and replayed recordings do not prove installed playback or a live recording.
