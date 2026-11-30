---
name: weekly
description: >
  Generate a workplace-facing weekly report from Tracework raw entries, using
  git only as limited fallback coverage. Supports work, personal, and private
  all-project scopes. Three modes: quick conversation review ("这周做了啥",
  "周报简版", "quick weekly", "本周概要"), default Markdown brief ("写周报",
  "周报", "/tracework:weekly", "weekly brief", "本周总结", "weekly report"),
  and PPT-ready Markdown Deck only when weekly PPT is explicit ("weekly PPT", "周报 PPT",
  "weekly slides", "演示大纲"). Do not use for daily notes, generic slide
  decks, or single-commit analysis.
---

# Tracework Weekly

Explain the week’s actual change, variance, judgment and next commitment.
Never invent goals from activity or a previous report’s proposals.

## Mode and Required Reads

Resolve mode first. Conflicting explicit cues: slides > quick > brief.

| Mode | Request | Read after this entry and shared contract | Output |
| --- | --- | --- | --- |
| quick | 这周做了啥, 周报简版, quick weekly, 本周概要 | Nothing else by default | Conversation only |
| brief | 写周报, 周报, /tracework:weekly, weekly brief, 本周总结, weekly report | `references/weekly-analysis-contract.md`, `references/weekly-brief-template.md` | Markdown brief |
| slides | weekly PPT, 周报 PPT, weekly slides, 演示大纲 | `references/weekly-analysis-contract.md`, `references/weekly-slides-contract.md`, `references/slide-template.md` | PPT-ready Markdown Deck |

Always read `references/reporting-narrative-contract.md`. Default paths: Quick must not load analysis or templates;
brief must not load slides rules or the slide template; slides does not load the
brief template. Bare PPT/slides selects this mode only within a weekly request.

## Resolve Range, Scope, and Target

- Default period: current Monday through today.
- Run `read-report --report weekly` with target dates; add `--scope` only for
  explicit user choice. Apply scope-before-selection rules to every input and
  appendix. Implicit-local stays current-project-only, conversation-only and
  unassigned. Keep all groups separate.
- Default brief/slides path: `{vault}/Work Diary/Weekly/{YYYY-WNN}.md`. Honor
  `profile.weekly_mode` (`report` default vs `tech` engineering brief). Only
  normal scoped vault runs write files; ask before overwriting unless requested.

## Evidence Workflow

1. Use `read-report --report weekly` facts, `commitments`, states,
   `unscanned_sessions`, and diagnostics. Partial coverage defaults to a
   conversation draft.
2. When `unscanned_sessions` is non-empty, notify the user before finalizing a
   thin/`limited` report or offer `tracework_sessions.py list-period`.
3. Admit scoped conversation facts.
4. For brief/slides, resolve goals and prior commitments from `project.commitments`
   first, then previous Weekly Markdown reports (`confirmed` vs `proposed`).
5. Check uncovered git activity (`limited`); return coverage gap if empty.

## Quick

Write one to seven concise bullets grounded in recorded changes, plus at most
three carried-forward lines for material risks or unresolved decisions. One
valid change is enough. No goal question, slide candidates, diagrams, or file
write. Include claim boundaries and a short coverage note when material.

## Brief and Slides

Follow the analysis contract for goal resolution, prior commitment accounting,
work-stream merging, variance, portfolio coverage and evidence. Ask at most once
only when an unknown goal changes selection or judgment. Keep unrelated goal
lanes separate. Brief applies Brief Projection and its template; Slides branches
before manager ranking to apply Result Selection, selected-source reopen, and
the slide template without producing a Brief first.

## Shared Gate

Account for every prior commitment and replan; proposals remain proposals. When
a vault-mode Weekly report delivers confirmed next-week commitments (`下周承诺`),
persist them via `tracework_raw.py upsert-commitments` (`source: "weekly_lock"`,
`target_week: <next-ISO-week>`). Return paths and coverage, or conversation output.
