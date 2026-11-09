# One custom scene — DelegationBrief v1

The director fills every bracket with exact paths, frozen data and executable checks. Store the
lead-owned brief at `<project>/briefs/sNN.md`. A single author may implement the same contract;
delegation uses the host's configured admission, identity, budget and independent-review rules.
This template grants no external-write or provider-generation permission.

## Outcome

Implement `[sNN]`: show `[sourced mechanism]` on `[exact cue words]`. Export `svg()` and
`motion(c)`. Playback, seeking out of order and capture depend only on the requested time.

## Invariant Constraints

- Frozen English sentences: `[verbatim sentences]`.
- Exact labels/values: `[list]`; facts: `[(value, source_file), ...]`.
- Cues: `[sentence index, raw word, spoken SAY form, target]`.
- Color meaning and inference state: `[values and visible/spoken inference labels]`.
- At least 50% scene movement, camera excluded; still stretches at most 4 seconds.
  No actual change before the first sentence. Preserve the engine's existing gates.
- Unique prefixed IDs, no unknown tracks; crisp labels at least 22 rendered units at tightest zoom.
- No invented facts, hidden layout fixes, pilot-specific success path, external generation or installs.

## Owned Scope

- Allowed: `[absolute project]/scene_modules/[sNN].py`, `[absolute project]/tests/test_[sNN].py`.
- Context-only: storyboard, facts, frozen sources, engine and this brief.
- Dirty baseline: `[exact paths, or none]`.
- Expected pipeline outputs after dispatch: `[exact factcheck/receipt/earlier scene paths]`, read-only.
  Any other unexpected path stops the worker. One writer per file.
- No hooks, settings, enforcement, markers, caches or release writes.

## Non-Goals

No source analysis, SQL/live queries, narration rewrite, template refactor, commits, publishing,
dependency upgrade, unrelated cleanup, user messages or further workers.

## Verification

Replace each row with literal commands, working directory and Runner (`worker` or `lead`).
The first row is the focused assertion check against unfixed behavior. Record assertion RED,
then rerun the same command with the same whole test-file SHA-256 after editing. Import/name/
syntax failures do not count. Never relax the check to reach green.

| Command | Working directory | Expected | Runner |
| --- | --- | --- | --- |
| `[focused test command]` | `[project]` | RED exit 1 on `[naive-wrong behavior assertion]`, then unchanged GREEN exit 0 | worker |
| `explainer report-video lint [project] --status-json` | `[project]` | completed command, exit_code 0 | worker |
| `explainer report-video ready [project] --scenes [sNN] --status-json` | `[project]` | current required gates pass for this scene | worker |

Every numeric/flag/gate invariant above needs a focused assertion. Later custom modules may
not exist yet; whole-project ready runs after all scenes exist. Offline audio is not live hearing
proof. A denied, missing or unrun required check means PARTIAL/BLOCKED with the exact gap.

## Checkpoint File

`[absolute project]/[sNN].checkpoint.md`, at most 60 lines: state, decisions, changed paths,
exact checks/exits, same-SHA fail/pass proof, rejected approaches and remaining risks.

## Worker Budget

Default total per scene, including the initial run and at most two correction rounds:
40 turns and 20,000 output tokens. The host may impose a stricter configured policy. State the
remaining allowance on each dispatch; no reset after pause, fresh child or login interruption.
At a cap preserve work and return PARTIAL. Measure the actual transcript through the configured
runtime telemetry before another dispatch; estimated counts are not proof. Missing identity or
usage stops further dispatch. The lead does not raise an ended cap by message.

## Milestones and gates

Return an early artifact/checkpoint. Unexpected scope, dirty files, missing telemetry or an unrun
invariant blocks completion. A blind Refuter sees the brief, diff and exact checks, never the
worker's transcript. The lead reruns required commands and owns acceptance.

## Tripwires

Deterministic time ordering and local privacy are acknowledged. No auth, secrets, money,
production migration, destructive operation or external write is authorized. Unexpected boundary
contact stops the worker; return a candidate to the lead without changing enforcement.

## Definition of Done

All frozen invariants/checks pass; scope stayed within the assigned files; checkpoint and actual
model/effort identity exist. Apply the host's coding standards and current-change self-check.
Return `SidekickResult v1`: status, checkpoint, changed files, commands/exits, unchanged-SHA
red/green, conflicts, risks, actual transcript, measured/unknown usage and one next action.
COMPLETE with an unrun required check is invalid. Do not label fixtures as LIVE.
