---
name: vault-fix
description: >-
  Use when auditing or normalizing Obsidian vault YAML frontmatter, canonical field order,
  scalar-to-list conversions, wikilink formatting, or missing required H2 sections with safe
  in-memory dry-run previews. Do not use for writing new daily entries (use vault-notes),
  repairing missing backlinks across notes (use vault-links), or generating weekly/monthly
  reviews (use vault-summary).
compatibility: Python 3.11+, obsidian-vault-factory CLI (install via uv tool install or run via uvx).
metadata:
  author: david-evaristo
  version: "0.1.0"
---

# `vault-fix` — Safe Frontmatter & Section Normalization

Use this skill to fix unambiguous schema deviations across an Obsidian vault while preserving custom content and identifiers.

## Procedure

1. **Always preview with `--dry-run` first** (validates simulated output in memory without touching disk):
   ```bash
   obsidian-vault-factory fix --all --dry-run --vault <vault-path>
   obsidian-vault-factory fix "<file-or-dir>" --dry-run --vault <vault-path> --schema <schema-path> --json
   ```

2. **Apply unambiguous fixes once reviewed:**
   ```bash
   obsidian-vault-factory fix "<file-or-dir>" --vault <vault-path>
   obsidian-vault-factory fix --all --vault <vault-path>
   ```

3. **Confirm full compliance afterwards:**
   ```bash
   obsidian-vault-factory check --all --vault <vault-path>
   ```

## Rules

- Never invent missing semantic fields (such as titles, repos, or branches); report remaining `unresolved` items for human review.
- Always preserve `permalink:` and `aliases:`.
- Dot-prefixed hidden directories (such as `.git`, `.obsidian`, `.pytest_cache`, `.vault-factory`), configured `ignored_dirs`, and `ignored_files` are skipped automatically.
- Never auto-commit vault changes.
