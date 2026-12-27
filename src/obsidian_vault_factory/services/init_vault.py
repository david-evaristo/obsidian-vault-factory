"""Initialize a vault-local .vault-factory/schema.json preset."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from obsidian_vault_factory.core.config import VAULT_SCHEMA_RELPATH, load_bundled_schema
from obsidian_vault_factory.core.locking import (
    atomic_write_text,
    note_lock_key,
    vault_file_lock,
)


def init_vault(
    vault_root: Path,
    preset: str = "default",
    force: bool = False,
) -> dict[str, Any]:
    """Write a bundled Schema v2.0 preset to <vault>/.vault-factory/schema.json."""
    target = vault_root / VAULT_SCHEMA_RELPATH
    schema_data = load_bundled_schema(preset)
    rendered = json.dumps(schema_data, ensure_ascii=False, indent=2) + "\n"

    with vault_file_lock(vault_root, note_lock_key(vault_root, target)):
        if target.is_file() and not force:
            return {
                "ok": False,
                "path": str(VAULT_SCHEMA_RELPATH.as_posix()),
                "preset": preset,
                "reason": f"Schema file already exists ({target.name}). Use --force to overwrite.",
            }
        atomic_write_text(target, rendered)

    return {
        "ok": True,
        "path": str(VAULT_SCHEMA_RELPATH.as_posix()),
        "preset": preset,
        "schema_version": schema_data.get("schema_version", "2.0"),
        "overwritten": force,
    }
