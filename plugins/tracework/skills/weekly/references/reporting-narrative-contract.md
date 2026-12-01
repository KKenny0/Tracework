# Reporting Narrative Contract

Daily, Weekly and Monthly explain evidence-backed progress and remaining gates.
Reports are human-facing judgments, not substitutes for raw records.

## Scope Before Selection

Read scoped facts through the shared entry:

```bash
python <this-skill>/scripts/tracework_raw.py read-report --cwd <project-root> \
  --report <daily|weekly|monthly> --start YYYY-MM-DD --end YYYY-MM-DD
```

Pass `--scope <group-or-all>` only for explicit user choice, repeat
`--project-slug` to narrow projects, and pass `--as-of` only for an explicit
knowledge cutoff. Filters only narrow scope. Use returned `scope`,
`scope_source`, `reason`, `groups` and failures; do not reconstruct selection or
read excluded projects through another path.

Scope precedence: explicit user choice → `profile.default_reporting_group` →
current project's group → implicit-local (current project only, conversation
only, no file writes). Project config overrides global settings. An explicitly
named `local` group remains an exact group.

The reader selects from registry metadata, raw filenames, and the current
project; only Daily applies `daily_note.repos`. Project config group overrides
registry group; missing classification is `unassigned`. Exact-group reports
exclude unassigned and other groups. `all` keeps groups separate (including
unassigned); never rank or write a common judgment across them. Duplicate
ownership or unreadable metadata stops the affected project's reads and counts
excluded/ambiguous projects without exposing names, paths or refs. Only selected
projects in `groups` may supply Git, conversation or editorial material.

## Effective Facts, Failures and Output

Each selected project carries a `view` from `tracework_state.py` (effective
entries, period-end states, correction history, diagnostics) plus optional
`commitments`. Corrections apply before period selection. Accepted risks,
conflicts and unassociated old questions stay visible; raw totals and historical
questions are not current state. A null view means no vault (continue from
scoped conversation and Git); an empty view is valid absence of records.

- `status=partial`: incomplete coverage; return a conversation draft from
  surviving projects, disclose failures, and make no whole-scope conclusion.
- `write_policy=explicit_save_only`: save only on an explicit request to save
  this incomplete draft; respect existing-file protections.
- `conversation_only` (no vault, local or blocked metadata): write nothing.
- `status=blocked`: read no raw and explain the metadata problem; never bypass
  errors with direct raw or Git fallback for a failed project.

Reading reports never captures, registers projects, edits raw or advances scan
watermarks. When `session_scan.enabled` is true and `read-report` returns
non-empty `unscanned_sessions`, notify the user *before* finalizing a thin or
`limited` Daily/Weekly report (e.g., `"检测到本周期有 N 个未收口会话，可先批量补录证据"`).
After explicit selection, recover a single project/date with `--project-root` or
list a period via `tracework_sessions.py list-period --start YYYY-MM-DD --end YYYY-MM-DD --scope <resolved-scope>`.

## Current Conversation Evidence

Admit visible conversation facts only when project, reporting group (or local
lane), and work date fall within the resolved scope and period; never infer work
date from message time. Use temporary conversation facts alongside raw before
ranking and Git fallback without capturing, registering, or updating watermarks.

Deduplicate by exact entry ref, repo+commit, or message ref first; otherwise
merge only the same state change in the same project and period while retaining
distinct gates and conflicts. Repeated assistant claims count as one source. Use
actual refs or state "current visible conversation". A clear recorded decision
supports decision closure without a commit; self-reported completion is
`recorded`, while visible test/tool output verifies only the check it
demonstrates. Keep raw/conversation disagreements visible as `limited`. Apply
audience partition to both body and evidence appendix.

## Shared Narrative Spine

Every headline narrative explains:

1. **Starting situation**: period-start goal, constraint, risk, or uncertainty.
2. **Decisive movement**: action, choice, experiment, or repair that changed it.
3. **End state**: what is observably different now.
4. **Management meaning**: why the change matters to the intended reader.
5. **Closure boundary**: what is closed, what remains open, and the next gate.

Commits, files, line counts, tokens, and active days are coverage metadata, not
narrative importance.

## Clear Expression

Apply these ASD-STE100-inspired clarity rules to human-facing Daily, Weekly and
Monthly prose (preserving report language and format):

- **Consistent names and referents.** Use one name per project, feature or
  issue; name the object whenever a pronoun could be ambiguous.
- **Conditions beside claims.** Attach prerequisites, scope, exceptions and
  sample limits directly to the claim they qualify. Embed verification boundaries
  as concrete technical facts inside the sentence (e.g., `"已在 22 个真实样本完成字节级回验，待生产流量灰测"`)
  rather than appending repetitive boilerplate disclaimers (e.g., `"（仅本地验证，生产未验证，收口条件未记录）"`).
- **Status and certainty.** Distinguish advice, proposals, decisions, started
  work, implementation, and verified effects; state expected benefits as
  expectations.
- **Concise concrete changes.** Explain problem, action and observable delta
  without empty buzzwords ("推进", "闭环", "赋能") or fixed word/item counts. State
  evidence gaps instead of inventing causes, benefits or next steps.

## Closure Types, Selection and Coverage

Closure types: `delivery` (usable state exists), `decision` (direction chosen
and alternatives bounded), `risk` (root cause or boundary known), and `learning`
(evidence narrowed the path). For each reporting group, write one period
judgment, use only as many headlines as evidence supports (ranked by end-state
significance, management relevance, evidence strength, and planning impact), put
remaining meaningful streams in portfolio/other-activity, and keep risks and
open decisions visible.

## Truth Layers and Evidence Boundary

Keep five truth layers distinct in wording:

- `recorded intent`: stated goal, rationale, or decision in raw/conversation.
- `implemented structure`: committed code delta or qualified `repository_snapshot` (does not prove behavior or effect).
- `tested behavior`: behavior exercised by specific tests or harnesses.
- `observed effect`: measured outcome in eval or production data within its sample.
- `target design`: planned architecture/contract from a design doc or `artifact_context` (mark unimplemented when not yet built).

Evidence grades:

- `verified`: recorded claim plus direct independent proof of its wording.
- `recorded`: clear raw or admitted conversation record without independent proof.
- `limited`: fallback, inference, conflict, or semantically incomplete input.

Keep main prose readable without report-local IDs; place `O#`, `W#`, `D#`, `E#`
in a compact evidence appendix when drill-down helps.

## Audience Safety

- `work`: no personal or unassigned titles, summaries, paths, commits, artifacts or refs.
- `personal`: no work material unless a combined private view is explicitly requested.
- `all`: private by default with visibly separate group sections.
- Ambiguous scope with mixed groups prefers the configured default or separate
  group sections; never pull an unassigned project into a scoped report.
