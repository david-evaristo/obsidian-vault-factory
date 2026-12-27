"""Safe frontmatter and required-section normalizer with in-memory dry-run validation."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from obsidian_vault_factory.core.config import load_schema, require_vault_dir
from obsidian_vault_factory.core.locking import (
    atomic_write_text,
    note_lock_key,
    vault_file_lock,
)
from obsidian_vault_factory.core.markdown_model import (
    extract_h2_sections,
    join_frontmatter,
    normalize_wikilink,
    split_frontmatter,
)
from obsidian_vault_factory.core.schema_validator import (
    match_schema,
    validate_note,
    validate_note_text,
)
from obsidian_vault_factory.core.vault_indexer import is_ignored_rel_path


def _fix_note_impl(
    note_path: Path,
    vault_root: Path,
    schema_data: dict[str, Any],
    dry_run: bool,
) -> dict[str, Any]:
    rel_path = note_path.resolve().relative_to(vault_root.resolve()).as_posix()
    original = note_path.read_text(encoding="utf-8")
    fm, body, parse_error = split_frontmatter(original)
    schema_name, spec = match_schema(rel_path, schema_data)

    actions: list[str] = []
    unresolved: list[str] = []

    if parse_error or fm is None:
        return {
            "path": rel_path,
            "schema": schema_name,
            "changed": False,
            "dry_run": dry_run,
            "actions": [],
            "unresolved": [parse_error or "Missing YAML frontmatter (not auto-invented)."],
        }

    new_fm = dict(fm)
    canonical_order: list[str] = schema_data.get("canonical_field_order", [])

    if spec:
        if "default_category" in spec and "category" not in new_fm:
            new_fm["category"] = spec["default_category"]
            actions.append(f"added category='{spec['default_category']}'")

        allowed_types = spec.get("type", [])
        if "type" not in new_fm and len(allowed_types) == 1:
            new_fm["type"] = allowed_types[0]
            actions.append(f"added type='{allowed_types[0]}'")

        if spec.get("require_up", True) and "up" not in new_fm and "default_up" in spec:
            new_fm["up"] = spec["default_up"]
            actions.append(f"added up='{spec['default_up']}'")
        elif isinstance(new_fm.get("up"), str) and new_fm["up"].strip():
            norm_up = normalize_wikilink(new_fm["up"])
            if norm_up != new_fm["up"]:
                new_fm["up"] = norm_up
                actions.append(f"normalized up to '{norm_up}'")

        if schema_name == "doc" and "doc_kind" not in new_fm and spec.get("doc_prefix_map"):
            prefix_map = spec["doc_prefix_map"]
            for pref, kind in prefix_map.items():
                if note_path.name.startswith(pref):
                    new_fm["doc_kind"] = kind
                    actions.append(f"inferred doc_kind='{kind}' from prefix '{pref}'")
                    break

    for list_field in ("tags", "stack", "projects", "related", "aliases", "highlights"):
        if list_field in new_fm and isinstance(new_fm[list_field], str):
            val = new_fm[list_field].strip()
            new_fm[list_field] = [val] if val else []
            actions.append(f"converted '{list_field}' from string to list")

    for wl_field in ("projects", "related"):
        if isinstance(new_fm.get(wl_field), list):
            updated_list = [
                normalize_wikilink(x) if isinstance(x, str) and x.strip() else x
                for x in new_fm[wl_field]
            ]
            if updated_list != new_fm[wl_field]:
                new_fm[wl_field] = updated_list
                actions.append(f"normalized wikilinks in '{wl_field}'")

    new_body = body
    if spec:
        found_h2 = set(extract_h2_sections(new_body))
        missing_sections = [s for s in spec.get("required_sections", []) if s not in found_h2]
        if missing_sections:
            suffix_parts = []
            for section in missing_sections:
                suffix_parts.append(f"\n## {section}\n\n- \n")
                actions.append(f"added required section '## {section}'")
            new_body = new_body.rstrip("\n") + "\n" + "".join(suffix_parts)

    ordered_keys = [k for k in canonical_order if k in new_fm] + [
        k for k in new_fm if k not in canonical_order
    ]
    if list(new_fm.keys()) != ordered_keys:
        actions.append("reordered frontmatter to canonical order")

    changed = bool(actions)
    if changed:
        new_fm["updated"] = new_fm.get("updated") or dt.date.today().isoformat()
        rendered = join_frontmatter(new_fm, new_body, canonical_order=canonical_order)
        if not dry_run:
            atomic_write_text(note_path, rendered)
            post = validate_note(note_path, vault_root, schema_data)
        else:
            # Validate simulated content in memory so resolved issues do not appear unresolved.
            post = validate_note_text(rel_path, rendered, schema_data)
        unresolved.extend(post["validation_issues"])
    else:
        post = validate_note_text(rel_path, original, schema_data)
        unresolved.extend(post["validation_issues"])

    return {
        "path": rel_path,
        "schema": schema_name,
        "changed": changed,
        "dry_run": dry_run,
        "actions": actions,
        "unresolved": unresolved,
    }


def fix_note(
    note_path: Path,
    vault_root: Path,
    schema_data: dict[str, Any],
    dry_run: bool = False,
) -> dict[str, Any]:
    """Normalize unambiguous schema deviations for a single note."""
    if dry_run:
        return _fix_note_impl(note_path, vault_root, schema_data, dry_run=True)
    with vault_file_lock(vault_root, note_lock_key(vault_root, note_path)):
        return _fix_note_impl(note_path, vault_root, schema_data, dry_run=False)


def fix_compliance(
    vault_root: Path,
    target: Path | None = None,
    fix_all: bool = False,
    dry_run: bool = False,
    schema_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Normalize frontmatter and missing sections across a file, directory, or vault."""
    require_vault_dir(vault_root)
    schema = schema_data if schema_data is not None else load_schema(vault_root=vault_root)
    ignored_dirs = set(schema.get("ignored_dirs", []))
    ignored_files = set(schema.get("ignored_files", []))

    files: list[Path] = []
    if fix_all or target is None:
        for path in sorted(vault_root.rglob("*.md")):
            rel = path.relative_to(vault_root).as_posix()
            if is_ignored_rel_path(rel, ignored_dirs, ignored_files):
                continue
            files.append(path)
    else:
        resolved = target if target.is_absolute() else (vault_root / target)
        if resolved.is_dir():
            for path in sorted(resolved.rglob("*.md")):
                rel = path.relative_to(vault_root).as_posix()
                if is_ignored_rel_path(rel, ignored_dirs, ignored_files):
                    continue
                files.append(path)
        elif resolved.is_file():
            files.append(resolved)
        else:
            return {"ok": False, "error": f"Path not found: {target}", "results": []}

    results = [fix_note(path, vault_root, schema, dry_run=dry_run) for path in files]
    changed_count = sum(1 for item in results if item["changed"])
    return {
        "ok": True,
        "checked": len(results),
        "changed": changed_count,
        "dry_run": dry_run,
        "results": [item for item in results if item["changed"] or item["unresolved"]],
    }
