---
name: vault-links
description: >-
  Use when scanning an Obsidian vault for broken wikilinks, orphan notes missing `up:`, or
  missing bidirectional backlinks in `related:` and previewing or applying safe backlink repairs.
  Do not use for frontmatter normalization (use vault-fix), writing daily notes (use vault-notes),
  or compiling periodic reviews (use vault-summary).
compatibility: Python 3.11+, obsidian-vault-factory CLI (install via uv tool install or run via uvx).
metadata:
  author: david-evaristo
  version: "0.1.0"
---

# `vault-links` — Wikilink Graph Auditing & Backlink Repair

Use this skill to inspect and preserve wikilink graph integrity across an Obsidian vault.

## Graph Rules

- `up:` — hierarchical parent link (must resolve to an existing target; missing `up:` flags an orphan).
- `daily.projects:` — unidirectional (keeps project notes free from dozens of date backlinks).
- `related:` — symmetric bidirectional (`A.related -> B` requires `B.related -> A`).
- `doc.projects -> [[project]]` — requires reciprocal `project.related -> [[doc]]`.
- Wikilinks inside fenced code blocks or inline code are ignored.

## Procedure

1. **Read-only graph scan:**
   ```bash
   obsidian-vault-factory links scan --all --vault <vault-path> --json
   obsidian-vault-factory links scan --note "<stem-or-rel-path>" --vault <vault-path> --schema <schema-path>
   ```

2. **Preview missing backlink insertions (`--dry-run` is default):**
   ```bash
   obsidian-vault-factory links fix --all --dry-run --vault <vault-path>
   obsidian-vault-factory links fix --note "<stem-or-rel-path>" --dry-run --vault <vault-path>
   ```

3. **Apply approved backlink fixes:**
   ```bash
   obsidian-vault-factory links fix --all --date YYYY-MM-DD --apply --vault <vault-path>
   ```

## Rules

- Never guess replacements for broken links automatically; report them for user confirmation.
- Never auto-commit vault changes.
