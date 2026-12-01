# Weekly Management Brief Template

Use for **brief** mode (`/tracework:weekly`, `写周报`, default weekly); for
**slides**, project through `slide-template.md`. Follow
`reporting-narrative-contract.md` (including inline concrete limits rather than
boilerplate disclaimers).

Honor `profile.weekly_mode`:
- `report` (default): manager/stakeholder-oriented brief focusing on goal
  state, decision meaning, and remaining gates; compact prose is default.
- `tech`: engineering/tech-lead brief keeping the same truth boundaries and
  appendix ledgers while admitting deeper mechanism detail, architecture
  trade-off rationale, and Change Explanation Cards (`Before/After` or mechanism
  view) when they clarify technical design choices for peers.

When coverage is thin or git-only, keep sections short and mark affected arcs
`limited`. Keep in the body only what survives the deletion test (changes
judgment, action, or confidence); route accounting, coverage, and provenance to
the appendix. For no-vault or local first-run conversation output, use the same
five-section shape, mark unassigned local repos `local` (never `work`), and
use `下周承诺` only for supported next-week timing.

```markdown
# YYYY-WNN 工作汇报

**日期：** YYYY-MM-DD ~ YYYY-MM-DD
**范围：** work | personal | all

## 本周目标与判断

{State the confirmed goal, inferred direction with its boundary, or
`目标未记录`. Then give one repeatable judgment covering actual change,
material variance, current decision, and largest remaining gate.}

## 关键推进

### {conclusion-led management change}

- **实际变化：** {observable behavior or result, including a supported decisive choice}
- **管理意义：** {why it changes the goal state or management judgment, if supported}
- **剩余门槛：** {recorded unresolved acceptance condition, only when one exists}

Omit unsupported lines. Missing effect measurements qualify the result; they do
not create unfinished tasks or acceptance gates. Keep material check, sample,
and acceptance limits beside the claim, including recorded or verified results.
Detailed provenance stays in the appendix. Repeat only when another independent
change survives the deletion test. Activities proving one conclusion stay together.

When admitted by **Change Explanation Card Projection** in
`weekly-analysis-contract.md`, replace that result's three-line block with:

```markdown
### {conclusion-led state change}

{one primary visual: Markdown Before/After table, diff fence, Mermaid
Before/After subgraphs, aligned text trace, or no visual}

**问题：** {evidenced constraint or root cause}

**方案：** {intervention actually chosen and performed}

**形成的变化：** {current observable state and management meaning}

**证据与边界：** {verified | recorded | limited} · {remaining gate}
```

Before and After compare the same object and axis; After is actual at the
weekly cutoff. Put proposed designs outside After and label them
`target / not implemented`. Use at most one primary visual. If the card fails
the deletion test, the problem lacks evidence, or plain text is clearer, use
the compact result above. Do not turn portfolio rows into cards.

## 偏差与决策

- **{blocked | replanned | unplanned | decision | support}:** {only the
  information whose removal would change judgment, action, or confidence}

When none exists, write `本周没有需要升级的重要偏差、决策或协作事项。`

## 后续安排

- **{recorded next action or plan}:** {recorded timing and closure criterion,
  or explicitly not recorded} · {confirmed | proposed}

Use `下周承诺` instead only when the listed timing is supported as next week;
mark proposals visibly and do not imply their timing was confirmed. Undated
agreed actions remain undated; this-week deadlines do not become next-week
promises. Keep parallel plans parallel. Do not add acceptance requirements to
fill this section. A suggested extra criterion is separately `proposed`.
Do not force a count. A report proposal stays `proposed` until explicitly confirmed.

---

## 附录

### 目标与上期事项账本

| 事项 | 来源与性质 | 本周状态 | 收口条件或原因 |
|------|------------|----------|----------------|
| {goal or prior item} | {source} · {confirmed | inferred | unknown} · {confirmed | proposed} | {met | advanced | blocked | replanned | not_started} | {criterion or reason} |

Include every goal and every prior-period item. For a rejected or unapproved
suggestion, retain its proposed origin and recorded disposition without forcing
a goal status; rejection is not `replanned`. A missing completion record does
not prove `not_started`. Omit prior rows only when no previous Weekly item exists.

### 工作组合

| 工作主线 | 状态 | 本周形成的变化 | 与目标关系 | 需要关注 |
|----------|------|----------------|------------|----------|
| {stream} | {status} | {bounded change} | {goal / unplanned / portfolio} | {gate or none} |

Every meaningful stream must appear in the body or this ledger.

### 主张—证据与覆盖边界

| 正文主张 | 紧凑证据 | 证据边界与缺口 |
|----------|----------|----------------|
| {body claim} | {source type + stable reference} | {verified | recorded | limited; remaining gap} |

- **Scope：** {partition and excluded lanes}
- **Coverage：** {raw coverage and bounded git fallback}
```

For `all`, write two complete group sections, such as `公司工作` and
`个人项目`. Each group gets its own body and appendix so work output can be
extracted without personal references.

## Brief Quality Gate

- Each group has one weekly judgment; body alone reconstructs goal state,
  actual change, material variance, decision/support, next commitment, and
  confidence boundary, with every block surviving counterfactual deletion.
- Every goal states source, confidence, status, and closure criterion (inferred
  or unknown goals stay qualified); every prior commitment is accounted for and
  proposals remain `proposed`.
- Every material change is goal-linked, explicitly unplanned, or in the
  portfolio; replanned work retains prior direction, trigger, reason, and new
  direction.
- Next commitments keep recorded closure criteria (or note absence); new
  criteria stay separate `proposed` items.
- Body stays free of source paths, commit lists, evidence index, and tables
  (except one Before/After table inside an admitted Change Explanation Card);
  appendix ledgers avoid repeating body prose.
- Simple results stay text-only; `tech` mode or admitted Change Explanation Cards
  use at most one lightweight visual where it clarifies mechanism or design choices.
