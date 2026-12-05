# AGENTS.md

Tracework: scoped evidence-backed reporting plugin and CLI.
- Canonical sync & tests: `npm --prefix cli run copy-skills && npm --prefix cli run check-skills && npm --prefix cli test`
- Live schema & enums: `python3 scripts/tracework_raw.py schema`
- Keep the working tree clean; never mutate raw vault history during read commands.
