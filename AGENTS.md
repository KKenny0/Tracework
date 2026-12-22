# AGENTS.md

Tracework: scoped evidence-backed reporting plugin and CLI.
- Find shared sources in `cli/scripts/skill-copies.mjs`. Edit those sources or skill-specific files in `skills/`.
- Sync generated copies. Avoid manual edits to bundles or installed files.
- Canonical sync & tests: `npm --prefix cli run copy-skills && npm --prefix cli run check-skills && npm --prefix cli test`
- Live schema & enums: `python3 scripts/tracework_raw.py schema`
- Keep the working tree clean; never mutate raw vault history during read commands.
