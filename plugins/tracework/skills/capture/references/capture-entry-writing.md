# Capture Entry Writing

Read before drafting raw entries. Keep every entry faithful, standalone, and specific.

## Continuity & Lifecycle Closing

- **Reuse work streams**: reuse a matching value from `active_work_streams` (from `prepare-capture` or Capture Day's 28-day `read-report`) verbatim when continuing the same work; if a genuinely new stream replaces an old one, explain `old -> new` and why in `context`. Keep `decision_threads` and lifecycle subjects separate from `work_stream`.
- **Close open states**: inspect `open_states`. When this session answers an open question (`open_question:raw:{slug}:{week}:{idx}:{q_idx}`), mitigates/accepts a risk (`risk:raw:{slug}:{week}:{idx}`), or settles a decision, bind its exact `subject` ID in `lifecycle_transition` (`from: "open" | "identified" | "proposed"`, `to: "answered" | "mitigated" | "accepted" | "chosen"`).
- **No vault or unavailable history**: proceed from supported session facts; omit uncertain `work_stream` rather than guessing. Keep a short explanation when referencing an older project term. Historical entries stay unchanged.

## Archetype

Choose one primary archetype (pick the strongest durable signal when multiple apply; a fix after exploration is usually `repair`; a feature mainly recording a design choice is usually `decision`):

1. `decision`: chose between approaches or clarified a trade-off
2. `repair`: fixed a bug, regression, or reliability issue
3. `investigation`: explored without shipping a fix or feature
4. `build`: shipped or meaningfully advanced a capability
5. `maintenance`: low-risk cleanup, docs, config, or routine support work

## Signal Extraction

Extract only session-supported facts and decisions. Build a short standalone explanation first—problem or goal, key cause or constraint, chosen action and rationale, observed result, and remaining gate—stating who acted on what and what changed in ordinary project language. Keep reported evidence distinct from directly checked results, preserve material changes of direction, and keep missing reasons unknown. A checkpoint needs only enough context to explain its new result.

Preserve first-hand specifics already present in the session instead of smoothing them into bland neutral prose: keep exact measured before/after numbers, concrete failure causes, reversals of mind (`assumed X -> disproved by Y -> chose Z`), and the user's crisp trade-off phrasing. Name the concrete actor and cause directly rather than passive evasion when known, without inventing facts or interrogating the user.

Distribute that explanation across existing fields without repeating the full narrative:

- `summary`: concrete change or finding and boundary reached
- `context`: problem and shortest causal explanation
- `motivation`: why the work was needed now, when it adds to `context`
- `impact`: supported consequence, distinguishing observed from expected
- `exploration_paths` and `abandoned_alternatives`: material attempts, results, and rejection reasons (abandoned alternatives require explicit consideration and rejection with reasons; doc omissions or feedback additions are revision deltas, never abandoned alternatives)
- `open_questions`: remaining decision, evidence gap, or next useful action
- `lifecycle_transition`: exact `subject` ID from `open_states` when closing a prior open question, risk, or decision
- `commitments` (payload array): weekly/period goal (`{"target_week": "YYYY-WNN", "statement": "...", "commitment_state": "confirmed", "closure_criterion": "...", "source": "capture_goal"}`)
- evidence and artifact fields: locators and detail needed to inspect claims

Keep proposed next steps proposed unless explicitly committed. Skip process noise unless it explains a durable signal.

## Standalone Explanation

Write for a project colleague who did not attend the session so `summary` and `context` stand alone without transcripts, evidence links, or code decoding:

- Explain necessary terms, abbreviations, code names, and metric denominators inline on first use through their behavior; replace plan-item numbers with the task when known, or mark missing context as a limit.
- Put key cause beside consequence, and keep acceptance-blocking limits beside local successes instead of hiding limits in `open_questions`.
- Keep file counts, version strings, hashes, and error codes in detail fields unless an identifier distinguishes the subject, while retaining material scope limits, quotas, and comparison bases in the main text.
- Prefer short sentences; `deep` adds supported trade-offs and reasoning, not an inventory of commands, files, and checks.

Example (one malformed import row rejected the whole batch; local tests support retrying only invalid rows, unshipped):

- Weak: `"Validated selective repair closure; four-file plan pending."`
- Useful: `"A malformed row caused valid import rows to be rejected too; local tests support retrying only invalid rows, but the change has not shipped."`

### Before Writing

Pass all three checks before persistence (valid JSON alone does not pass):

1. **Standalone reading:** using only `summary` and `context`, a colleague can state the problem, what changed or was learned, and why; using the whole entry, they can state what evidence supports and what remains unresolved. Known continuing work reuses the exact prior `work_stream`.
2. **Source fidelity:** every material fact—final choice and rationale, rejected alternatives, scope/quotas, numbers with comparison basis, and unresolved boundaries—survives without conflating plan with implementation, replay with new execution, or reported claims with direct checks. Narrow unsupported causality rather than smoothing the story.
3. **Copy-paste specificity:** ask whether `summary` and `context` could describe another project's ticket on the same topic. If yes, replace generic wording with this session's concrete object, measured delta, or failure mechanism from visible evidence, without fabricating details or asking follow-up questions.

## Raw Entry Shape & Field Expectations

Run `python <this-skill>/scripts/tracework_raw.py schema` for full live enums and required fields. Core entry shape:

```json
{
  "timestamp": "ISO 8601 work time (source timestamp for historical --date recovery)",
  "capture_depth": "lite | standard | deep",
  "archetype": "decision | build | investigation | repair | maintenance",
  "type": "feature | fix | refactor | decision | risk",
  "summary": "Concrete change or finding, with the boundary reached",
  "context": "Short problem background and key supported causal explanation",
  "source": "session-recap",
  "status": "done | ongoing | risk | decision",
  "work_stream": "optional report grouping hint",
  "reporting": {
    "outcome_candidate": {"kind": "outcome | progress | activity", "statement": "bounded report claim"},
    "impact_boundary": "observed | expected | unknown",
    "evidence_boundary": "verified | recorded | limited",
    "evidence_gap": "missing evidence before strengthening the claim"
  },
  "impact": "supported user, system, reliability, or workflow impact",
  "evidence_refs": ["commit SHA, issue ID, eval ID, or doc path"],
  "decision_threads": ["stable-decision-thread"],
  "lifecycle_transition": {"subject": "exact open_states subject ID", "from": "open", "to": "answered", "reason": "why"},
  "source_refs": [{"type": "commit | repository_snapshot | issue | eval | doc | conversation | other", "ref": "id", "path": "/abs/path", "url": "https://...", "note": "short note"}],
  "motivation": "why needed now",
  "exploration_paths": ["approach tried -> observed outcome"],
  "abandoned_alternatives": ["approach rejected -> reason"],
  "open_questions": ["unresolved question or next gate"],
  "root_cause": "repair-only cause"
}
```

Expected fields by archetype when known (`tracework_raw.py` warns but does not reject missing optional evidence):

| Archetype | Expected when known |
|---|---|
| `decision` | `motivation`, `exploration_paths`, `abandoned_alternatives` |
| `build` | `motivation`, `impact` |
| `investigation` | `exploration_paths`, `open_questions` |
| `repair` | `motivation`, `root_cause` |
| `maintenance` | core fields only |

- **Commit `source_refs`**: preserve visible git commits as typed items and include absolute repository root in `path` when known (a hash alone is not globally resolvable across projects); if path is unavailable, keep the ref without guessing.
- **`repository_snapshot`**: for normal session-end and checkpoint capture, attach `prepare-capture`'s `repository_snapshot` (full committed `HEAD` object id and absolute repository root, never branch names) to each code-backed entry in `source_refs` with note `"Committed tree observed at capture; uncommitted work is not represented."` Never backfill Capture Day with today's `HEAD`.

## Reporting Metadata & Fruit Check

Add `reporting` only when the boundary is clear (human reports, not agent handoff):

- `outcome`: recorded state change or deliverable exists.
- `progress`: bounded advancement exists, but completion or independent verification is missing.
- `activity`: work happened and should stay visible, not a defensible outcome.

Bind `evidence_boundary` strictly to `outcome_candidate.statement`, name `evidence_gap` when verification is missing, keep `work_stream` at top level, and omit report-local `O#`/`W#`/`D#`/`E#` labels and legacy nested `reporting.module_scope` / `work_stream` / `carry_forward` / `hard_signals`.

**Fruit Check**: ask what observable state changed (user, product, system, reliability, migration, or workflow). Commits, files touched, activity counts, logs, and documents are evidence or inputs, not outcomes. For non-coding design or planning sessions, a locked architectural/product choice, narrowed out-of-scope boundary, disproved assumption, or resolved review disagreement is a valid `decision` or `learning` closure (record `decision_threads`, `abandoned_alternatives`, and the next gate before implementation while keeping `recorded intent` / `target design` strictly distinct from `implemented structure`). If no fruit or closure can be stated honestly, narrow the entry to `investigation`, `maintenance`, or `risk`.
