# Capture Day

Use day mode to recover report-ready facts from local agent sessions (and
uncovered Git activity across registered projects) after the user explicitly
asks to scan a date or date range.

## Command Contract

```text
/tracework:capture day
/tracework:capture day 2026-07-10
/tracework:capture day 2026-07-10 work
/tracework:capture day 2026-07-10 all
/tracework:capture day --start 2026-07-06 --end 2026-07-10 work
```

- Date defaults to the local calendar date.
- Resolve scope with `tracework_raw.py resolve-scope`: explicit user choice,
  then `profile.default_reporting_group`, then the current project's assigned
  group. If unresolved, explain the missing group and stop without reading
  transcripts.
- Accept an exact reporting-group name or private `all`.
- `session_scan.enabled` must be `true`; otherwise explain how to opt in and do
  not inspect host transcript directories directly.

## Safety Order

Scope classification and user confirmation must happen before reading any
transcript body. The bundled Python helper (`tracework_sessions.py`) resolves
each session's observed `cwd_history` against the nearest project
`.tracework/config.yaml` and `{vault}/raw/projects.json` (deeper root wins;
local config wins on equal root) locally without printing message bodies or
transcript paths:

- Exact scope includes only projects in that group; out-of-scope (`personal`)
  project names, titles, and paths are withheld before output.
- `all` lists assigned projects in separate `reporting_group` lanes.
- Unassigned sessions and sessions spanning more than one project root or
  reporting group (`ambiguous_project_or_group`) are skipped, including in `all`.
- Never recover excluded personal content into a work report, source ref, or
  receipt. If normalized content clearly crosses into another project or
  reporting group, skip that material rather than writing it under the indexed
  project.

## Orchestrator Preflight (Main Session)

Run preflight in the main session without reading any transcript content:

1. Resolve scope:

```bash
python <this-skill>/scripts/tracework_raw.py resolve-scope \
  --cwd <project-root> --purpose session
```

Add `--scope <group-or-all>` only for an explicit user choice. If `scope` is
null, stop without calling `list-day` or `collect-session`.

2. Discover metadata-only candidates and uncovered Git radar (pass the returned
   scope explicitly; default `--source auto` merges Stop-hook manifests in
   `~/.tracework/session-index/` with built-in read-only host metadata discovery
   for Claude Code and Codex):

```bash
python <this-skill>/scripts/tracework_sessions.py list-day \
  --cwd <project-root> \
  --date YYYY-MM-DD \
  --scope <resolved-scope>
```

For multi-day period recovery (`--start`/`--end`, or when Daily/Weekly surfaces
`unscanned_sessions`):

```bash
python <this-skill>/scripts/tracework_sessions.py list-period \
  --cwd <project-root> \
  --start YYYY-MM-DD --end YYYY-MM-DD --scope <resolved-scope>
```

`list-day` / `list-period` is strictly read-only and returns `sessions[]`
(with `source`, `status: new|incremental|covered`, `turn_count`, `first_ts`,
`last_ts`, optional metadata `title`), `skipped[]`, `git_radar[]` (registered
in-scope projects with commits on the date but no raw entries or sessions), and
`scanned_runtimes[]`. Never expose transcript paths or scan host directories
directly via shell/Glob.

3. Filter actionable candidates (`sessions[]` where `status` is `new` or
   `incremental`, plus `git_radar[]` items). If 0 actionable candidates exist,
   emit the aggregate receipt directly (including `scanned_runtimes` and skip
   counts) without asking for confirmation.

## User Confirmation Gate

When 1 or more actionable candidates exist, **pause and show a compact numbered
checklist grouped by `reporting_group` -> `project_slug` BEFORE reading any
transcript body**:

- For each session candidate show: `#N`, `project_slug`, `runtime`, local time
  range (`HH:MM–HH:MM`), `turn_count`, status (`新增`/`有增量`), and optional
  metadata `title` (when present).
- For each `git_radar` item show: `#N`, `project_slug`, `git-radar`,
  `commit_count`, and brief commit subjects (flagged as uncovered commits,
  potentially from an Agent outside `scanned_runtimes`).
- Below the list, show one compact line for skipped/covered counts and
  `scanned_runtimes` (never echoing out-of-scope project names or titles).
- Ask the user which numbers to analyze (e.g. `全选` / `1,3` / `只看 work` / `取消`;
  for `git-radar` items, optionally allow a short one-line rationale).

Skip this confirmation pause ONLY when:
1. The user already explicitly pre-approved all candidates in the same request
   (e.g. `全部直接分析`, `--yes`, or an automated non-interactive run), OR
2. Running Targeted Evidence Recovery where the user already selected one
   specific project and date from a report.

Proceed ONLY with the user-confirmed subset. Never call `collect-session` or
`mark-scanned` on unselected items. Group confirmed items by canonical
`project_root` before dispatch.

## Per-Project Subagent Dispatch

When 1 or more confirmed projects remain and the host exposes a subagent tool,
dispatch **1 fresh, isolated subagent per `project_root`** (do NOT call
`collect-session` in the main session):

- **Isolation**: start each worker with NO parent conversation history so raw
  64 KB transcript chunks never accumulate in or pollute the main session.
- **Concurrency cap**: dispatch in batches of at most **4 concurrent project
  workers** to avoid host concurrency limits or API rate limits.
- **Host-adaptive model hint**: when the host's subagent tool supports per-call
  model selection, request a balanced cost-efficient tier (for example, a
  mid-tier coding model when the main session runs a flagship reasoning model;
  avoid unverified nano/tiny tiers until verified against
  `benchmarks/capture-entry-quality.md`). When the host does not expose model
  selection, still spawn the isolated subagent on the default model—per-project
  isolation alone removes quadratic multi-project context growth.
- **Strict lane isolation**: never pass `all` as a worker's scope. Pass each
  worker ONLY its own single project's confirmed `reporting_group` (e.g. `work`
  or `personal`) so the worker physically cannot read another group's sessions
  or vault history.

Every worker prompt MUST include:

1. Resolved absolute `<skill-root>` path (so the worker can read
   `<skill-root>/references/capture-entry-writing.md` and run bundled scripts
   under `<skill-root>/scripts/` without guessing paths).
2. Canonical `project_root`, `project_slug`, `reporting_group` (exact group,
   never `all`), and resolved `vault` path (for clean temp payloads if the
   project repo has no `.tracework/`).
3. Ascending chronological list of confirmed `(date, runtime, session_id)`
   session targets AND confirmed `git_radar` items (`date`, `commits`, optional
   user-supplied rationale) for that project (for `list-period`, expand
   `unscanned_dates` in ascending order).
4. The Project Worker Contract and strict return format below.

## Project Worker Contract

Each project worker handles strictly ONE project and MUST NOT spawn nested
subagents:

1. Read `<skill-root>/references/capture-entry-writing.md` first (read
   `<skill-root>/references/capture-artifacts.md` only if an entry routes to
   `deep` or materially changes a durable artifact).
   - **Worker depth routing rule** (isolated workers start without `SKILL.md`):
     - `lite` (1 entry): routine progress, small fix, docs/tests/config cleanup, or `git_radar` commit-only backfill.
     - `standard` (1-3 entries): normal build, repair, investigation, or decision with clear goal, cause/impact, risk, or boundary.
     - `deep` (1-5 entries): architecture/product/schema/contract decision, rejected alternatives, major root cause, or durable artifact context.
2. Process assigned target dates in **ascending chronological order** (oldest
   date first so later dates inherit newly written `work_stream` names). For
   each target date `YYYY-MM-DD`:
   a. **28-day project context lookup** (using the project's confirmed
      `reporting_group`, never global `default_reporting_group`):
      ```bash
      python <skill-root>/scripts/tracework_raw.py read-report \
        --cwd <project-root> --report weekly \
        --start <target-minus-27-days> --end <target-date> \
        --project-slug <project-slug> --scope <exact-reporting-group>
      ```
      Use only this project's `view.entries` under `groups` to reuse
      `work_stream` names verbatim and expand project terms. Historical reads
      never widen scope or advance watermarks.
   b. **Collect bounded chunks** sequentially for each session on that date,
      ALWAYS passing `--project-root <project-root>` and `--scope <exact-reporting-group>`:
      ```bash
      python <skill-root>/scripts/tracework_sessions.py collect-session \
        --date YYYY-MM-DD \
        --scope <exact-reporting-group> \
        --project-root <project-root> \
        --cwd <project-root> \
        --runtime <runtime> \
        --session-id <id> \
        --chunk 1
      ```
      Read `chunk_count` and request later chunks one at a time. Never request
      every session or every chunk in one shell call. The helper returns only
      scoped user text and the last assistant text in each assistant run
      (at most 64 KB per chunk, excluding tool results and subagents). Treat
      `missing_transcript`, `unreadable_transcript`, and empty material as
      evidence gaps; never guess from filenames or manifest metadata.
   c. **Synthesize entries** after reading all chunks for that project and date:
      - Produce normally 1-3 entries per project-date (at most 5 for an
        unusually broad day).
      - Pass all three checks in `capture-entry-writing.md` (standalone reading,
        source fidelity, copy-paste specificity) plus Fruit Check and depth rules.
      - Default transcript claims to `evidence_boundary: recorded`; strengthen
        only when direct repository evidence supports the exact claim. Never
        backfill historical Capture Day entries with today's `HEAD`.
      - Set each entry's `timestamp` from its latest contributing normalized
        message on that date (including timezone), and attach all contributing
        conversation refs:
        ```json
        {
          "type": "conversation",
          "ref": "session:<runtime>:<session-id>",
          "timestamp": "<captured_through timestamp>",
          "note": "Recovered by Capture Day."
        }
        ```
        Do not store transcript paths or copy transcript bodies into the vault.
   d. **Write entries**: write `{project-root}/.tracework/tmp-capture-day-YYYY-MM-DD.json`
      (or `{vault}/.tracework-tmp-{slug}-YYYY-MM-DD.json` for registry-only repos
      without `.tracework/` so no stray `.tracework/` folder is created inside
      the repo) via the Write tool, then run:
      ```bash
      python <skill-root>/scripts/tracework_raw.py append-entry \
        --entry <temp-payload-path> \
        --cwd <project-root> \
        --slug <project-slug> \
        --date YYYY-MM-DD
      ```
      Delete the temp file only after `append-entry` succeeds; keep it on error
      for debugging.
   e. **Advance watermarks**: ONLY after reviewing all chunks for a session on
      that date AND confirming `append-entry` succeeded (or confirming no
      durable signal across all chunks), run:
      ```bash
      python <skill-root>/scripts/tracework_sessions.py mark-scanned \
        --runtime <runtime> \
        --session-id <id> \
        --date YYYY-MM-DD \
        --through <captured_through>
      ```
      If review or `append-entry` fails, do NOT call `mark-scanned` so a later
      run can retry cleanly. (`mark-scanned` lazily creates a metadata-only
      manifest for host-discovered sessions when needed.)
   f. **Confirmed `git_radar` items (when selected by user)**: inspect only the
      confirmed date's commits in `<project-root>`, synthesize a concise
      `lite` entry with `evidence_boundary: "limited"` (or `recorded` only for
      user-supplied rationale) and typed `commit` `source_refs` including
      absolute `path`, then write via `append-entry --date YYYY-MM-DD` (no
      `mark-scanned` call needed). Never inflate commits into unverified outcomes.

3. **Strict worker return format**: return ONLY a compact structured operational
   summary to the orchestrator:
   ```json
   {
     "project_slug": "<slug>",
     "reporting_group": "<exact-group>",
     "dates_processed": ["YYYY-MM-DD"],
     "sessions_scanned": 2,
     "git_radar_processed": 0,
     "entries_written": 2,
     "skipped": [{"session_id": "<id>", "reason": "no_new_messages"}],
     "failed": [{"date": "YYYY-MM-DD", "target": "<session_id or git_radar>", "reason": "<short error>"}]
   }
   ```
   NEVER echo transcript excerpts, user prompts, assistant replies, or
   transcript paths in the worker response.

## Inline Fallback

If the host has no subagent tool, policy blocks subagent dispatch, dispatch
fails, or the user explicitly requests inline execution, run the exact same
per-project chronological loop (Steps 1-2 of the Project Worker Contract)
sequentially in the main session.

## Receipt

Merge all worker summaries with `skipped[]` from `list-day`/`list-period` and
return only aggregate operational facts, plus one short forward line when any
entries were written:

```text
扫描 7 个 session -> 写入 4 个项目、6 条记录
跳过：1 个已覆盖 · 1 个未分组 · 1 个格式不支持
scope=work · date=2026-07-10 · sources=claude,codex,git-radar
→ 已补入本周证据；需要时运行 /tracework:weekly 或「写周报」
```

- Always include `sources=<scanned_runtimes>` (plus `git-radar` when checked)
  so agents outside built-in discovery remain honestly visible.
- When any project worker fails or returns items in `failed[]`, append one
  honest failure line without hiding partial failure:
  ```text
  失败：1 个项目（{slug}：{short_reason}），未推进水位，可重试
  ```
- If nothing was written, omit the forward line and keep skip/failure reasons
  clear.
- Never echo prompts, assistant replies, transcript paths, or personal project
  names excluded by scope.

## Targeted Evidence Recovery

When Daily or Weekly proposes recovery for one project and date, wait for the
user to select that action. Pass `--project-root <authorized-root>` and the
project's exact `--scope <confirmed-group>` to `list-day` and `collect-session`.
Candidate metadata is only a possible source, not proof that acceptance
evidence exists.

When the host exposes a subagent tool, prefer running targeted recovery or
temporary evidence inspection inside a single fresh isolated subagent so 64 KB
transcript chunks stay out of the report-writing session (falling back inline
if unavailable):

- **Durable recovery**: review the selected session's complete unscanned daily
  increment before appending useful signals and advancing `mark-scanned`. A
  partial read must not advance the full watermark. Return only the written
  entry summary and counts so the report session can revise affected claims
  with its normal protected update behavior.
- **Temporary evidence inspection**: strictly read-only—neither append raw
  entries nor call `mark-scanned`; return only the bounded evidence verdict
  without transcript quotes or paths.
