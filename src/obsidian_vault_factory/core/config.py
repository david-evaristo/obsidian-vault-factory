"""Configuration, vault/schema resolution, and Schema v2.0 accessors."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

DEFAULT_LAYOUT: dict[str, str] = {
    "daily_path": "Daily/{year}/{month}/{date}.md",
    "weekly_path": "Reviews/Weekly/{week}.md",
    "monthly_path": "Reviews/Monthly/{month}.md",
    "templates_dir": "Templates",
    "daily_template": "Templates/TPL-Daily.md",
}

DEFAULT_DAILY_CONFIG: dict[str, Any] = {
    "title_template": "Daily — {date}",
    "default_up": "[[Home]]",
    "default_tags": ["daily"],
    "sections": {
        "focus": "Focus",
        "logs": "Project & Session Log",
        "decisions": "Decisions & Pivots",
        "machine": "Machine & Backups",
        "pending": "Carry-Over",
    },
    "placeholders": [
        "-",
        "- [ ]",
        "- **[scope]** *Initial idea:* ... -> *Analysis:* ... -> *Result:* ...",
    ],
}

DEFAULT_REVIEWS_CONFIG: dict[str, Any] = {
    "weekly": {
        "title_template": "Weekly Review — {week}",
        "default_up": "[[INDEX-Reviews]]",
        "default_tags": ["review/weekly"],
        "summary_template": (
            "Week {week} ({date_start} to {date_end}): "
            "{daily_count} daily note(s) and {project_count} project(s) recorded."
        ),
        "sections": {
            "executive": "Executive Summary",
            "deliveries": "Deliveries by Project",
            "decisions": "Key Decisions",
            "next_steps": "Next Week Actions",
        },
        "labels": {
            "period": "Period",
            "dailies": "Consolidated dailies",
            "none": "none",
            "commits_heading": "### Commits in period",
            "no_projects": "No projects recorded.",
            "no_decisions": "No decisions recorded.",
            "next_steps_todo": "Review open action items from this week's daily notes.",
        },
    },
    "monthly": {
        "title_template": "Monthly Review — {month}",
        "default_up": "[[INDEX-Reviews]]",
        "default_tags": ["review/monthly"],
        "summary_template": (
            "Month {month}: {daily_count} daily note(s) and {project_count} project(s) recorded."
        ),
        "sections": {
            "executive": "Executive Summary",
            "milestones": "Milestones by Project",
            "decisions": "Decisions & Lessons",
            "next_focus": "Next Month Focus",
        },
        "labels": {
            "period": "Period",
            "dailies": "Consolidated dailies",
            "none": "none",
            "commits_heading": "### Commits in month",
            "no_projects": "No projects recorded.",
            "no_decisions": "No decisions recorded.",
            "next_focus_todo": "Consolidate priorities for the next cycle.",
        },
    },
}

DEFAULT_DISCOVERY_CONFIG: dict[str, list[str]] = {
    "project_subdirs": [],
    "vault_names": [],
}

VAULT_SCHEMA_RELPATH = Path(".vault-factory") / "schema.json"


@dataclass(frozen=True)
class VaultConfig:
    """Resolved vault location, schema data, and optional summary roots."""

    vault_root: Path
    schema_path: Path | None
    schema: dict[str, Any]
    projects_root: Path | None = None
    obsidian_root: Path | None = None
    antigravity_dir: Path | None = None
    project_subdirs: tuple[str, ...] = ()
    vault_names: tuple[str, ...] = ()


def _parse_csv_env(name: str) -> list[str] | None:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    items = [part.strip() for part in raw.split(",") if part.strip()]
    return items or None


def resolve_vault_root(explicit: str | Path | None = None) -> Path:
    """Resolve vault root: explicit > OVF_VAULT_PATH > DEV_HUB_PATH > VAULT_PATH > cwd."""
    if explicit is not None:
        return Path(explicit).expanduser().resolve()

    for env_var in ("OVF_VAULT_PATH", "DEV_HUB_PATH", "VAULT_PATH"):
        raw = os.environ.get(env_var, "").strip()
        if raw:
            return Path(raw).expanduser().resolve()

    return Path.cwd().resolve()


def resolve_schema_path(
    vault_root: Path,
    explicit: str | Path | None = None,
) -> Path | None:
    """Resolve schema path: explicit > OVF_SCHEMA_PATH > <vault>/.vault-factory/schema.json."""
    if explicit is not None:
        return Path(explicit).expanduser().resolve()

    env_schema = os.environ.get("OVF_SCHEMA_PATH", "").strip()
    if env_schema:
        return Path(env_schema).expanduser().resolve()

    vault_schema = vault_root / VAULT_SCHEMA_RELPATH
    if vault_schema.is_file():
        return vault_schema.resolve()

    return None


def load_bundled_schema(preset: str = "default") -> dict[str, Any]:
    """Load a bundled Schema v2.0 preset from package resources."""
    filename_map = {
        "default": "default_schema.json",
        "minimal": "minimal_schema.json",
    }
    if preset not in filename_map:
        raise ValueError(f"Unknown preset '{preset}'. Expected one of: {sorted(filename_map)}.")
    resource = resources.files("obsidian_vault_factory.schemas").joinpath(filename_map[preset])
    data: dict[str, Any] = json.loads(resource.read_text(encoding="utf-8"))
    return data


def require_vault_dir(vault_root: Path) -> None:
    """Raise FileNotFoundError when vault_root does not exist or is not a directory."""
    if not vault_root.is_dir():
        raise FileNotFoundError(f"Vault directory not found: {vault_root}")


def load_schema(
    schema_path: Path | None = None,
    vault_root: Path | None = None,
) -> dict[str, Any]:
    """Load schema from explicit path, vault preset, env var, or bundled default."""
    resolved = schema_path
    if resolved is None and vault_root is not None:
        resolved = resolve_schema_path(vault_root)
    elif resolved is None:
        env_schema = os.environ.get("OVF_SCHEMA_PATH", "").strip()
        if env_schema:
            resolved = Path(env_schema).expanduser().resolve()

    if resolved is not None:
        if not resolved.is_file():
            raise FileNotFoundError(f"Schema file not found: {resolved}")
        parsed = json.loads(resolved.read_text(encoding="utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError(f"Schema file must contain a JSON object: {resolved}")
        return parsed

    return load_bundled_schema("default")


def get_layout_config(schema_data: dict[str, Any] | None) -> dict[str, str]:
    """Return merged layout path templates with built-in English defaults."""
    merged = dict(DEFAULT_LAYOUT)
    raw = (schema_data or {}).get("layout")
    if isinstance(raw, dict):
        for key, value in raw.items():
            if key in merged and isinstance(value, str) and value.strip():
                merged[key] = value.strip()
    return merged


def get_daily_config(schema_data: dict[str, Any] | None) -> dict[str, Any]:
    """Return merged daily note rendering settings with built-in English defaults."""
    sections = dict(DEFAULT_DAILY_CONFIG["sections"])
    placeholders = list(DEFAULT_DAILY_CONFIG["placeholders"])
    title_template = str(DEFAULT_DAILY_CONFIG["title_template"])
    default_up = str(DEFAULT_DAILY_CONFIG["default_up"])
    default_tags = list(DEFAULT_DAILY_CONFIG["default_tags"])

    raw = (schema_data or {}).get("daily")
    if isinstance(raw, dict):
        if isinstance(raw.get("title_template"), str) and raw["title_template"].strip():
            title_template = raw["title_template"].strip()
        if isinstance(raw.get("default_up"), str) and raw["default_up"].strip():
            default_up = raw["default_up"].strip()
        if isinstance(raw.get("default_tags"), list) and raw["default_tags"]:
            default_tags = [str(t).strip() for t in raw["default_tags"] if str(t).strip()]
        if isinstance(raw.get("sections"), dict):
            for key, value in raw["sections"].items():
                if key in sections and isinstance(value, str) and value.strip():
                    sections[key] = value.strip()
        if isinstance(raw.get("placeholders"), list):
            placeholders = [str(p).strip() for p in raw["placeholders"] if isinstance(p, str)]

    return {
        "title_template": title_template,
        "default_up": default_up,
        "default_tags": default_tags,
        "sections": sections,
        "placeholders": placeholders,
    }


def get_reviews_config(schema_data: dict[str, Any] | None, kind: str) -> dict[str, Any]:
    """Return merged weekly/monthly review settings with built-in English defaults."""
    if kind not in DEFAULT_REVIEWS_CONFIG:
        raise ValueError(f"Unsupported review kind: '{kind}'.")
    base = DEFAULT_REVIEWS_CONFIG[kind]
    title_template = str(base["title_template"])
    default_up = str(base["default_up"])
    default_tags = list(base["default_tags"])
    summary_template = str(base["summary_template"])
    sections = dict(base["sections"])
    labels = dict(base["labels"])

    raw_reviews = (schema_data or {}).get("reviews")
    raw = raw_reviews.get(kind) if isinstance(raw_reviews, dict) else None
    if isinstance(raw, dict):
        if isinstance(raw.get("title_template"), str) and raw["title_template"].strip():
            title_template = raw["title_template"].strip()
        if isinstance(raw.get("default_up"), str) and raw["default_up"].strip():
            default_up = raw["default_up"].strip()
        if isinstance(raw.get("default_tags"), list) and raw["default_tags"]:
            default_tags = [str(t).strip() for t in raw["default_tags"] if str(t).strip()]
        if isinstance(raw.get("summary_template"), str) and raw["summary_template"].strip():
            summary_template = raw["summary_template"].strip()
        if isinstance(raw.get("sections"), dict):
            for key, value in raw["sections"].items():
                if key in sections and isinstance(value, str) and value.strip():
                    sections[key] = value.strip()
        if isinstance(raw.get("labels"), dict):
            for key, value in raw["labels"].items():
                if key in labels and isinstance(value, str) and value.strip():
                    labels[key] = value.strip()

    return {
        "title_template": title_template,
        "default_up": default_up,
        "default_tags": default_tags,
        "summary_template": summary_template,
        "sections": sections,
        "labels": labels,
    }


def get_discovery_config(schema_data: dict[str, Any] | None) -> dict[str, list[str]]:
    """Return merged git discovery settings (env vars override schema values)."""
    project_subdirs: list[str] = []
    vault_names: list[str] = []

    raw = (schema_data or {}).get("discovery")
    if isinstance(raw, dict):
        if isinstance(raw.get("project_subdirs"), list):
            project_subdirs = [str(x).strip() for x in raw["project_subdirs"] if str(x).strip()]
        if isinstance(raw.get("vault_names"), list):
            vault_names = [str(x).strip() for x in raw["vault_names"] if str(x).strip()]

    env_subdirs = _parse_csv_env("OVF_PROJECT_SUBDIRS")
    if env_subdirs is not None:
        project_subdirs = env_subdirs

    env_vaults = _parse_csv_env("OVF_VAULT_NAMES")
    if env_vaults is not None:
        vault_names = env_vaults

    return {
        "project_subdirs": project_subdirs,
        "vault_names": vault_names,
    }


def resolve_optional_dir(
    explicit: str | Path | None,
    env_names: tuple[str, ...],
) -> Path | None:
    """Resolve an optional directory from CLI flag or environment variables."""
    if explicit is not None:
        return Path(explicit).expanduser().resolve()
    for name in env_names:
        raw = os.environ.get(name, "").strip()
        if raw:
            return Path(raw).expanduser().resolve()
    return None


def resolve_antigravity_dir(explicit: str | Path | None = None) -> Path | None:
    """Resolve Antigravity CLI data directory if configured or present on disk."""
    resolved = resolve_optional_dir(explicit, ("OVF_ANTIGRAVITY_DIR",))
    if resolved is not None:
        return resolved
    candidate = Path.home() / ".gemini" / "antigravity-cli"
    return candidate if candidate.exists() else None


def resolve_runtime_config(
    vault: str | Path | None = None,
    schema: str | Path | None = None,
    projects_root: str | Path | None = None,
    obsidian_root: str | Path | None = None,
    antigravity_dir: str | Path | None = None,
) -> VaultConfig:
    """Build a complete VaultConfig from explicit arguments, env vars, and vault preset."""
    vault_root = resolve_vault_root(vault)
    schema_path = resolve_schema_path(vault_root, schema)
    schema_data = load_schema(schema_path=schema_path, vault_root=vault_root)
    discovery = get_discovery_config(schema_data)

    return VaultConfig(
        vault_root=vault_root,
        schema_path=schema_path,
        schema=schema_data,
        projects_root=resolve_optional_dir(projects_root, ("OVF_PROJECTS_ROOT", "PROJECTS_ROOT")),
        obsidian_root=resolve_optional_dir(obsidian_root, ("OVF_OBSIDIAN_ROOT", "OBSIDIAN_ROOT")),
        antigravity_dir=resolve_antigravity_dir(antigravity_dir),
        project_subdirs=tuple(discovery["project_subdirs"]),
        vault_names=tuple(discovery["vault_names"]),
    )
