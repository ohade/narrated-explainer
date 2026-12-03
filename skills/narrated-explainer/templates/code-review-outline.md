# Outline: <review title>, English source

Freeze meaning before scenes and code stops. Use one explicit `review.json.mode`.
Every quoted `Headline en`, `Text en`, `Subtitle en` and `h3 en` is required on the built page.

## Frozen inputs

- Mode: `by-commit` or `whole-pr`
- Repository: `<local project data>`; comparison base `<full SHA>`; head `<full SHA>`
- Target `<full SHA>`; comparison base chosen by `<method>`
- Ordered commits: `<full SHA, one-line purpose>`
- Other commits: `<merge/comment-only SHA and note>`

## Slide order

| Number | Stable ID | Source kind | Commit/ref | File |
| --- | --- | --- | --- | --- |
| `<n>` | `<id>` | `<animation/code>` | `<full SHA>` | `<path>` |

## Shared opening

### Part 1, design meeting: no code panels, one level deeper per slide

### Slide 1: goal, approach, where, status

- Headline en: `<the goal: what the change is trying to do>`
- Text en: `<what>`; Text en: `<how>`; Text en: `<where in the system it acts>`; Text en: `<status: built, missing>`
- Picture: `<what, how and where side by side>`
- Narration: `<spoken English; opens by naming the two parts of the walkthrough>`

### Slides 2-n: the problem, the whole system, then one part per slide

- One whole-system picture: `<actor zones and the information that crosses>`
- Then each part, deeper than the last: `<states, rules, lifecycle, guards>`

### Part 2, pair code review

### Slide 2: frozen source range and code-mark legend

- Text en: `<range, counts, marks, tree and cue controls>`
- Narration: `<spoken English>`

## By-commit branch

Repeat in frozen commit order. Put each commit's animation before its code.

### Commit <full SHA>: <what it adds>

- Animation: `<headline, sourced claim, picture stages, word cues, narration>`
- Code stop: `<stable ID, ref, path, ranges, claim, cues, side cards, narration>`
- Intermediate behavior and later change: `<explicit explanation when applicable>`

## Whole-PR branch

- Final behavior: `<one narrated animation with all word-cued stages>`
- Explicit flow IDs: `<entry, decisions, calls, writes, failure/recovery, tests>`
- Each stop: `<stable ID, pinned-head path/ranges, claim, cues, side cards, narration>`
- Independent paths: `<named sections and links>`
- Historical exceptions: `<explicit label and pinned ref, if any>`

## Shared ending

- Self-check: `<questions about the mechanism>`
- Text en: `<what was checked, exact refs and remaining evidence limits>`
