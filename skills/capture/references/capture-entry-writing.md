# Capture Entry Writing

Read before drafting raw entries. Keep the session faithful, specific and free of repeated claims.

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

Write for a colleague returning to the project who knows the domain but has forgotten this session. Start with the change they need to understand to resume work. A checkpoint needs only enough context to explain its new result.

For a decision or material investigation, reconstruct the comparison before filling fields. Use the following questions to select facts, skipping those that do not apply:

1. What did the previous approach do, where did it fail, and what question drove the work?
2. For each material approach, what stayed fixed, what changed in behavior, and why was that expected to help? Trace the relevant input, rule or state change through to its consequence.
3. What happened in each comparison? Separate expectations from observations and reported results from direct checks. Keep counterexamples and implementation defects beside the result they qualify.
4. Which evidence or constraint determined the choice? Preserve any change of mind, lesson the session established and remaining decision. Keep missing reasons unknown.

When a late recap gives only labels or flags, look back to earlier visible explanations and, where permitted, the specific design or implementation material already cited in scope. Keep proposals distinct from executed behavior. If the mechanism is still missing, say what is unknown alongside the observed result. Never infer behavior from names or expand transcript scope.

## Select facts across the session

First resolve corrections. Locate review findings, errata and retractions across the permitted evidence, including quoted early claims in later review messages. Read the finding below each quote. Use the corrected observation and its source in place of the superseded statement. For shared counts across stages, check each stage’s actual input, action and output separately. Identical counts do not establish identical behavior. Distinguish a restriction from removal, and source records from what the receiver actually saw. If evidence conflicts without resolution, state only the supported common ground.

Before writing JSON, select claims across the entire session. Do this within the same capture, including previews. Do not output planning notes.

1. Start with the final disposition of each independent outcome. Fold earlier proposals into the one reason the team changed course. A later review owns only its new finding or changed decision. Refer back by name. Do not retell the baseline, selection, score or stopped run.
2. Assign each fact to one field before drafting. Treat “adopt X”, “keep X” and “X remains the baseline” as one choice. Keep an option, its failure mechanism and its disposition together. A later question must identify a real unresolved choice in the source. Never turn every limitation into a question.
3. Pair each result with its closest available source now. For comparisons inventory the final reports for each arm and scoring view explicitly cited in scope. Preserve their exact locators in typed source_refs. An input folder, run summary, transcript or commit alone cannot replace an available score report. If only a reported result is available, cite that passage. Never construct paths from naming patterns. Keep this evidence inventory separate from the prose budget.
4. Write the shortest account that preserves those claims. Deep capture adds causal detail, not a run history. Aim for 1 sentence per field or list item, typically 40–100 Chinese characters or 20–45 English words. For a broad deep session aim for about 500–700 Chinese characters or 250–350 English words per independent outcome on average, less for supporting repairs. Exclude locators and metadata. These are editing cues, never quotas or truncation limits. Preserve material facts even when longer.

- `summary`: concrete change or finding and boundary reached
- `context`: the constraint or causal link missing from the summary
- `motivation`: why the work was needed now, when it adds to `context`
- `impact`: supported consequence, distinguishing observed from expected
- `exploration_paths`: connect a material change in behavior to its result. When a repair already explains the mechanism, name it briefly and focus on what the comparison isolated, what stayed fixed and what was observed.
- `abandoned_alternatives`: reserve for explicitly considered and rejected options with reasons. Keep a rejected path here once. Document omissions and feedback additions are revision deltas.
- `open_questions`: remaining decision, evidence gap, or next useful action
- `lifecycle_transition`: exact `subject` ID from `open_states` when closing a prior open question, risk, or decision
- `commitments` (payload array): weekly/period goal (`{"target_week": "YYYY-WNN", "statement": "...", "commitment_state": "confirmed", "closure_criterion": "...", "source": "capture_goal"}`)
- Evidence: prefer direct reports or artifacts over intermediate inputs. Use a typed locator once. Keep notes for provenance or scope only. Reserve `evidence_refs` for additional evidence. Use `artifact_context` only for durable changes with distinct information to preserve.
- Reporting: give a bounded consequence only when it adds information. Omit optional restatements. Keep proposed next steps distinct from commitments.

Explain essential terms by behavior on first use in the set. Keep the limit that qualifies a claim beside it. Use short sentences.

Example exploration path when an import retry changed scope:

- Weak: `"B used selective=true, batch=100. Duplicates fell from 8 to 0."`
- Useful: `"The importer still validates the full batch. After a timeout it resends only rows without a receipt, so accepted rows are skipped. Replaying the same 100 rows produced 0 duplicates, down from 8."`

### Whole-set editing pass

For **deep** capture, run `python -B -X utf8 <this-skill>/scripts/check_draft.py` with the complete draft entry array on UTF-8 stdin, including for read-only previews. Use a literal here-string or heredoc, never interpolate transcript content as shell code. No files or vault access required. A nonzero exit is a schema failure. Correct the full candidate and rerun before returning it. Every source_refs item requires both type and a nonempty ref, even when path is provided. Review every diagnostic, revise in this capture and recheck. If execution is unavailable apply the same checks inline. The checker highlights likely problems, not semantic correctness. Never delete decisive evidence to silence a length warning or duplicate facts by splitting entries.

- In comparative work start with the selected approach's behavior in execution order: what goes into it, how it transforms information and what reaches the next stage. State what the challenger replaces. Never substitute settings for the selected behavior. Describe the experiment alongside its decision unless the tooling has its own durable outcome.
- For deep comparisons default to omitting optional reporting, impact and artifact_context. Add only distinct consequences or material artifact changes required by the session. Keep conversation IDs exact, with step ranges in notes. Keep only direct evidence for retained claims and required provenance.
- A completed repair gets one concrete before/after example per distinct defect. Explain a compatibility constraint once alongside the rejected alternative. Leave module filenames and routine test counts in the evidence. Retain decisive metrics and counterexamples. Do not enumerate test runs, partial attempts, positive per-case scores already covered by a mean, or the same failure in both paths and rejections.
- For each metric and population use one representation across the session. Prefer the comparable values with their units and denominator. Drop derived differences, relative changes, and totals already given elsewhere even if rounding differs. Keep a subgroup regression when the aggregate hides it. When the scope changes, use the matching baseline and leave unrelated population statistics in the source. Keep an unresolved decision separate from an implementation plan.

Before preview or persistence, check the assembled set against the selected facts and sources. Revise internally until it passes. No second editor is required.

- Read summaries, paths, rejections, questions, lifecycle reasons, reporting and notes together by subject. Remove repeated meaning even across different fields. If a summary lists everything the paths explain, retain only the decision and its distinguishing mechanism there. Omit optional fields that add no fact. Keep required identifiers.
- Compress by removing subordinate clauses and entire low-value items. Keep one comparison with its basis, one example per distinct failure mechanism and exceptions that affect interpretation. Cut flag lists, call and test counts, intermediate runs, implementation inventories, secondary breakdowns and speculative follow-ups unless decisive. Move exact locations into references.
- Check each combined claim against later corrections before returning it. Check the other direction too. Restore any lost mechanism, exception, scope, correction, uncertainty or direct report locator. Verify reported vs observed status. Do not strengthen a recommendation to a decision.

Example across two entries: if the decision says “Keep receipt-based retries because accepted rows are skipped”, a later audit can add “Expired receipts let 3 of 80 rows through twice”. Drop “Continue receipt-based retries” from the audit. Keep the actual unresolved choice once, such as whether to extend retention or shorten the retry window, only if discussed.

Pass all three checks for previews and persistence:

1. **Session coherence:** read the set together. With approach names and settings hidden, can a colleague recover what changed, why, and what remains unresolved? Remove paraphrased duplicates across summaries, paths, impacts, questions and reporting. Keep distinct evidence and required structural identifiers.
2. **Source fidelity:** every material fact—final choice and rationale, rejected alternatives, scope/quotas, numbers with comparison basis, and unresolved boundaries—survives without conflating plan with implementation, replay with new execution, or reported claims with direct checks. Narrow unsupported causality rather than smoothing the story.
3. **Copy-paste specificity:** could the explanation describe another project's ticket on the same topic? Recover this session's concrete failure, measured change or reversal from visible evidence. A unique identifier or exact score alone cannot explain a design. Check the paths and rejection reasons as well as the main text.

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
  "exploration_paths": ["what changed relative to the baseline, how it worked and what happened"],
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
