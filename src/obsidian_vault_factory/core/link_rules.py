"""Wikilink graph and bidirectional backlink rules."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from obsidian_vault_factory.core.config import (
    get_layout_config,
    load_schema,
    require_vault_dir,
)
from obsidian_vault_factory.core.markdown_model import (
    extract_body_wikilinks,
    extract_wikilink_target,
)
from obsidian_vault_factory.core.schema_validator import match_schema
from obsidian_vault_factory.core.vault_indexer import IndexedNote, VaultIndex, build_vault_index


def _resolve_note(index: VaultIndex, target: str) -> IndexedNote | None:
    if target in index.by_stem and len(index.by_stem[target]) == 1:
        return index.by_stem[target][0]
    if target.endswith(".md") and target in index.by_rel_path:
        return index.by_rel_path[target]
    with_md = target if target.endswith(".md") else f"{target}.md"
    if with_md in index.by_rel_path:
        return index.by_rel_path[with_md]
    for note in index.notes:
        if target in note.aliases:
            return note
    return None


def _note_identifiers(note: IndexedNote) -> set[str]:
    ids = {note.stem, note.rel_path, *note.aliases}
    if note.rel_path.endswith(".md"):
        ids.add(note.rel_path[:-3])
    return ids


def scan_vault_links(
    vault_root: Path,
    note_filter: str | None = None,
    schema_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Scan vault links and return missing backlinks, broken links, and orphans."""
    require_vault_dir(vault_root)
    schema = schema_data if schema_data is not None else load_schema(vault_root=vault_root)
    layout = get_layout_config(schema)
    ignored_dirs = set(schema.get("ignored_dirs", []))
    ignored_files = set(schema.get("ignored_files", []))
    base_required = set(schema.get("$defs", {}).get("base", {}).get("required", []))
    index = build_vault_index(
        vault_root,
        ignored_dirs=ignored_dirs,
        ignored_files=ignored_files,
        templates_dir=layout["templates_dir"],
    )

    findings: list[dict[str, str]] = []
    broken: list[dict[str, str]] = []
    orphans: list[dict[str, str]] = []
    seen_findings: set[tuple[str, str, str]] = set()
    seen_broken: set[tuple[str, str, str]] = set()
    notes_scanned = 0

    def add_finding(
        source_rel: str,
        target_rel: str,
        target_stem: str,
        source_stem: str,
        rule: str,
    ) -> None:
        key = (target_rel, source_stem, rule)
        if key in seen_findings:
            return
        seen_findings.add(key)
        findings.append(
            {
                "rule": rule,
                "source": source_rel,
                "target": target_rel,
                "target_field": "related",
                "missing_link": f"[[{source_stem}]]",
                "reason": (
                    f"{source_rel} references [[{target_stem}]] ({rule}), "
                    f"but {target_rel} lacks [[{source_stem}]] in 'related'."
                ),
            }
        )

    def add_broken(source_rel: str, field_name: str, target: str) -> None:
        key = (source_rel, field_name, target)
        if key in seen_broken:
            return
        seen_broken.add(key)
        broken.append({"source": source_rel, "field": field_name, "target": target})

    for note in index.notes:
        if note_filter and note.stem != note_filter and note.rel_path != note_filter:
            continue
        notes_scanned += 1
        fm = note.frontmatter
        if not isinstance(fm, dict):
            continue
        schema_name, spec = match_schema(note.rel_path, schema)
        require_up = bool(spec.get("require_up", True)) if spec else ("up" in base_required)
        note_ids = _note_identifiers(note)

        # 1. up: unidirectional hierarchy and orphan detection
        up_raw = fm.get("up")
        if require_up and (not isinstance(up_raw, str) or not extract_wikilink_target(up_raw)):
            orphans.append({"source": note.rel_path, "reason": "Note lacks a valid 'up' property."})
        elif isinstance(up_raw, str):
            up_target = extract_wikilink_target(up_raw)
            if up_target and up_target not in index.valid_targets:
                add_broken(note.rel_path, "up", up_target)

        # 2. related: symmetric bidirectional links
        rel_list = fm.get("related")
        if isinstance(rel_list, list):
            for entry in rel_list:
                if not isinstance(entry, str):
                    continue
                target = extract_wikilink_target(entry)
                if not target:
                    continue
                if target not in index.valid_targets:
                    add_broken(note.rel_path, "related", target)
                    continue
                target_note = _resolve_note(index, target)
                if target_note and isinstance(target_note.frontmatter, dict):
                    t_rel = target_note.frontmatter.get("related") or []
                    t_proj = target_note.frontmatter.get("projects") or []
                    t_schema, _ = match_schema(target_note.rel_path, schema)
                    t_targets = {extract_wikilink_target(x) for x in t_rel if isinstance(x, str)}
                    if t_schema == "doc":
                        t_targets |= {
                            extract_wikilink_target(x) for x in t_proj if isinstance(x, str)
                        }
                    if not (note_ids & t_targets):
                        add_finding(
                            note.rel_path,
                            target_note.rel_path,
                            target_note.stem,
                            note.stem,
                            "related_bidirectional",
                        )

        # 3. projects: daily is unidirectional; doc requires proj.related -> [[doc]]
        proj_list = fm.get("projects")
        if isinstance(proj_list, list):
            for entry in proj_list:
                if not isinstance(entry, str):
                    continue
                target = extract_wikilink_target(entry)
                if not target:
                    continue
                if target not in index.valid_targets:
                    add_broken(note.rel_path, "projects", target)
                    continue
                if schema_name == "doc":
                    target_note = _resolve_note(index, target)
                    if target_note and isinstance(target_note.frontmatter, dict):
                        t_rel = target_note.frontmatter.get("related") or []
                        t_targets = {
                            extract_wikilink_target(x) for x in t_rel if isinstance(x, str)
                        }
                        if not (note_ids & t_targets):
                            add_finding(
                                note.rel_path,
                                target_note.rel_path,
                                target_note.stem,
                                note.stem,
                                "doc_project_backlink",
                            )

        # 4. Body wikilinks (outside fenced/inline code)
        for target in extract_body_wikilinks(note.body):
            if target not in index.valid_targets:
                add_broken(note.rel_path, "body", target)

    return {
        "ok": len(findings) == 0 and len(broken) == 0 and len(orphans) == 0,
        "findings": findings,
        "broken": broken,
        "orphans": orphans,
        "notes_scanned": notes_scanned,
    }


def scan_note_links(
    note_path: Path,
    vault_root: Path,
    schema_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Scan links originating from a single note."""
    rel = note_path.resolve().relative_to(vault_root.resolve()).as_posix()
    return scan_vault_links(vault_root, note_filter=rel, schema_data=schema_data)
