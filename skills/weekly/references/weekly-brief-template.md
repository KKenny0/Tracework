# Weekly Brief Template

Use for **brief** mode (`report` default; `tech` may use Change Explanation Cards per `weekly-analysis-contract.md`). Keep body blocks minimal (deletion test) and avoid repeating body prose in the appendix. For `all`, repeat complete sections per exact group; label unassigned repos `local` (never `work`).

```markdown
# YYYY-WNN 工作汇报

**日期：** YYYY-MM-DD ~ YYYY-MM-DD
**范围：** work | personal | all

## 本周目标与判断
{Confirmed/inferred goal or `目标未记录`. One judgment: actual change, variance, current decision, largest remaining gate.}

## 关键推进
### {conclusion-led change}
- **实际变化：** {observable delta + decisive choice, with inline verification/sample limits}
- **管理意义：** {why it matters to goal/decision, if supported}
- **剩余门槛：** {recorded gate, omit if none}

(When admitted by **Change Explanation Card Projection** in `weekly-analysis-contract.md`, e.g. `tech` mode, replace the 3 bullets above with:)

### {conclusion-led state change}
{one primary visual: Before/After table, diff fence, Mermaid Before/After subgraphs, aligned text trace, or text only}
**问题：** {evidenced constraint or root cause}
**方案：** {intervention actually chosen and performed}
**形成的变化：** {current observable state and management meaning}
**证据与边界：** {verified | recorded | limited} · {remaining gate}

## 偏差与决策
- **{blocked | replanned | unplanned | decision | support}:** {only if removing changes judgment/action/confidence; else `本周没有需要升级的重要偏差、决策或协作事项。`}

## 后续安排
- **{action}:** {recorded timing & closure criterion, or explicitly not recorded} · {confirmed | proposed}
(Use `下周承诺` only when timing is explicitly next week; keep proposals marked `proposed`.)

---
## 附录
### 账本与工作组合
| 类别 / 主线 | 来源或状态 | 关键边界 / 收口条件 |
|---|---|---|
(List every goal, prior commitment, and non-headline stream concisely without rewriting body prose.)

### 主张—证据与覆盖
| 正文主张 | 证据来源与级别 |
|---|---|
- **Scope：** {partition}
- **Coverage：** {raw days and bounded git fallback}
```
