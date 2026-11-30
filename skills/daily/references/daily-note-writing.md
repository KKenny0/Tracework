# Daily Note Writing Rules

Read the shared reporting narrative contract first. Prefer raw factual fields,
then admitted current conversation evidence, optional artifact navigation, and
uncovered git activity. Old reporting/carry_forward metadata is a hint, not
current truth. Merge one work-stream state change into one account; keep
independent work and conflicting claims separate.

## Short Body

Use the same short prose in conversation and vault output:

```markdown
#### 今日判断

{Most important supported state change in one or two sentences; add a remaining
 gate only when one is recorded.}

#### 必要进展

- **{project}**：{starting situation, decisive movement, current state and meaning;
  keep expected, unverified, conflict, or limited boundaries beside this claim.}

#### 下一道门

{Concrete next acceptance gate, decision, or escalation, only if supported.}

<details>
<summary>证据</summary>

- {project / source ref / recorded, verified, or limited; precise check boundary}

</details>
```

One supported change is enough. Omit empty sections. Cover meaningful secondary
work briefly; do not invent risks or next steps. Missing independent reports,
effect measurements, or root-cause details qualify the result; they are not new
required tasks. Omit `下一道门` when no gate is recorded. Git-only claims stay limited.
For each selected change, explain what behavior changed and the supported choice
or constraint that defines it before listing delivery status or checks. A feature
name plus a commit and test count is not that explanation. When stating an
eligibility rule, keep every condition and exception that changes which cases
qualify; otherwise give a bounded description, not an incomplete substitute
rule. Do not derive required order or dependencies from a list of open issues;
any suggested plan stays visibly proposed. Keep decisive scope and fallback
limits when shortening, without an implementation inventory. Re-read the body
alone before writing: one change's commit, push, or acceptance must not appear
to cover another change.
A reader should understand the day in about one minute per reporting group.
No fixed project labels or field list are required for new reports. Monthly
uses raw first and reads this prose only as prior editorial judgment.

For local/no-vault output, add `## YYYY.MM.DD · {scope}` and return in the
conversation. Label implicit local as unassigned, never work. Do not invent a
file path. An optional one-line cold-start hint may follow. For `all`, keep a
separate complete body per exact group, including a separate unassigned lane;
never rank or write a common judgment across groups.

## Protected Vault Update

Only the bundled merger writes Daily Note. It merges text; it does not generate
claims. Read the target bytes before drafting and obtain their SHA-256 (or
`missing` if absent). Save the bodies to a temporary UTF-8 JSON object mapping
exact reporting groups to Markdown. For `all`, include each actual group as a
key, never an `all` key. In combined output, start each body with a visible
`#### {group name}` heading. Do not include a date heading inside a body.

```bash
python <this-skill>/scripts/update_daily_note.py \
  --path <daily-note-path> --date YYYY-MM-DD \
  --bodies <temporary-bodies.json> --expected-file-hash <sha256-or-missing>
```

The merger owns one marked block per date and exact group. It checks the stored
body hash before replacement, preserves other blocks and outside bytes, checks
the whole-file snapshot before atomic replacement, and serializes its own
writers. On conflict (user edits, corrupt/duplicate markers, ambiguous legacy
date content, or concurrent changes), keep the original file and deliver the
prepared body as a conversation draft with the reason. Do not bypass protection,
repair markers, rehash user edits, or retry with a fresh hash to force a write.
Legacy checkbox and field-format history remains untouched. The optimistic
whole-file check cannot lock unrelated editors; if the user reports a concurrent
edit after writing, preserve both versions and resolve explicitly.

## IM / Standup Snippet (After Vault Write)

When a vault write succeeds, return the saved file path confirmation together
with a copy-paste-ready **IM / Standup snippet** in the conversation (3–5 lines
of plain Markdown without HTML `<details>` tags) so the user can paste it directly
into Feishu / WeCom / Slack:

```markdown
**{YYYY.MM.DD} 日报（{scope}）**
- **今日判断**：{1-sentence daily judgment}
- **必要进展**：{1–2 concise project/stream advances with boundary}
- **下一道门**：{next gate or omit if none recorded}
```

Keep the protected `Daily Note.md` block unchanged (`#### 今日判断 / #### 必要进展 / #### 下一道门` and `<details><summary>证据</summary>`).
