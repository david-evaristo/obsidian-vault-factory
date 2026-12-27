---
name: vault-summary
description: >-
  Use when collecting daily engineering evidence (existing daily note, multi-repo git logs, and
  optional Antigravity session radar/transcripts with secret redaction) or generating weekly and
  monthly review notes from Schema v2.0 templates. Do not use for appending individual log lines
  (use vault-notes), fixing frontmatter (use vault-fix), or repairing wikilinks (use vault-links).
compatibility: Python 3.11+, obsidian-vault-factory CLI (install via uv tool install or run via uvx).
metadata:
  author: david-evaristo
  version: "0.1.0"
---

# `vault-summary` — Daily Collection & Periodic Reviews

Use this skill to close the day with verified evidence and generate structured weekly or monthly review notes.

## Commands

1. **Collect daily evidence (existing daily note + Git logs + optional Antigravity radar):**
   ```bash
   obsidian-vault-factory summary collect YYYY-MM-DD \
     --vault <vault-path> \
     --schema <schema-path> \
     --projects-root <projects-root> \
     --obsidian-root <obsidian-root> \
     --antigravity-dir <antigravity-dir>
   ```
   - Pass `--no-sessions` to skip the optional Antigravity session radar.
   - Pass `--json` for structured output containing individual section payloads.
   - Git discovery always includes the active vault when it is a Git repo, scans `--projects-root` (up to 2 levels, filtered by `project_subdirs` when configured), and scans extra vaults only when `vault_names` is configured.

2. **Selective redacted transcript lookup (optional Antigravity integration):**
   ```bash
   obsidian-vault-factory summary transcript <session-id-prefix> \
     --max-chars 600 \
     --antigravity-dir <antigravity-dir>
   ```
   - Automatically redacts all 11 secret patterns before printing.

3. **Generate weekly review skeleton:**
   ```bash
   obsidian-vault-factory summary weekly YYYY-Www \
     --vault <vault-path> \
     --projects-root <projects-root> \
     --obsidian-root <obsidian-root>
   ```
   - Add `--force` only when intentionally overwriting an existing review file.

4. **Generate monthly review skeleton:**
   ```bash
   obsidian-vault-factory summary monthly YYYY-MM \
     --vault <vault-path> \
     --projects-root <projects-root> \
     --obsidian-root <obsidian-root>
   ```
   - Add `--force` only when intentionally overwriting an existing review file.

## Rules

- `weekly` and `monthly` refuse to overwrite existing files unless `--force` is passed.
- Keep `summary:` concise (max 500 characters) and avoid raw log dumps.
- Append missing daily entries using `obsidian-vault-factory daily` (see `vault-notes`).
- Never auto-commit vault changes.
