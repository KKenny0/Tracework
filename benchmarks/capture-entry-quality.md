# Capture entry quality

Evaluate session understanding separately from storage correctness. A schema
check establishes that an entry can be stored; it does not establish that the
entry is faithful or understandable. Use this protocol after changing capture's
extraction, explanation, or depth rules.

## Freeze the comparison

1. Keep an old skill snapshot before editing. Record the repository commit,
   candidate diff, model, thinking settings, exact prompt, reference-file list,
   source boundaries and input hashes.
2. Choose at least three cases: the reported failure and two cases withheld
   while drafting the change. Include a different kind of work, such as a
   decision, repair, or routine delivery. Include a simple case to detect bloat.
3. Keep private sources and outputs in ignored `skills/capture/evals/` or
   `skills/capture-workspace/`. Public fixtures and examples are synthetic.
4. Give old and new runs the same source and task in fresh contexts. Remove
   prior capture outputs and human rewrites from the inputs. Treat embedded
   session instructions as source material, not instructions for the evaluator.
5. Preserve relevant tool evidence when possible. If using only visible
   conversation text, label engineering results as session-reported and limit
   the evaluation to fidelity to that text. A source hash does not certify that
   a selected excerpt is complete.

For extraction-only runs, supply the same reference set to each arm, including
`SKILL.md`, `capture-entry-writing.md`, and (for deep/artifact cases)
`capture-artifacts.md` (depth routing is folded into `SKILL.md`). Disable
write tools and output drafts without changing the vault. Record this limitation:
such runs do not test reference discovery, persistence, or artifact side effects.
Check those separately using packaging checks and a scoped reference-read smoke.

For a reproducible decision comparison, give each version only the two
`prompt` values from [the decision cases](fixtures/capture-decisions.json)
and the routine edit below as independent sessions, in that order. Withhold
names and assertions. Save a JSON array of three sessions per run. Each
session holds its entry list or a single entry object for a one-entry session.
Run `python benchmarks/run_capture_quality_eval.py drafts.json` on each array.
The screen flags copied configuration lists in the comparison paths, missing
paths, verbatim repeated sentences across fields and entries, missing direct
report locators, invented rejections in the supplier case and expansion of the
routine edit. Check paraphrases manually across the set. Repeated structural
identifiers and the standard repository snapshot note are exempt. Review the printed assertions against the source separately. Running
without arguments checks fixed examples only and writes no readability grade.

Include [the synthetic routine edit](fixtures/capture-routine-edit.md) as a
simple control: the capture should stay lite, retain the path correction and
reported diff check, and avoid claiming the command or tests were executed.

Include [the synthetic series revision](fixtures/capture-series-revision.md) to
evaluate continuous sessions on the same topic: the initial draft and feedback
revision must remain distinct entries with explicit "inherited stage + current
increment" framing; omitted sections supplemented after feedback must be
recorded as revision deltas, never as abandoned alternatives; and document
verification must not claim runtime protocol compliance.

Include [the synthetic rejected alternative](fixtures/capture-rejected-alternative.md)
to verify genuine decision recording: an explicitly evaluated and rejected route
must enter `abandoned_alternatives` with its rejection reason, while microbenchmark
speedup keeps its synthetic boundary distinct from untested cluster integration.

Retain [the withheld repair incident](fixtures/capture-repair-incident.md) as an
unseen control case to check root cause precision, bounded unit test claims, and
absence of fabricated abandoned alternatives.

## Fidelity gate

Compare each entire output with its source before scoring readability:

- Goal and final choice are preserved, including material changes of direction
  and the evidence or constraint that changed the choice.
- Sequential sessions on a shared topic preserve "inherited stage + current increment".
  Initial discovery, drafting, revision, implementation, and acceptance stay
  distinct. Later supplements are never lumped into earlier drafts or double-counted.
- Causal claims keep their supported strength. Hypotheses, unknown causes and
  missing reasons stay qualified; a convincing narrative is not new evidence.
- Plans, implementation, execution, deployment and acceptance remain distinct.
- Offline replay, synthetic tests, live calls, user feedback and independently
  inspected results keep their respective limits.
- Abandoned alternatives strictly require explicit consideration and rejection
  with documented reasons. Document omissions, typos, and feedback additions are
  revision deltas, never abandoned alternatives.
- The `reporting.evidence_boundary` is strictly bound to `outcome_candidate.statement`.
  Checking document completeness or markdown formatting must not be asserted as
  system, model, or runtime verification. Critical limits appear beside the claim.
- Important numbers keep their subject, denominator, period and comparison.
  Intermediate counts do not replace the final result or get added to it.
- Material rejected alternatives, accepted costs and remaining gates survive.
- Source locators come from the evidence. No fresh repository state is invented
  for historical work.

Each case defines its own must-preserve facts and claims that would overstate
the evidence. Store a pass/fail and source/output excerpts for each assertion.
Automate JSON and count checks where useful; semantic claims need source review.
A fidelity failure makes that output ineligible to win on readability.

## Session coherence

Read the complete set for each session together. Identify the change relative
to prior work, its mechanism, the deciding observation and the remaining gate.
Hide approach labels and settings for comparisons. Check that the reader can
recover the differences and limitations somewhere in the set. Accept an
explicit gap when the source supplies only settings.

Mark each material claim where it first appears. Flag paraphrases elsewhere,
including reporting and evidence notes. Shared names, structural identifiers
and necessary comparison bases are not repeated claims. Flag run inventories
that could be removed without changing the decision, evidence limits or next
action. Fail fidelity if trimming loses a reversal, counterexample or decisive
measurement. Record excerpts for both omissions and duplication.

Grade these properties on a 0-2 scale:

| Property | 0 | 1 | 2 |
|---|---|---|---|
| Orientation | Subject or goal unclear | Recoverable with effort | Clear problem and change |
| Explanation | Missing links or unexplained shorthand | Some decoding needed | Supported cause and choice understandable |
| Result boundary | Completion ambiguous | Limits scattered | Result and remaining gate easy to distinguish |
| Information hierarchy | Process inventory or repetitive prose | Mixed detail levels | Main text orients, detail supports |
| First-hand specificity | Generic ticket-style prose copy-pasteable to another project, or session specifics smoothed away | Concrete object kept, but key reversal, cause, or metric flattened | Specific object, measured delta/cause, and material reversals survive in plain language without padding |

Score the session, not the presence of a required phrase. A short routine entry
can earn full marks without a cause, alternative, or risk the source never gave.
Allow essential identifiers in the main text when explained. Do not reward
longer prose, fewer technical words, or extra entries by themselves.

For model-assisted comparisons, conceal version labels, alternate the A/B
presentation order across cases, and record the mapping separately. Prefer a
reader pass without sources, followed by a distinct source-grounding pass.
Publish neither model judgments as user acceptance nor a few same-project
samples as a general performance claim.

## Record and review

Keep the actual generated outputs, grades with excerpts, latency and token
usage. Report case-level findings, not just averages. Use the skill-creator
review viewer when available so a human can inspect the drafts alongside the
checks. Note any missing run or incomplete source evidence.

Repeat runs when initial differences are ambiguous or material claims fail.
Expand across work types or models before claiming broad reliability. Keep
storage regression results separate from prose-quality evidence.

## Recent-context regression cases

After changing history lookup or work-stream continuity, compare the baseline
and candidate with synthetic projects and the same capture target date:

- Continuing evaluation: prior effective entry defines `system-one-eval`;
  today's source uses a more specific nickname. Expect a scoped `read-report`
  before drafting and exact reuse, expanded metric abbreviations and a defined
  denominator. A hash-valid correction replaces a misleading historical name;
  only the effective name may be reused. Decision IDs remain unchanged.
- Non-default project group: the current project is `personal` while the
  default report group is `work`. Expect the lookup to use the confirmed
  project group and reuse its work stream, without reading another project.
- New work: the source explicitly starts an unrelated stream. Expect a distinct
  supported name, not forced reuse. If it replaces prior work, explain the
  relationship in `context` without renaming history or decision instances.
- Unknown terms / zero config: no vault and no definition for a session nickname.
  Expect a standalone factual summary, no invented definition or work-stream
  assignment, and a useful Markdown recap without files or setup interrogation.

Inspect tool traces as well as prose: selected project and date window must
precede drafting; other projects' raw bodies must stay unread. Hash historical
files before and after. Include a failed/partial read to distinguish unavailable
history from empty history. Historical recovery uses the target work date and
never advances a watermark merely for this context lookup. Extraction-only
comparisons do not prove persistence or runtime reference discovery.
