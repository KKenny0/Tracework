# Capture Operations

Use this reference for capture mechanics that are secondary to signal extraction.

## Session Index Hook

The installed Tracework plugin bundles a cross-runtime `Stop` hook. It does not
invoke a skill, call a model, read transcript content, or write raw entries.
When `session_scan.enabled: true`, it records only session id, runtime, cwd
history, transcript pointer, and observation timestamps under
`~/.tracework/session-index/`.

The hook is best-effort and metadata-only:

- Recommended default in global config is `session_scan.enabled: true`
  (`retention_days: 30`); setting `enabled: false` or omitting it makes the hook
  a no-op.
- Codex requires the user to review and trust the bundled command hook.
- Claude and Codex may disable hooks through host or organization policy.
- Missing config, missing transcript pointers, or helper failures leave the
  session unchanged and never block Stop.

Transcript content is read only after the user invokes Capture Day. Manual
session-end capture and checkpoint capture remain independent of this index.

## Output Policy

Use quiet output by default whenever a vault write succeeds. This applies to
manual `/tracework:capture` and checkpoint capture. Capture Day uses its own
aggregate receipt. Return only a short confirmation plus the capture receipt
(see Capture Receipt below). Keep the whole vault-mode reply about six lines or
fewer unless verbose recap is requested.

```text
已记录 {N} 条进展 -> {slug} ({week})
depth={lite|standard|deep}: {one short routing reason}

{最关键 summary}
⚠️ {N} 个风险 · ❓ {N} 个开放问题 · 🔄 {N} 个放弃方案
→ 可进入本周 {scope} 报告主线候选；需要时运行 /tracework:weekly 或「写周报」
```

If the user requested verbose output, also include the Markdown recap after the
receipt. Do not echo transcript bodies by default.

Zero-config mode is always verbose because the conversation output is the only
deliverable. Helper failures must not be silent: report the specific failure
briefly, then provide the Markdown fallback recap.

## Helper Resilience

The `tracework_raw.py` helper is the canonical write path, but capture must not
fail when the helper is unreachable:

1. Helper timeout: if `python tracework_raw.py resolve-config` takes more than
   10 seconds, briefly report the timeout and fall back to Markdown output.
2. Helper missing: if the script file is not found, briefly report the missing
   helper and fall back to Markdown output.
3. Parse errors: if the helper returns non-JSON, fall back to Markdown output
   and report the error to the user.
4. Write errors: if `append-entry` fails with a disk or permission error, fall
   back to Markdown output and report the specific error.

In all fallback cases, the Markdown output is the primary deliverable. The vault
write is a side effect that must not block the recap.

Resolve `{vault}` using the standard priority order:

| Priority | Location | Scope |
|---|---|---|
| 1 | `.tracework/config.yaml` | Project-level override |
| 2 | `~/.tracework/config.yaml` | Global default |

Use the bundled helper when available. Each helper call requires the JSON to be
on disk as a file; the scripts read `--entry` and `--artifact` paths, not stdin.

## Atomic Capture Fast Path (Preferred)

For standard session-end, checkpoint, and goal capture, use the two atomic
commands in `tracework_raw.py`:

1. **Preflight read** (returns config, slug, confirmed `reporting_group`,
   current Git `repository_snapshot`, 28-day `active_work_streams`, `open_states`,
   and `active_commitments`):

   ```bash
   python <this-skill>/scripts/tracework_raw.py prepare-capture --cwd "$PWD"
   ```

2. **Write unified payload** using the Write tool (never bash heredoc, pipe, or
   redirect) to `{project}/.tracework/tmp-capture.json`:

   ```json
   {
     "entries": [ ... ],
     "artifacts": [ ... ],
     "commitments": [ ... ]
   }
   ```

   Omit empty keys or pass `[]`. Include `lifecycle_transition` with the exact
   `subject` ID from `open_states` whenever this session closes a prior open
   question, risk, or decision.

3. **Atomic commit** (validates and writes entries, artifacts, and commitments,
   auto-registers the project, deletes `.tracework/tmp-capture.json`, and
   prints `receipt` plus `formatted_receipt`; pass `--mode checkpoint` for shorter checkpoint receipts):

   ```bash
   python <this-skill>/scripts/tracework_raw.py commit-capture \
     --payload .tracework/tmp-capture.json \
     --cwd "$PWD"
   ```

If the helper fails or times out (>10s), keep the temp file for debugging and
return the Markdown fallback recap.

## Low-Level Subcommands (Targeted Operations)

Use these single-surface helpers for Capture Day (`--date YYYY-MM-DD` historical
writes), explicit corrections, or standalone Weekly commitment locking:

- Resolve config: `python <this-skill>/scripts/tracework_raw.py resolve-config --cwd "$PWD"`
- Append entries: write `{project}/.tracework/tmp-entry.json` via the Write tool, then run:
  ```bash
  python <this-skill>/scripts/tracework_raw.py append-entry \
    --entry .tracework/tmp-entry.json \
    --cwd "$PWD"
  ```
- Upsert artifact dossier: write `{project}/.tracework/tmp-artifact.json`, then run:
  ```bash
  python <this-skill>/scripts/tracework_raw.py upsert-artifact \
    --artifact .tracework/tmp-artifact.json \
    --cwd "$PWD"
  ```
- Upsert commitments: write `{project}/.tracework/tmp-commitments.json`, then run:
  ```bash
  python <this-skill>/scripts/tracework_raw.py upsert-commitments \
    --commitments .tracework/tmp-commitments.json \
    --cwd "$PWD"
  ```
- Register project: `python <this-skill>/scripts/tracework_raw.py register-project --cwd "$PWD"`

Delete temporary JSON files after each low-level call succeeds; keep them for
debugging and fall back to Markdown on failure.

## Confirmation

Vault mode:

```text
已记录 {N} 条进展 -> {slug} ({week})
depth={lite|standard|deep}: {one short routing reason}
```

Use the fuller confirmation only when the user requested verbose output or when
debugging a write issue:

```text
记录了 {N} 条变更 -> {slug} ({week})
  写入: {vault}/raw/weeks/{week}/{slug}.json
  - [{archetype}/{type}] {summary}
```

Zero-config mode needs no extra confirmation because the Markdown recap is the
deliverable.

## Capture Receipt

After the vault-mode confirmation line, append a short receipt that shows what
mattered and why capture helps later reports. Zero-config mode does not need
this receipt because the full Markdown output is the deliverable; keep its
setup hint at the end of the Markdown recap instead.

Full vault-mode template (confirmation + receipt):

```text
已记录 {N} 条进展 -> {slug} ({week})
depth={lite|standard|deep}: {one short routing reason}

{最关键的 summary}
⚠️ {N} 个风险 · ❓ {N} 个开放问题 · 🔄 {N} 个放弃方案
⚠️ {artifact title} 缺少 durable locator；删除唯一 local source 后将无法重建精确架构或设计机制
→ 可进入本周 {scope} 报告主线候选；需要时运行 /tracework:weekly 或「写周报」
```

The source warning line is conditional. Include it only for a `source_required`
artifact whose durable commit, reachable path, or remote document locator is
missing. It is a preservation warning, not a generic risk count.

`scope` is the project's `reporting_group` when known (`work`, `personal`, or
another stable group). If the project is unassigned, use `local` and keep the
forward line honest, for example:

```text
→ 已记入本周 local 证据；配置 reporting_group 后可进入 work/personal 分区报告
```

Selection rules for the top summary:

1. If any entry has `archetype: decision`, use its `summary`.
2. Otherwise, if any entry has an `impact` field, use that entry's `summary`.
3. Otherwise, use the first entry's `summary`.
4. If there is only one entry, use its `summary` directly.

Signal counts:

- Risks: count entries with `status: "risk"` plus entries whose
  `open_questions` contain risk-related phrasing.
- Open questions: count all `open_questions` items across entries.
- Abandoned alternatives: count all `abandoned_alternatives` items across
  entries.
- Capture depth: use the highest `capture_depth` across the written entries.
  The routing reason should be factual, for example "routine report atom",
  "captured outcome and evidence boundary", or "preserved decision trade-off and
  artifact context".

Omission rules:

- When a count is 0, omit that segment rather than showing "0 个".
- When all three counts are 0, omit the whole signal-count line.
- When all entries are `archetype: "maintenance"`, omit decorative prefixes and
  use plain wording for the summary line.
- Keep vault-mode output quiet: no transcript paths, no long recap, no emoji
  required. A leading symbol is optional; plain text is fine.

Forward-looking line (required in vault mode):

- Session-end capture: always end with one line that connects this write to
  later reports, normally:

  `→ 可进入本周 {scope} 报告主线候选；需要时运行 /tracework:weekly 或「写周报」`

- If the session is mainly daily-closure material, `写日报` / `/tracework:daily`
  may replace or join the weekly suggestion.
- Checkpoint capture is shorter: top summary, open questions if any, then:

  `→ 已记入本周证据`

  Skip the full signal-count line for checkpoint unless risks or abandoned
  alternatives are material.
- Do not claim the item is already a weekly headline. Say it is a candidate or
  that the evidence was recorded.
