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

Explain the week's actual change, variance, judgment, and next commitment. Never invent goals from activity or prior proposals.

## Mode & Required Reads
Precedence: `slides > quick > brief`. Always read `references/reporting-narrative-contract.md`.
- `quick`: conversation-only 1–7 bullets + at most 3 carried risks/decisions; no file write. Quick must not load analysis or templates.
- `brief` (default): read `references/weekly-analysis-contract.md` and `references/weekly-brief-template.md`; brief must not load slides rules or `references/slide-template.md`.
- `slides` (explicit weekly PPT only): read `references/weekly-analysis-contract.md`, `references/weekly-slides-contract.md`, and `references/slide-template.md` (do not write a Brief first).
  Only for explicit editable PPTX creation or revision, also read `references/weekly-pptx-contract.md`.

## Workflow
1. Default period: current Monday through today. Run `python <this-skill>/scripts/tracework_raw.py read-report --report weekly --cwd <project-root> --start YYYY-MM-DD --end YYYY-MM-DD` (add `--scope` only on explicit request). Honor `profile.weekly_mode` (`report` default vs `tech`). Write `{vault}/Work Diary/Weekly/{YYYY-WNN}.md` only for normal scoped vault runs (ask before overwriting unless requested).
2. Resolve goals from `project.commitments` first, then prior Weekly reports; account for every prior commitment.
3. Admit scoped conversation facts, then inspect uncovered git commits only for work absent from raw (`limited`). Never leak `raw:<slug>:<week>:<idx>` IDs into main prose.
4. When a vault-mode report confirms next-week commitments (`下周承诺`), persist via `python <this-skill>/scripts/tracework_raw.py upsert-commitments` (`source: "weekly_lock"`, `target_week: <next-ISO-week>`).
