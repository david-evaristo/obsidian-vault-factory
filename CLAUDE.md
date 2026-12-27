# CLAUDE.md — `obsidian-vault-factory`

Guide for AI coding agents working inside the `obsidian-vault-factory` repository.

## Project Overview

- **Type:** `cli-plugin` (Python CLI + portable multi-skill Agent Plugin, no MCP server).
- **Language rule:** Everything in this repository (code, comments, docstrings, tests, schemas, docs, plugin, skills) must remain **100% English**. Personal localized vault conventions belong in external `<vault>/.vault-factory/schema.json` presets.
- **No hardcoded local paths:** Never commit absolute machine paths or personal workspace defaults.

## Commands

```bash
uv sync --extra dev
uv run pytest --cov=obsidian_vault_factory --cov-report=term-missing
uv run ruff check .
uv run mypy src
uv run bandit -c pyproject.toml -r src
uv build
agy plugin validate --strict .
```

## Architecture

- `src/obsidian_vault_factory/schemas/` — Bundled Schema v2.0 presets (`default_schema.json`, `minimal_schema.json`).
- `src/obsidian_vault_factory/core/` — Pure domain logic:
  - `config.py` — Precedence-based vault/schema/runtime resolution and Schema v2.0 section accessors.
  - `locking.py` — Cross-platform stdlib file lock (`fcntl` / `msvcrt`) scoped by vault root SHA-256 hash.
  - `markdown_model.py` — Safe YAML frontmatter splitting, canonical ordering, and code-stripped wikilink/H2 extraction.
  - `secrets.py` — 11 secret detection and redaction regex patterns.
  - `vault_paths.py` — Schema-driven daily/weekly/monthly path resolution.
  - `vault_indexer.py` — Vault indexer that always skips dot-prefixed hidden directories.
  - `schema_validator.py` — Schema matching and `validate_note_text()` / `validate_note()`.
  - `link_rules.py` — Graph and bidirectional backlink scanner.
- `src/obsidian_vault_factory/services/` — Orchestration (`init_vault.py`, `notes.py`, `fixer.py`, `links.py`, `summary.py`).
- `src/obsidian_vault_factory/cli.py` — Unified `argparse` CLI (`obsidian-vault-factory`).
- `plugin.json`, `assets/logo.svg`, `rules/AGENTS.md`, `skills/vault-*/SKILL.md` — Portable multi-skill plugin bundle.

## Environment Variables

| Variable | Purpose |
|---|---|
| `OVF_VAULT_PATH` | Default Obsidian vault root (fallback: `DEV_HUB_PATH`, `VAULT_PATH`, cwd) |
| `OVF_SCHEMA_PATH` | Explicit Schema v2.0 JSON file path |
| `OVF_PROJECTS_ROOT` | Optional root scanned for Git repositories (fallback: `PROJECTS_ROOT`) |
| `OVF_OBSIDIAN_ROOT` | Optional root for extra vaults (fallback: `OBSIDIAN_ROOT`) |
| `OVF_PROJECT_SUBDIRS` | Comma-separated subdirectories under `projects_root` |
| `OVF_VAULT_NAMES` | Comma-separated extra vault names under `obsidian_root` |
| `OVF_ANTIGRAVITY_DIR` | Optional Antigravity CLI data directory |

## Guardrails

- Keep `tests/` fast and offline by default; mark any live-vault test with `@pytest.mark.integration`.
- Keep zero `sys.path` or `importlib.util.spec_from_file_location` hacks in `src/` and `tests/`.
- Keep 100% flag parity between `cli.py` (`add_argument`) and `skills/*/SKILL.md`.
