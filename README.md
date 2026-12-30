<p align="center">
  <img src="https://raw.githubusercontent.com/david-evaristo/obsidian-vault-factory/main/assets/logo.svg" alt="Obsidian Vault Factory logo" width="96" height="96" />
</p>

<h1 align="center">Obsidian Vault Factory</h1>

<p align="center">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white" />
  <img alt="License MIT" src="https://img.shields.io/badge/license-MIT-green" />
  <img alt="Ruff" src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json" />
  <a href="https://github.com/david-evaristo/obsidian-vault-factory/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/david-evaristo/obsidian-vault-factory/actions/workflows/ci.yml/badge.svg" /></a>
  <a href="https://pypi.org/project/obsidian-vault-factory/"><img alt="PyPI" src="https://img.shields.io/pypi/v/obsidian-vault-factory?logo=pypi&logoColor=white" /></a>
  <a href="https://github.com/david-evaristo/obsidian-vault-factory/releases"><img alt="Release" src="https://img.shields.io/github/v/release/david-evaristo/obsidian-vault-factory?color=7C3AED" /></a>
</p>

<p align="center">
  <strong>Schema-driven CLI and multi-skill agent plugin for safe, validated Obsidian vault automation.</strong>
</p>

<p align="center">
  <a href="#overview">Overview</a> •
  <a href="#architecture">Architecture</a> •
  <a href="#quickstart">Quickstart</a> •
  <a href="#cli-reference">CLI Reference</a> •
  <a href="#security-architecture">Security</a> •
  <a href="#configuration">Configuration</a> •
  <a href="#plugin--skills">Plugin & Skills</a> •
  <a href="#development">Development</a> •
  <a href="#license">License</a>
</p>

---

## Overview

`obsidian-vault-factory` turns an Obsidian vault into a deterministic, agent-safe knowledge system with zero external services or databases. It combines a single **Schema v2.0** preset file (`.vault-factory/schema.json`) with a lightweight Python CLI (only `PyYAML` required) and four on-demand agent skills.

### Key Features

- **Unified Schema v2.0 presets:** Configure validation rules, folder layout, daily/review headings, placeholders, and Git discovery in a single `.vault-factory/schema.json` file (backward-compatible with v1.1 schemas).
- **100% English engine + localized vault support:** Keep code, CLI, tests, and plugins in English while running personal or team vaults in any language via an external preset.
- **Safe concurrent daily logging:** Cross-platform stdlib file locking (`fcntl.flock` on POSIX, `msvcrt.locking` on Windows) scoped per vault root hash, atomic writes, idempotency, and automatic `highlights:` syncing.
- **Secret blocking & redaction:** 11 regex patterns block writes by default (or redact with `--redact` when explicitly confirmed), and session transcript extraction always redacts secrets.
- **In-memory dry-run normalization:** `fix --dry-run` validates the *simulated* rendered note in memory without touching disk.
- **Wikilink graph auditing:** Enforces hierarchical `up:`, symmetric `related:`, and `doc.projects -> project.related` rules while keeping `daily.projects:` unidirectional and ignoring code blocks.
- **Multi-repo summaries & reviews:** Collects evidence across the active vault, optional project roots, and optional Antigravity session metadata (graceful degradation + `--no-sessions`) to generate weekly and monthly reviews.

## Architecture

```mermaid
flowchart LR
    Agent["Coding Agent / Terminal"] --> Plugin["Plugin & Skills\n(vault-notes / fix / links / summary)"]
    Plugin --> CLI["obsidian-vault-factory CLI\n(src/obsidian_vault_factory/cli.py)"]
    CLI --> Config["Schema v2.0 & Config Resolver\n(core/config.py)"]
    Config --> Preset[".vault-factory/schema.json\n(or built-in default/minimal)"]
    CLI --> Services["Services\n(init, notes, fixer, links, summary)"]
    Services --> Core["Pure Domain Core\n(markdown, validator, indexer, links, secrets, lock)"]
    Core --> Vault["Obsidian Vault\n(Markdown + YAML Frontmatter)"]
    Services --> Git["Local Git Repositories\n(read-only git log)"]
    Services --> Agy["Optional Antigravity Dir\n(metadata + redacted transcripts)"]
```

The domain logic is isolated under `src/obsidian_vault_factory/core/`, allowing a thin `FastMCP` wrapper to be added in the future if non-shell clients or MCP registries become a goal.

## Quickstart

Install the CLI globally with `uv` (recommended):

```bash
uv tool install obsidian-vault-factory
obsidian-vault-factory --help
```

Or run without installing via `uvx`:

```bash
uvx obsidian-vault-factory check --all --vault /path/to/your-vault
```

Initialize a vault preset:

```bash
obsidian-vault-factory init --preset default --vault /path/to/your-vault
```

<details>
<summary><strong>Local / editable installation (for development)</strong></summary>

```bash
uv tool install -e .
obsidian-vault-factory --version
```

</details>

<details>
<summary><strong>Install the plugin / cross-agent skills (Antigravity, Claude Code, Cursor, Codex)</strong></summary>

Full Antigravity plugin (4 skills + global rule):

```bash
agy plugin install https://github.com/david-evaristo/obsidian-vault-factory
```

Cross-agent skills via [`skills.sh`](https://skills.sh) (Claude Code, Cursor, Codex, Antigravity, etc.):

```bash
npx skills add david-evaristo/obsidian-vault-factory
```

Configure `OVF_VAULT_PATH` in your shell environment to enable the portable global rule in `rules/AGENTS.md`.

</details>

<details>
<summary><strong>Quick local workflow example</strong></summary>

```bash
obsidian-vault-factory daily --date 2026-12-27 --project "[[my-app]]" --log "Shipped v0.1.0"
obsidian-vault-factory fix --all --dry-run
obsidian-vault-factory links scan --all
obsidian-vault-factory summary collect 2026-12-27 --no-sessions
```

</details>

## CLI Reference

| Command | Purpose | Default Output |
|---|---|---|
| `obsidian-vault-factory init [--preset default\|minimal] [--force]` | Create `.vault-factory/schema.json` in a vault | JSON |
| `obsidian-vault-factory daily [--date ...] [--project ...] [--log ...] [--decision ...] [--focus ...] [--machine ...] [--pending ...] [--highlight ...] [--redact]` | Idempotent, locked append to the daily note | JSON |
| `obsidian-vault-factory sync <note>` | Validate a single note (schema, secrets, links) | JSON |
| `obsidian-vault-factory check [target] [--all]` | Read-only compliance and secret audit | Text (`--json` optional) |
| `obsidian-vault-factory fix [target] [--all] [--dry-run]` | Normalize frontmatter and missing H2 sections | Text (`--json` optional) |
| `obsidian-vault-factory links scan [--note NAME] [--all]` | Detect missing backlinks, broken links, and orphans | Text (`--json` optional) |
| `obsidian-vault-factory links fix [--note NAME] [--all] [--date ...] [--dry-run\|--apply]` | Preview or insert missing backlinks into `related:` | Text (`--json` optional) |
| `obsidian-vault-factory summary collect [date] [--projects-root ...] [--obsidian-root ...] [--antigravity-dir ...] [--no-sessions]` | Collect daily note, git logs, and optional session radar | Markdown (`--json` optional) |
| `obsidian-vault-factory summary transcript <id_prefix> [--max-chars N] [--antigravity-dir ...]` | Extract redacted user/assistant messages from a transcript | Markdown (`--json` optional) |
| `obsidian-vault-factory summary weekly <YYYY-Www> [--force] [--projects-root ...] [--obsidian-root ...]` | Generate a weekly review note from Schema v2.0 | JSON |
| `obsidian-vault-factory summary monthly <YYYY-MM> [--force] [--projects-root ...] [--obsidian-root ...]` | Generate a monthly review note from Schema v2.0 | JSON |

Every subcommand supports `--vault`, `--schema`, and `--json`.

## Security Architecture

> [!IMPORTANT]
> All writes are atomic (`*.tmp` replaced atomically) and protected against concurrent agent sessions via a cross-platform stdlib file lock scoped to the SHA-256 hash of the resolved vault path.

> [!TIP]
> Secret scanning checks **11 patterns** (PEM private keys, `Authorization` headers, bearer tokens, cookies, URL credentials, fine-grained and classic GitHub tokens, OpenAI-like keys, Google API keys, AWS access keys, and generic `API_KEY`/`SECRET`/`TOKEN`/`PASSWORD` assignments) while ignoring safe placeholders like `[REDACTED]` and `<SECRET>`.

- Hidden dot-prefixed directories (`.git`, `.obsidian`, `.pytest_cache`, `.vault-factory`, etc.) are always skipped during validation and indexing.
- `daily` blocks writes containing secrets by default; pass `--redact` only when intentionally substituting `[REDACTED]`.
- `summary transcript` always redacts secrets and rejects invalid or ambiguous session ID prefixes.
- The tool never runs `git commit` or `git push`.

## Configuration

| Category | Variable | Default | Description |
|---|---|---|---|
| Vault | `OVF_VAULT_PATH` | `DEV_HUB_PATH` / `VAULT_PATH` / cwd | Default Obsidian vault root directory |
| Schema | `OVF_SCHEMA_PATH` | `<vault>/.vault-factory/schema.json` → built-in | Explicit path to Schema v2.0 JSON file |
| Discovery | `OVF_PROJECTS_ROOT` | `PROJECTS_ROOT` / unset | Optional root scanned (up to 2 levels inside configured subdirs) for Git repos |
| Discovery | `OVF_OBSIDIAN_ROOT` | `OBSIDIAN_ROOT` / unset | Optional root containing extra vaults named in `vault_names` |
| Discovery | `OVF_PROJECT_SUBDIRS` | `schema.discovery.project_subdirs` / `[]` | Comma-separated subdirectories inside `projects_root` |
| Discovery | `OVF_VAULT_NAMES` | `schema.discovery.vault_names` / `[]` | Comma-separated extra vault names under `obsidian_root` |
| Sessions | `OVF_ANTIGRAVITY_DIR` | `~/.gemini/antigravity-cli` (if present) | Optional Antigravity CLI data directory for session radar/transcripts |

Legacy env fallbacks (`DEV_HUB_PATH`, `VAULT_PATH`, `PROJECTS_ROOT`, `OBSIDIAN_ROOT`) are honored for smooth migration.

## Plugin & Skills

The repository root doubles as a portable multi-skill plugin (`plugin.json` + `assets/logo.svg` + `rules/AGENTS.md` + `skills/`), installable as a full Antigravity plugin (`agy plugin install https://github.com/david-evaristo/obsidian-vault-factory`) or as cross-agent skills via `skills.sh` (`npx skills add david-evaristo/obsidian-vault-factory`):

| Skill | Purpose |
|---|---|
| `vault-notes` | Initialize presets, append locked daily entries, post-save `sync`, and read-only `check` |
| `vault-fix` | In-memory `--dry-run` normalization of frontmatter order, types, and H2 sections |
| `vault-links` | Audit broken links, orphans, and bidirectional backlinks with `--dry-run`/`--apply` |
| `vault-summary` | Daily collection (Git + optional Antigravity radar) and weekly/monthly review generation |

### Optional Antigravity Integration

`summary collect` and `summary transcript` support reading Antigravity CLI `conversation_metadata.json` and `transcript.jsonl` files when present. If the directory does not exist (or `--no-sessions` is passed), `summary collect` skips the radar cleanly without error.

## Development

```bash
uv sync --extra dev
uv run pytest --cov=obsidian_vault_factory --cov-report=term-missing
uv run ruff check .
uv run mypy src
uv run bandit -c pyproject.toml -r src
uv build
agy plugin validate --strict .
```

Releases follow Semantic Versioning (`vX.Y.Z`) and publish to PyPI via GitHub Actions Trusted Publishing (OIDC) in `.github/workflows/publish.yml`.

## License

Licensed under the [MIT License](LICENSE).
