# Capture Entry Writing

Use this reference after choosing `capture_depth`.

## Recent Project Context & Lifecycle Preflight

Before drafting entries:

1. **Normal session-end, checkpoint, or goal capture:** run the single
   preflight command:

   ```bash
   python <this-skill>/scripts/tracework_raw.py prepare-capture --cwd "$PWD"
   ```

   This returns resolved config, `project_slug`, confirmed `reporting_group`,
   current Git `repository_snapshot`, 28-day `active_work_streams`,
   `open_states`, and `active_commitments`. Without a vault or when unassigned/blocked,
   skip history lookup and use step 4.
2. **Capture Day (historical date recovery):** resolve config and slug for each
   selected `project_root`, confirm its assigned `reporting_group` (never infer
   ownership from global `default_reporting_group`), and read effective entries
   for the 28 calendar days ending on the target work date:

   ```bash
   python <this-skill>/scripts/tracework_raw.py read-report \
     --cwd <project-root> --report weekly \
     --start <target-minus-27-days> --end <target-date> \
     --project-slug <resolved-slug> --scope <confirmed-project-group>
   ```

   Use only the selected project's `view.entries` under `groups` (which are
   effective facts known now, not proof of what was known then).
3. **Reuse work streams & close open states:**
   - Reuse an existing value from `active_work_streams` (or recent entries)
     verbatim when it describes the same continuing work; if a genuinely new
     stream replaces an old one, explain `old -> new` and why in `context`. Keep
     `decision_threads` and lifecycle subjects separate from work-stream groups.
   - **Lifecycle closing check:** inspect `open_states` returned by
     `prepare-capture`. When this session answers an existing open question
     (`open_question:raw:{slug}:{week}:{idx}:{q_idx}`), mitigates or accepts a
     risk (`risk:raw:{slug}:{week}:{idx}`), or settles a decision, bind its exact
     `subject` ID in `lifecycle_transition` (`from: "open"`,
     `to: "answered" | "mitigated" | "accepted" | "chosen"`) so resolved states
     close cleanly instead of lingering as zombie open states.
4. **No vault or unavailable history:** continue from supported session facts;
   leave uncertain `work_stream` absent rather than guessing. This read never
   widens scope, registers projects, or advances scan watermarks.

Keep a short explanation in the new entry even when referencing an older term
or definition within the same project and scope. Historical entries stay unchanged.

## Archetype

Choose one primary archetype:

1. `decision`: chose between approaches or clarified a trade-off
2. `repair`: fixed a bug, regression, or reliability issue
3. `investigation`: explored without shipping a fix or feature
4. `build`: shipped or meaningfully advanced a capability
5. `maintenance`: low-risk cleanup, docs, config, or routine support work

If multiple archetypes apply, choose the strongest durable signal. A fix after
exploration is usually `repair`; a feature that mainly records a design choice
is usually `decision`.

## Signal Extraction

Extract only session-supported facts and decisions. Build a short standalone
explanation first—problem or goal, key cause or constraint, chosen action and
rationale, observed result, and remaining gate—stating who acted on what and
what changed in ordinary project language. Keep reported evidence distinct from
directly checked results, preserve material changes of direction, and keep
missing reasons unknown. A checkpoint needs only enough context to explain its
new result.

Preserve first-hand specifics already present in the session instead of smoothing
them into bland neutral prose: keep exact measured before/after numbers, concrete
failure causes, reversals of mind (`assumed X -> disproved by Y -> chose Z`), and
the user's crisp trade-off phrasing. Name the concrete actor and cause directly
rather than passive evasion when known, without inventing facts or interrogating
the user.

Distribute that explanation across existing fields without repeating the full
narrative:

- `summary`: concrete change or finding and boundary reached
- `context`: problem and shortest causal explanation
- `motivation`: why the work was needed now, when it adds to `context`
- `impact`: supported consequence, distinguishing observed from expected
- `exploration_paths` and `abandoned_alternatives`: material attempts, results,
  and rejection reasons
- `open_questions`: remaining decision, evidence gap, or next useful action
- `lifecycle_transition`: exact `subject` ID from `open_states` when closing an
  existing open question, risk, or decision
- `commitments` (payload array): when the user states a weekly/period goal or
  commitment (`"这周目标/主线是..."`, `/tracework:capture goal`), record
  `{"target_week": "YYYY-WNN", "statement": "...", "commitment_state": "confirmed", "closure_criterion": "...", "source": "capture_goal"}`
- evidence and artifact fields: locators and detail needed to inspect claims

Keep proposed next steps proposed unless explicitly committed. Skip process
noise unless it explains a durable signal.

## Standalone Explanation

Write for a project colleague who did not attend the session so `summary` and
`context` stand alone without transcripts, evidence links, or code decoding:

- Explain necessary terms, abbreviations, code names, and metric denominators
  inline on first use through their behavior; replace plan-item numbers with
  the task when known, or mark missing context as a limit.
- Put key cause beside consequence, and keep acceptance-blocking limits beside
  local successes instead of hiding limits in `open_questions`.
- Keep file counts, version strings, hashes, and error codes in detail fields
  unless an identifier distinguishes the subject, while retaining material
  scope limits, quotas, and comparison bases in the main text.
- Prefer short sentences; `deep` adds supported trade-offs and reasoning, not
  an inventory of commands, files, and checks.

Example (one malformed import row rejected the whole batch; local tests support
retrying only invalid rows, unshipped):

- Weak: `"Validated selective repair closure; four-file plan pending."`
- Useful: `"A malformed row caused valid import rows to be rejected too; local tests support retrying only invalid rows, but the change has not shipped."`

### Before Writing

Pass all three checks before persistence (valid JSON alone does not pass):

1. **Standalone reading:** using only `summary` and `context`, a colleague can
   state the problem, what changed or was learned, and why; using the whole
   entry, they can state what evidence supports and what remains unresolved.
   Known continuing work reuses the exact prior `work_stream`.
2. **Source fidelity:** every material fact—final choice and rationale, rejected
   alternatives, scope/quotas, numbers with comparison basis, and unresolved
   boundaries—survives without conflating plan with implementation, replay with
   new execution, or reported claims with direct checks. Narrow unsupported
   causality rather than smoothing the story.
3. **Copy-paste specificity:** ask whether `summary` and `context` could describe
   another project's ticket on the same topic. If yes, replace generic wording
   with this session's concrete object, measured delta, or failure mechanism from
   visible evidence, without fabricating details or asking follow-up questions.

## Raw Entry Shape

Run `python <this-skill>/scripts/tracework_raw.py schema` for live enums, nested field shapes, and required fields. New entries should use:

```json
{
  "timestamp": "Work time in ISO 8601; source timestamp for historical --date recovery",
  "capture_depth": "lite | standard | deep",
  "archetype": "decision | build | investigation | repair | maintenance",
  "type": "feature | fix | refactor | decision | risk",
  "summary": "Concrete change or finding, with the boundary reached",
  "context": "Short problem background and the key supported causal explanation",
  "source": "session-recap",
  "status": "done | ongoing | risk | decision",
  "work_stream": "optional report grouping hint",
  "reporting": {
    "outcome_candidate": {
      "kind": "outcome | progress | activity",
      "statement": "bounded report claim"
    },
    "impact_boundary": "observed | expected | unknown",
    "evidence_boundary": "verified | recorded | limited",
    "evidence_gap": "missing evidence before strengthening the claim"
  },
  "impact": "report-ready user, system, reliability, or workflow impact",
  "evidence_refs": ["commit SHA, issue ID, eval ID, or doc path"],
  "decision_threads": ["stable-decision-thread"],
  "lifecycle_transition": {
    "subject": "decision:stable-decision-thread",
    "from": "proposed",
    "to": "chosen",
    "reason": "why this session changed the lifecycle state"
  },
  "source_refs": [
    {
      "type": "commit | repository_snapshot | issue | eval | doc | conversation | other",
      "ref": "stable source id",
      "path": "/absolute/path/when-local",
      "url": "https://example.com/when-remote",
      "note": "short evidence note"
    }
  ],
  "motivation": "why this work was needed now",
  "exploration_paths": ["approach tried -> observed outcome"],
  "abandoned_alternatives": ["approach rejected -> reason"],
  "open_questions": ["unresolved question or next-session entry point"],
  "root_cause": "repair-only cause",
  "artifact_context": [
    {
      "artifact_path": "/absolute/path/to/artifact",
      "scope": "what this artifact governs",
      "delta": "what changed",
      "open_questions": ["unresolved artifact question"],
      "source_of_truth": ["path/to/implementation", "path/to/tests"]
    }
  ],
  "sync_suggestions": ["Review DESIGN.md because the session changed a contract."]
}
```

## Field Expectations

| Archetype | Expected when known |
|---|---|
| `decision` | `motivation`, `exploration_paths`, `abandoned_alternatives` |
| `build` | `motivation`, `impact` |
| `investigation` | `exploration_paths`, `open_questions` |
| `repair` | `motivation`, `root_cause` |
| `maintenance` | core fields only |

The helper warns on missing adaptive-depth fields but should not reject entries
that lack optional evidence.

### Commit source qualification

When a visible source is a git commit, preserve it as a typed `source_refs`
item. If the repository root is known, include it in `path`; a commit hash alone
is not globally resolvable when Weekly later runs from another project. Capture
does not need to inspect the commit or summarize code to populate this locator.

If the path is unavailable, keep the commit ref without guessing a repository.
Later consumers must degrade to the raw claim instead of treating an
unresolvable commit as code-grounded evidence.

### Repository snapshot qualification

For normal session-end and checkpoint capture, attach the `repository_snapshot`
returned by `prepare-capture` (full committed `HEAD` object id and absolute
repository root) to each code-backed entry in `source_refs`:

```json
{
  "type": "repository_snapshot",
  "ref": "full HEAD object id",
  "path": "/absolute/repository/root",
  "note": "Committed tree observed at capture; uncommitted work is not represented."
}
```

Use only the committed object id (never branch names). The snapshot proves only
the committed tree and excludes staged, unstaged, and untracked work. For
Capture Day, keep the historical raw claim and direct refs without substituting
today's `HEAD`.

## Reporting Metadata

Add `reporting` only when the boundary is clear. It is for human
daily/weekly/monthly outputs, not agent handoff.

- `outcome`: recorded state change or deliverable exists.
- `progress`: bounded advancement exists, but completion or independent
  verification is missing.
- `activity`: work happened and should remain visible, but it is not a
  defensible outcome.

Use `impact_boundary` and `evidence_boundary` to prevent later reports from
overstating the claim. Name `evidence_gap` when verification is missing. Do not
store report-local `O#`, `W#`, `D#`, or `E#` labels.

For new entries, keep `work_stream` at the top level. Do not generate
`reporting.module_scope`, nested `reporting.work_stream`, channel-specific
`reporting.carry_forward`, or `reporting.hard_signals`. Their facts already
belong in `work_stream`, `impact`, `open_questions`, `abandoned_alternatives`,
`decision_threads`, and evidence fields. Consumers remain compatible with old
rich reporting objects.

## Fruit Check

Before accepting a report-level claim, ask what observable state changed:
user, product, system, reliability, migration, or workflow. Activity counts,
commits, files touched, tokens, logs, and documents are evidence or inputs; they
are not outcomes.

If no fruit can be stated honestly, narrow the entry to a decision,
investigation, maintenance, or risk signal.

## Artifact Context

Add `artifact_context` only when the session created or materially changed a
durable artifact, such as `DESIGN.md`, `PLAN.md`, `AGENTS.md`, README,
architecture docs, prompt contracts, schema contracts, migration notes, or
checklists.

When `artifact_context` is present and a vault is configured, also upsert an
artifact dossier through `tracework_raw.py upsert-artifact` unless
`artifact_index.enabled` is false. The dossier should include enough
`artifact_summary`, `source_entry_refs`, `last_seen`, `source_availability`,
and `deletion_behavior` for a future agent to understand the artifact boundary.
Do not copy full artifact content into the dossier.

For a design or architecture artifact that may later move or disappear, make
the existing entry and dossier fields a compact recovery aid rather than a
document backup. Preserve the goal or constraint, final choice and shortest
rationale, core objects and relationships, material input/output/path/fallback,
current-versus-target boundary, and remaining gate when known. Use
`motivation`, `summary`, `impact`, `context`, `artifact_context`, and
`artifact_summary`; do not add a second architecture schema. A dossier can
support recorded intent and conceptual boundaries after deletion, but it cannot
reconstruct exact topology or verify every document claim.

When a local document is synchronized to a durable cloud document, keep the
last local path in the dossier and add a typed raw-entry source ref when the
stable locator is known:

```json
{
  "type": "doc",
  "ref": "stable document or revision id",
  "url": "https://example.com/durable-document",
  "note": "Target design; not evidence of current implementation."
}
```

Use `deletion_behavior: "summary_remains_usable"` only when the digest is
enough for later orientation. Use `source_required` when exact architecture,
algorithm, or mechanism still depends on opening the source. If a
`source_required` artifact has no durable path, commit, or remote locator, say
so in the Capture receipt before the user deletes the only local copy.

## Sync Suggestions

Add `sync_suggestions` when decisions, contract changes, prompt/schema changes,
or durable intent artifacts may need human review. A suggestion means "may need
review", not "is stale" and not "apply this diff".

## Markdown Fallback

Use this template in zero-config mode or helper-failure fallback:

```markdown
## Session Recap - {project-dir-name} ({date})

### {type}: {summary}

{context}

**Depth**: {capture_depth}
**Archetype**: {archetype}

{if motivation present:
**动机**: {motivation}
}

{if impact present:
**影响**: {impact}
}

{if reporting present:
**汇报边界**: {outcome_candidate.kind}; impact={impact_boundary}; evidence={evidence_boundary}
}

{if root_cause present:
**根因**: {root_cause}
}

{if exploration_paths present:
**探索路径**:
- {path}
}

{if abandoned_alternatives present:
**放弃的方案**:
- {alternative}
}

{if artifact_context present:
**Artifact context**:
- {artifact_path}: {delta}
}

{if open_questions present:
**开放问题**:
- {question}
}

{if sync_suggestions present:
**需要同步检查**:
- {suggestion}
}
```

After the final entry, append one soft upgrade line (zero-config only):

```text
可选：配置 knowledge vault 后可跨天累计，并在日报、周报和月报 中复用。`/tracework:cold-start-interview`
```

Do not imply capture failed without a vault. The Markdown recap is the
deliverable.
