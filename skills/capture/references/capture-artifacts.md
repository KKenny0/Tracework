# Capture Artifacts & Sync Suggestions

Cold-path reference. Read only when `capture_depth` is `deep` or when the session created or materially changed a durable artifact (such as `DESIGN.md`, `PLAN.md`, `AGENTS.md`, README, architecture docs, prompt/schema contracts, migration notes, or checklists).

## Artifact Context

Add `artifact_context` only when the session created or materially changed a durable artifact:

```json
"artifact_context": [
  {
    "artifact_path": "/absolute/path/to/artifact",
    "scope": "what this artifact governs",
    "delta": "what changed",
    "open_questions": ["unresolved artifact question"],
    "source_of_truth": ["path/to/implementation", "path/to/tests"]
  }
]
```

When `artifact_context` is present and a vault is configured, also include an artifact dossier in the `"artifacts"` payload array for `commit-capture` (or upsert through `<this-skill>/scripts/tracework_raw.py upsert-artifact`) unless `artifact_index.enabled` is false. The dossier should include enough `artifact_summary`, `source_entry_refs`, `last_seen`, `source_availability`, and `deletion_behavior` for a future agent to understand the artifact boundary. Do not copy full artifact content into the dossier.

For a design or architecture artifact that may later move or disappear, make the existing entry and dossier fields a compact recovery aid rather than a document backup. Preserve the goal or constraint, final choice and shortest rationale, core objects and relationships, material input/output/path/fallback, current-versus-target boundary, and remaining gate when known. Use `motivation`, `summary`, `impact`, `context`, `artifact_context`, and `artifact_summary`; do not add a second architecture schema. A dossier can support recorded intent and conceptual boundaries after deletion, but it cannot reconstruct exact topology or verify every document claim.

When a local document is synchronized to a durable cloud document, keep the last local path in the dossier and add a typed raw-entry source ref when the stable locator is known:

```json
{
  "type": "doc",
  "ref": "stable document or revision id",
  "url": "https://example.com/durable-document",
  "note": "Target design; not evidence of current implementation."
}
```

Use `deletion_behavior: "summary_remains_usable"` only when the digest is enough for later orientation. Use `source_required` when exact architecture, algorithm, or mechanism still depends on opening the source. If a `source_required` artifact has no durable path, commit, or remote locator, `commit-capture` emits a preservation warning in the Capture receipt before the user deletes the only local copy.

## Sync Suggestions

Add `sync_suggestions` when decisions, contract changes, prompt/schema changes, or durable intent artifacts may need human review (for example, `"Review DESIGN.md because the session changed a contract."`). A suggestion means "may need review", not "is stale" and not "apply this diff".
