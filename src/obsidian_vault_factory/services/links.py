"""Apply missing bidirectional backlinks into frontmatter 'related:' lists."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from pathlib import Path
from typing import Any

from obsidian_vault_factory.core.config import load_schema, require_vault_dir
from obsidian_vault_factory.core.link_rules import scan_vault_links
from obsidian_vault_factory.core.locking import (
    atomic_write_text,
    note_lock_key,
    vault_file_lock,
)
from obsidian_vault_factory.core.markdown_model import (
    extract_wikilink_target,
    join_frontmatter,
    normalize_wikilink,
    split_frontmatter,
)
from obsidian_vault_factory.core.vault_paths import ISO_DATE_RE


def _coerce_related(raw_existing: Any) -> list[Any]:
    if isinstance(raw_existing, list):
        return list(raw_existing)
    if isinstance(raw_existing, str) and raw_existing.strip():
        return [normalize_wikilink(raw_existing)]
    return []


def _plan_and_optionally_write(
    target_path: Path,
    links_to_add: list[str],
    date_str: str,
    canonical_order: list[str],
    apply: bool,
) -> list[str] | None:
    if not target_path.is_file():
        return None
    raw = target_path.read_text(encoding="utf-8")
    fm, body, err = split_frontmatter(raw)
    if err or fm is None:
        return None
    existing = _coerce_related(fm.get("related"))
    existing_targets = {extract_wikilink_target(x) for x in existing if isinstance(x, str)}
    to_insert = [wl for wl in links_to_add if extract_wikilink_target(wl) not in existing_targets]
    if not to_insert:
        return None
    if apply:
        fm["related"] = [*existing, *to_insert]
        fm["updated"] = date_str
        rendered = join_frontmatter(fm, body, canonical_order=canonical_order)
        atomic_write_text(target_path, rendered)
    return to_insert


def apply_link_fixes(
    vault_root: Path,
    date_str: str,
    note_filter: str | None = None,
    apply: bool = False,
    schema_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Preview (--dry-run) or apply missing bidirectional backlinks in 'related:'."""
    require_vault_dir(vault_root)
    if not ISO_DATE_RE.fullmatch(date_str):
        raise ValueError(f"Invalid date: '{date_str}'. Use YYYY-MM-DD.")
    dt.date.fromisoformat(date_str)

    schema = schema_data if schema_data is not None else load_schema(vault_root=vault_root)
    canonical_order = schema.get("canonical_field_order", [])
    report = scan_vault_links(vault_root, note_filter=note_filter, schema_data=schema)

    grouped: dict[str, list[str]] = defaultdict(list)
    for finding in report["findings"]:
        link = finding["missing_link"]
        if link not in grouped[finding["target"]]:
            grouped[finding["target"]].append(link)

    planned: list[dict[str, Any]] = []
    for target_rel, links_to_add in sorted(grouped.items()):
        target_path = vault_root / target_rel
        if apply:
            with vault_file_lock(vault_root, note_lock_key(vault_root, target_path)):
                to_insert = _plan_and_optionally_write(
                    target_path, links_to_add, date_str, canonical_order, apply=True
                )
        else:
            to_insert = _plan_and_optionally_write(
                target_path, links_to_add, date_str, canonical_order, apply=False
            )
        if not to_insert:
            continue
        planned.append({"target": target_rel, "add_to_related": to_insert, "applied": apply})

    return {
        "ok": True,
        "mode": "apply" if apply else "dry-run",
        "changes_count": len(planned),
        "changes": planned,
        "broken_remaining": report["broken"],
        "orphans_remaining": report["orphans"],
    }
