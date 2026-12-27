---
name: vault-notes
description: >-
  Use when creating, updating, initializing, or safely appending entries to Obsidian vault notes
  (daily logs, docs, projects, or dashboards) using Schema v2.0 validation, cross-platform file
  locking, and secret blocking. Do not use for bulk frontmatter normalization (use vault-fix),
  wikilink graph repair (use vault-links), or periodic review generation (use vault-summary).
compatibility: Python 3.11+, obsidian-vault-factory CLI (install via uv tool install or run via uvx).
metadata:
  author: david-evaristo
  version: "0.1.0"
---

# `vault-notes` — Validated Vault Writes & Daily Logging

Use this skill whenever creating or updating notes inside an Obsidian vault configured via `OVF_VAULT_PATH` or `--vault`.

## Commands

1. **Initialize a vault preset (`.vault-factory/schema.json`):**
   ```bash
   obsidian-vault-factory init --preset default --vault <vault-path>
   obsidian-vault-factory init --preset minimal --force --vault <vault-path>
   ```
   - `--preset`: `default` (generic English vault layout) or `minimal` (base frontmatter, secrets, and links only).
   - `--force`: overwrite an existing `.vault-factory/schema.json`.

2. **Safe concurrent append to the daily note (cross-platform lock + idempotency + secret blocking):**
   ```bash
   obsidian-vault-factory daily \
     --date YYYY-MM-DD \
     --project "[[project-name]]" \
     --focus "Optional focus checkbox item" \
     --highlight "Optional short highlight synced to frontmatter" \
     --log "**[scope]** Summary of completed work" \
     --decision "**[scope]** *Initial idea:* ... -> *Analysis:* ... -> *Result:* ..." \
     --machine "Optional host/backup note" \
     --pending "Optional carry-over task"
   ```
   - Optional flags: `--redact` (replace detected secrets with `[REDACTED]` instead of blocking — only after explicit user confirmation), `--vault <path>`, `--schema <path>`, `--json`.
   - Creates the daily note from the configured template (or Schema v2.0 fallback) when missing.
   - Syncs frontmatter `highlights:` from the configured focus section plus explicit `--highlight` entries.

3. **Post-save validation (mandatory after manual edits):**
   ```bash
   obsidian-vault-factory sync "<relative-or-absolute-note-path>" --vault <vault-path> --schema <schema-path>
   ```

4. **Read-only compliance & secret audit:**
   ```bash
   obsidian-vault-factory check --all --vault <vault-path> --json
   obsidian-vault-factory check "<file-or-dir>" --vault <vault-path>
   ```

## Rules

- Preserve `permalink:` and `aliases:` on existing notes.
- Never write secrets, tokens, cookies, API keys, or `.env` values into the vault.
- Never auto-commit vault repositories from another project session.
