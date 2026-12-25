---
name: capture
description: >
  Adaptive-depth session recap and low-friction checkpoint capture for
  report-ready Tracework memory. Use this skill for "/tracework:capture" or when
  the user signals end of a work session, such as "收工", "今天到这", "done",
  "wrap up", "that's it for today", "好了", or "先这样". Also trigger on
  explicit checkpoint, goal, or logging requests like "记录变更", "log changes",
  "记一下今天做了什么", "记一下当前进展", "checkpoint", "这周目标是...", or
  "/tracework:capture goal". The skill dynamically routes the session to lite,
  standard, or deep capture depth; explicit "/tracework:capture lite|standard|deep"
  wording overrides that route. Use day mode for "/tracework:capture day",
  "扫描今天的会话", "补录今天", or "capture today". Also use for explicit
  correction of a stored fact ("原记录记错了", "更正这条记录"). Do NOT trigger
  when the user is simply saying goodbye or switching topics.
---

# Adaptive-Depth Session Recap

Capture session-end or checkpoint signals into Tracework raw entries. Preserve
the lightest durable work signal that improves Daily, Weekly, and Monthly and
supports evidence drill-down when needed.

Tracework is reporting-first: Daily, Weekly, and Monthly deliver value without
a fresh capture; Capture strengthens their evidence boundary and preserves the
facts behind their conclusions.

## Progressive References

Read only the references required for the active path:

- **Hot path (read before drafting entries):**
  - `references/capture-entry-writing.md`: continuity, archetypes, session-level
    fact selection, three-check quality gate, core raw entry shape, reporting
    metadata, and Fruit Check.
- **Cold path (read ONLY when triggered):**
  - `references/capture-artifacts.md`: read ONLY when `capture_depth` is `deep`
    or when the session created or materially changed a durable artifact
    (`DESIGN.md`, `PLAN.md`, `AGENTS.md`, contracts, etc.).
  - `references/capture-operations.md`: read ONLY when no vault is configured
    (zero-config Markdown fallback), when `prepare-capture`/`commit-capture`
    fails or times out (>10s), when verbose recap is requested, or for low-level
    subcommands / Stop hook troubleshooting. **Do NOT read this file on a normal
    successful vault capture.**
  - `references/capture-corrections.md`: explicit correction of a stored fact only.
  - `references/capture-day.md`: day mode (`/tracework:capture day`), multi-day
    `--start/--end` recovery, or targeted evidence recovery only.
- Live schema & enums (only when uncertain): `python <this-skill>/scripts/tracework_raw.py schema`.

## Depth Routing

Choose one session-level `capture_depth` without asking the user. Respect explicit overrides first:
- `lite`: "简单记一下", "brief", "quick capture", `/tracework:capture lite`
- `standard`: `/tracework:capture standard`, ordinary explicit capture
- `deep`: "深入记录", "记住这个决策", "记录这个取舍", "deep", `/tracework:capture deep`

Otherwise route dynamically from evidence (choose the lightest depth that preserves the reusable signal; for mixed signals pick the highest justified depth):

| Depth | Use when | Entries | Expected fields |
|---|---|---|---|
| `lite` | Routine progress, small fix, docs/tests/config cleanup, low-risk completion without durable decision evidence | 1 | Core fields + obvious `archetype`/`status`/`reporting`; visible `evidence_refs` only; skip artifact dossiers |
| `standard` | Normal build, repair, investigation, or decision with clear goal, impact, risk, or evidence boundary | 1-3 | Core + `archetype`, `status`, `motivation`, `impact`, `reporting`, risks, open questions, work stream hints |
| `deep` | Architecture/product/schema/prompt contract decision, rejected alternatives, durable artifact dossier, major root-cause repair, recurring risk | 1-5 | Decisive trade-offs, `decision_threads`, `lifecycle_transition`, `abandoned_alternatives`/`root_cause`, typed `source_refs`, and `artifact_context`/dossiers when material |

- **Checkpoint mode**: usually `lite` or `standard` (`deep` only for durable decisions/contracts/major risks); prefer `status: "ongoing"` unless capturing a completed phase, resolved repair, or chosen decision.
- **Depth controls what to explain.** For lite, identify the object, change and result. For standard, explain the problem, relevant behavior, reason and limits. For deep, reconstruct material differences between approaches and what evidence changed the decision. Apply only what the session supports.

## Zero-Config Mode

- **With a vault**: commit via `commit-capture` and keep output quiet by default.
- **Without a vault** (`prepare-capture` returns `"vault": null`): read `references/capture-operations.md` and return the structured Markdown fallback recap in the conversation with the one-line setup hint. Do not write files or create directories, and do not interrogate the user for optional fields.

## Workflow

1. **Route mode and depth (inline).**
   - Stored-fact mistake -> follow `references/capture-corrections.md`.
   - Day / period / targeted recovery -> follow `references/capture-day.md`.
   - Checkpoint ("checkpoint", "记一下当前进展", `/tracework:capture checkpoint`) or goal ("这周目标/主线是...", `/tracework:capture goal`) or default session-end -> choose `capture_depth` from `## Depth Routing` above.

2. **Preflight read + entry-writing rules (run in parallel).**
   - Run `python <this-skill>/scripts/tracework_raw.py prepare-capture --cwd "$PWD"` and read `references/capture-entry-writing.md` in the same turn. When capturing outside a repo (e.g., planning in a vault or general chat) and the user names a target project, pass `--slug <project-slug>` to both `prepare-capture` and `commit-capture` so Tracework resolves `reporting_group` and 28-day continuity from `raw/projects.json` without attaching an unrelated repo snapshot (for a new repo-less planning project, register once via `register-project --no-path --slug <slug> --reporting-group <group>`).
   - `prepare-capture` returns resolved config, `vault`, `project_slug`, confirmed `reporting_group`, Git `repository_snapshot`, 28-day `active_work_streams`, `open_states`, and `active_commitments`.
   - If `vault` is `null` or `prepare-capture` fails/times out (>10s), read `references/capture-operations.md` and emit the Markdown fallback recap.

3. **Extract signals & build payload.**
   - Follow `references/capture-entry-writing.md`: choose primary `archetype`, reconstruct the change from session evidence before filling fields, reuse matching `active_work_streams` verbatim, attach `repository_snapshot` to code-backed entries, and bind any resolved `open_states` subject ID in `lifecycle_transition`.
   - Group related work into 1-3 entries (at most 5 for broad sessions). Add `"commitments"` items when the user stated a weekly/period goal.
   - Read `references/capture-artifacts.md` ONLY if `capture_depth` is `deep` or a durable artifact materially changed; omit `artifact_context` and `"artifacts"` otherwise.
   - For deep sessions, execute the read-only draft check in `references/capture-entry-writing.md` on the complete candidate before preview or commit.
   - Resolve later corrections against the original claims first, preserving differences between stages. Before writing prose, assign each distinct claim and its direct evidence once across the set. Apply the selection, length and final checks in `references/capture-entry-writing.md` before returning a preview or building the final payload. Leave report-local `O#`, `W#`, `D#`, `E#` labels unassigned.

4. **Atomic commit & quiet receipt.**
   - Write the temp payload via the Write tool (never bash heredoc/redirect) containing `{"entries": [...], "artifacts": [...], "commitments": [...]}` (omit empty keys or pass `[]`). Inside a configured project repo use `{project}/.tracework/tmp-capture.json`; when capturing outside a repo with `--slug <slug>` (so you never write under `~/` or an unrelated repo's `.tracework/`), use `{vault}/.tracework-tmp-capture-{slug}.json`.
   - Run `python <this-skill>/scripts/tracework_raw.py commit-capture --payload <temp-payload-path> --cwd "$PWD"` (add `--slug <project-slug>` when targeting an external or repo-less project; pass `--mode checkpoint` for checkpoints).
   - `commit-capture` validates and commits all surfaces, auto-registers the project, deletes the temp file, and returns `formatted_receipt`.
   - Output `formatted_receipt` directly, appending `: {one short factual routing reason}` to the `depth=...` line (e.g. `depth=standard: captured outcome, risk, and evidence boundary`). Do NOT read `references/capture-operations.md` unless `commit-capture` fails/times out or the user explicitly asked for verbose output ("verbose", "show recap", "展开总结").

## Output Policy

- **Vault mode (default)**: return `formatted_receipt` (~6 lines or fewer, with the short factual routing reason on line 2). Omit zero counts (already handled by `commit-capture`). Do not dump transcript bodies or long recaps unless verbose output is requested.
- **Day mode**: return one aggregate scan receipt (see `references/capture-day.md`). Never echo transcript bodies or paths.
- **Zero-config mode**: always verbose (Markdown recap + one-line setup hint from `references/capture-operations.md`); no short vault receipt needed.

## Quality Gate

Before finalizing the session, verify:
- The entries together explain the work and pass the three checks in `capture-entry-writing.md`.
- `capture_depth` is no heavier than the signal deserves; `status` bounds the claim (`done`, `ongoing`, `risk`, `decision`).
- `reporting.outcome_candidate.kind` (when present) avoids overstating evidence; git/files/docs/logs are treated as evidence, not outcomes.
- Daily, Weekly, and Monthly can recover state change and next gate from factual fields without pre-written prose.
- Every visible commit `source_refs` item includes absolute repository root in `path` when known; `repository_snapshot` uses full committed `HEAD` object id and never implies uncommitted work is included.
- `artifact_context`/dossiers appear only when material; any `source_required` artifact lacking a durable locator triggers the preservation warning.
- Checkpoint entries record durable stage signals, not command-by-command logs.

## Anti-Patterns

- Do not fabricate fields to satisfy the schema or ask confirmation questions just to enrich optional fields.
- Do not preserve process noise or split one coherent feature across many entries.
- Do not roam or inspect host transcript directories directly from the model; day mode discovers local session metadata strictly through the bundled read-only helper (`<this-skill>/scripts/tracework_sessions.py`) and reads transcript bodies only after scope classification and user confirmation pass.
- Do not write new entries with `source: "arch-doc"`; that source is legacy-only.
- Do not generate formal Stage/Pipeline architecture documents from this skill.
