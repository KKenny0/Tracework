# Capture Operations (Cold-Path Reference)

Cold-path reference. Read only for zero-config mode (no vault), helper failures or timeouts, verbose recap output, low-level single-surface subcommands, or Stop hook troubleshooting. Normal vault-mode capture runs `prepare-capture` and `commit-capture` directly from `SKILL.md` and outputs `formatted_receipt` without reading this file.

## Helper Resilience

The `tracework_raw.py` helper is the canonical write path, but capture must not fail when the helper is unreachable:

1. Helper timeout: if `prepare-capture`, `resolve-config`, or `commit-capture` takes more than 10 seconds, briefly report the timeout and fall back to Markdown output.
2. Helper missing: if the script file is not found, briefly report the missing helper and fall back to Markdown output.
3. Parse errors: if the helper returns non-JSON, fall back to Markdown output and report the error to the user.
4. Write errors: if `commit-capture` or `append-entry` fails with a disk or permission error, keep the temp payload file for debugging, report the specific error, and fall back to Markdown output.

In all fallback cases, the Markdown output is the primary deliverable. Helper failures must not be silent.

Config resolution order:

| Priority | Location | Scope |
|---|---|---|
| 1 | `.tracework/config.yaml` | Project-level override |
| 2 | `~/.tracework/config.yaml` | Global default |

Each helper call requires JSON to be on disk as a file (written via the Write tool, never bash heredoc, pipe, or redirect); scripts read `--payload`, `--entry`, `--artifact`, or `--commitments` paths, not stdin.

## Markdown Fallback (Zero-Config or Helper Failure)

Use this template in zero-config mode or helper-failure fallback. Zero-config mode needs no vault receipt because the Markdown recap is the deliverable:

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

After the final entry in zero-config mode only, append one soft upgrade line:

```text
可选：配置 knowledge vault 后可跨天累计，并在日报、周报和月报 中复用。`/tracework:cold-start-interview`
```

Do not imply capture failed without a vault.

## Verbose Vault Output

Default vault-mode replies print `formatted_receipt` from `commit-capture` (about six lines or fewer) and do not dump transcript bodies. Only when the user asks for verbose output ("verbose", "show recap", "展开总结") or when debugging a write issue, include the fuller confirmation and Markdown recap after the receipt:

```text
记录了 {N} 条变更 -> {slug} ({week})
  写入: {vault}/raw/weeks/{week}/{slug}.json
  - [{archetype}/{type}] {summary}
```

## Low-Level Subcommands (Targeted Operations)

Use these single-surface helpers for Capture Day (`--date YYYY-MM-DD` historical writes), explicit corrections, or standalone Weekly commitment locking:

- Resolve config: `python <this-skill>/scripts/tracework_raw.py resolve-config --cwd "$PWD"`
- Append entries: write `{project}/.tracework/tmp-entry.json` via the Write tool, then run:
  ```bash
  python <this-skill>/scripts/tracework_raw.py append-entry \
    --entry .tracework/tmp-entry.json \
    --cwd "$PWD"
  ```
- Upsert artifact dossier: write `{project}/.tracework/tmp-artifact.json`, then run:
  ```bash
  python <this-skill>/scripts/tracework_raw.py upsert-artifact \
    --artifact .tracework/tmp-artifact.json \
    --cwd "$PWD"
  ```
- Upsert commitments: write `{project}/.tracework/tmp-commitments.json`, then run:
  ```bash
  python <this-skill>/scripts/tracework_raw.py upsert-commitments \
    --commitments .tracework/tmp-commitments.json \
    --cwd "$PWD"
  ```
- Register project: `python <this-skill>/scripts/tracework_raw.py register-project --cwd "$PWD"` (add `--no-path --slug <slug> --reporting-group <group>` for a repo-less planning project)

Delete temporary JSON files after each low-level call succeeds; keep them for debugging and fall back to Markdown on failure.

## Session Index Hook

The installed Tracework plugin bundles a cross-runtime `Stop` hook. It does not invoke a skill, call a model, read transcript content, or write raw entries. When `session_scan.enabled: true`, it records only session id, runtime, cwd history, transcript pointer, and observation timestamps under `~/.tracework/session-index/`.

- Recommended default in global config is `session_scan.enabled: true` (`retention_days: 30`); setting `enabled: false` or omitting it makes the hook a no-op.
- Codex requires the user to review and trust the bundled command hook.
- Claude and Codex may disable hooks through host or organization policy.
- Missing config, missing transcript pointers, or helper failures leave the session unchanged and never block Stop.

Transcript content is read only after the user invokes Capture Day (which merges
Stop-hook manifests with built-in read-only metadata discovery for Claude Code
and Codex plus an uncovered Git commit radar across registered projects, gated
by scope classification and user confirmation). Manual session-end capture and
checkpoint capture remain independent of this index.
