# Weekly Audience-facing PPT Mode Markdown Template

Use only for explicit **slides** mode, after the slides contract.

The Markdown is the audience-facing semantic presentation. It must read like
candidate slide content, not an analysis form, Storyboard, or Production Brief.
A PPT maker may choose visual translation but may not research the vault,
invent semantics, or re-decide the argument.

Keep internal semantic groups, cognitive roles, source packets, and template
mapping out of the public document.

## Deck

```markdown
# {YYYY-WNN} Weekly Review

**汇报场景：** {primary audience · occasion; duration only when supplied}
**需要形成的理解或行动：** {one audience understanding, action, or decision}

---

## Slide 1｜{evidence-bounded conclusion the audience should retain}

{The minimum grounded facts, comparison, relationship, number, risk, or gate
that visibly proves the title. Use plain audience-facing wording.}

---

## Slide 2｜{next supported claim in the cumulative argument}

{Presentation content that answers the question raised by the prior page or
creates the need for the next decision.}

---

## Slide N｜{decision or action claim, when the communication job requires one;
otherwise the last supporting claim}

{The bounded implication, and the recorded next gate when one exists.}

---

## Slide N+1｜下周计划围绕{goal or remaining gate}收口

{Confirmed commitments and proposed items, each with recorded owner, date, and
closure criterion when they exist; items without a recorded criterion or date
stay explicitly uncriterioned or undated. Required for the default
same-department weekly-meeting deck; adapt only when explicit framing changes
the communication job.}
```

For a single selected goal, use the sequence above directly and do not add an
overview. For multiple independent selected goals, replace Slide 1 with a
grounded weekly goal map:

```markdown
## Slide 1｜{evidence-bounded weekly judgment across independent lanes}

| 工作主线 | 本周变化 | 当前边界 |
|---|---|---|
| {lane A} | {result or choice} | {state and gate} |
| {lane B} | {result or choice} | {state and gate} |
```

This is not an agenda; keep lane pages contiguous and group the next-week plan
by lane.

A neutral complete page showing the layer division:

```markdown
## Slide 4｜导出文件新增来源索引，两个真实样本完成一致性核对

每条导出记录带 source_refs（来源文档号＋段落序号），由最终绑定关系生成、
去重排序；无来源记录保留空列表。

- 两个真实样本共 22 条记录、57 条来源引用，回验与导出字节一致；
- 字段值为文件内原文，例如 {"doc": 12, "para": 3}。

使用方已确认两个样本可直接用于溯源（确认来自对接人转述，验收报告未读）；
字段命名语义仍需对方数据组人工确认。

> 备注：正文保留理解变化所需的结论、证据与限制；协议全量字段与逐样本数字
> 由讲者掌握（内部记录）。
```

The body keeps the claim, must-see evidence, and misleading-if-removed limits;
the note carries supplements; sources and reconciliation stay in internal
records. Illustrative only, not a required domain.

The example shows a claim sequence, not a required page count. A produced deck
contains only pages that survive Result Selection and deletion review. Unusual
length triggers compression review rather than a numeric failure. When no
candidate survives, return an evidence-insufficient empty state instead of an
empty deck.

## Content Rules

- **Framing & lanes:** one primary audience and deck job (default:
  same-department colleagues, no invented duration); preserve independent goal
  lanes without forcing a shared goal. Show the work goal before actions, and
  keep this week's change ahead of background; single-goal decks start directly
  with the result (no overview), while multi-goal decks open with Slide 1's
  grounded goal map and keep lane pages contiguous.
- **Claims & titles:** write every slide title as a supported presenter-ready
  claim proved by its body. Keep one primary claim per slide, embed scope and
  verification limits inline beside the claim per `reporting-narrative-contract.md`,
  and keep the five truth layers (`recorded intent`, `implemented structure`,
  `tested behavior`, `observed effect`, `target design`) distinct.
- **Mechanism & visuals:** include branches, fallbacks, invariants, or
  alternatives only where needed for the audience to follow or decide on that
  page. State the concept in plain language before any diagram, choose visuals
  from the contract's representation table (preferring text when clearer), and
  combine complementary evidence on one page without implying unproved causality.
- **Split & layering:** merge design rationale and mechanism onto one page
  unless both claims carry independent evidence and mechanism builds on the
  first premise. Body holds conclusion, must-see evidence, and
  misleading-if-removed limits; speaker notes hold supplements and source hints;
  sources and reconciliation stay internal (no Evidence Appendix or provenance
  table in the deck).
- **Next-week plan:** end the default weekly-meeting deck with confirmed vs.
  proposed items using only recorded owners, dates, and closure criteria
  (marking missing ones explicitly and keeping undated items undated), grouped
  by existing lanes.

## Forbidden Public Sections

Do not emit public `Story`, cognitive-role, or analysis-field scaffolding;
`Audience takeaway`, `Recommended visual form`, `Page composition`, `On-slide
copy`, `Production constraints`, or page-level `Source Grounding Packet`
sections; `intended_takeaway` or `supported_claim` field names; or layout,
typography, color, card, template-map, or drawing instructions.

## Template-native Production

An explicitly requested editable PPTX follows the contract's optional
template-native rules: keep the public Markdown unchanged, map internally to
real source slides, preserve native typography and structure, and write a
versioned copy.

## Preflight

1. Give only the Markdown to a fresh member of the target audience. They must
   state the work goal, thesis, confidence boundary, and requested action
   without additional project research.
2. Check every title against its body. Unsupported certainty, topic-only titles,
   or evidence that does not prove the title fail.
3. Remove each page in turn. If decision, understanding, and confidence
   remain unchanged, merge, move, or delete it.
4. Read the deck end to end: the cumulative argument advances without
   repetition that adds no understanding, action, or confidence, and adjacent
   slides within the same goal lane justify each other (connectable via
   `because`, `although`, or `therefore`, not a heading-driven list; reorder or
   merge within that lane if not, while keeping independent goal-lane boundaries
   separate without forcing a cross-lane connector or merging lanes). Read every
   slide title and lead line aloud—cut clunky nested clauses, AI phrasing, or
   repeated identical sentence structures you would not say across a meeting
   table. When shortening copy to fit, keep concrete measurements and failure
   boundaries intact rather than smoothing them into abstract slogans. State
   words such as closed, accepted, or passed name their object, confirmer, and
   scope; worked examples are internally derivable from stated inputs, and
   illustrative-only examples are marked.
5. Remove each diagram in turn. If it only reformats prose, has an ungrounded
   node or edge, hides its boundary, or does not reduce understanding cost,
   delete it.
6. Give only the Markdown to a fresh maker: visual translation allowed; no
   research or semantic invention; fitting may shorten or remap copy without
   changing facts, evidence boundaries, or necessary limits; a needed split
   returns to content arrangement.
7. Check whether a colleague can explain the effect of each retained technical
   term or field group from the page. Verify examples against their inputs.
8. Recompute reported totals, ranges, means, medians, ratios and percentiles
   from available rows using the stated population and method. Round last.
   Match titles, text, visuals and notes. Reopen sources for conflicts. Remove
   unresolved summaries, keep reliable detail and name the gap. Distinguish
   design, offline tests, live-environment verification and production use.
9. For editable PPTX only, verify the current baseline, allowed changes,
   native editability, notes, versioned output and every rendered page.

After at most one bounded repair, do not emit a deck that still misses a
material goal lane, exposes implementation inventory or internal coverage
bookkeeping, or leaves the maker to invent core objects and relationships.
Return a non-slide `PPT Mode 未通过` result with the failure type, recoverable
facts and boundaries, and the options to provide grounding, confirm goal lanes,
choose a more capable model, or explicitly request Brief.
