"""Vault indexer that always skips dot-prefixed hidden directories and configured ignores."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from obsidian_vault_factory.core.markdown_model import split_frontmatter

DEFAULT_IGNORED_DIRS = {"Templates"}
DEFAULT_IGNORED_FILES = {"AGENTS.md"}


@dataclass
class IndexedNote:
    """Parsed metadata and content for a single markdown note."""

    path: Path
    rel_path: str
    stem: str
    frontmatter: dict[str, Any] | None
    body: str
    parse_error: str | None = None
    aliases: list[str] = field(default_factory=list)


@dataclass
class VaultIndex:
    """In-memory index of vault notes and resolvable wikilink targets."""

    vault_root: Path
    notes: list[IndexedNote]
    by_rel_path: dict[str, IndexedNote]
    by_stem: dict[str, list[IndexedNote]]
    valid_targets: set[str]


def _has_hidden_dir(parts: tuple[str, ...]) -> bool:
    return any(part.startswith(".") for part in parts[:-1])


def is_ignored_rel_path(
    rel_path: str,
    ignored_dirs: set[str] | None = None,
    ignored_files: set[str] | None = None,
) -> bool:
    """Return True if a vault-relative POSIX path should be excluded from validation."""
    dirs = ignored_dirs if ignored_dirs is not None else DEFAULT_IGNORED_DIRS
    files = ignored_files if ignored_files is not None else DEFAULT_IGNORED_FILES
    parts = Path(rel_path).parts
    if _has_hidden_dir(parts):
        return True
    if any(part in dirs for part in parts[:-1]):
        return True
    return rel_path in files


def build_vault_index(
    vault_root: Path,
    ignored_dirs: set[str] | None = None,
    ignored_files: set[str] | None = None,
    templates_dir: str | None = None,
) -> VaultIndex:
    """Index markdown notes and collect valid wikilink targets (.md, aliases, .base, ignored)."""
    dirs = ignored_dirs if ignored_dirs is not None else DEFAULT_IGNORED_DIRS
    files = ignored_files if ignored_files is not None else DEFAULT_IGNORED_FILES
    template_parts = set(Path(templates_dir).parts) if templates_dir else {"Templates"}

    notes: list[IndexedNote] = []
    by_rel_path: dict[str, IndexedNote] = {}
    by_stem: dict[str, list[IndexedNote]] = {}
    valid_targets: set[str] = set()

    if not vault_root.is_dir():
        return VaultIndex(vault_root, notes, by_rel_path, by_stem, valid_targets)

    non_template_dirs = dirs - template_parts
    for item in sorted(vault_root.rglob("*")):
        if not item.is_file():
            continue
        rel = item.relative_to(vault_root).as_posix()
        parts = Path(rel).parts
        if _has_hidden_dir(parts):
            continue
        if any(part in non_template_dirs for part in parts[:-1]):
            continue
        if item.suffix == ".base":
            valid_targets.add(item.name)
            valid_targets.add(item.stem)
            valid_targets.add(rel)
        elif item.suffix == ".md":
            # Keep ignored root files (e.g., AGENTS.md) resolvable as wikilinks.
            if rel in files:
                valid_targets.add(item.stem)
                valid_targets.add(item.name)
                valid_targets.add(rel)
                continue
            if any(part in dirs for part in parts[:-1]):
                continue
            text = item.read_text(encoding="utf-8")
            fm, body, err = split_frontmatter(text)
            aliases: list[str] = []
            if isinstance(fm, dict) and isinstance(fm.get("aliases"), list):
                aliases = [str(a).strip() for a in fm["aliases"] if str(a).strip()]
            note = IndexedNote(
                path=item,
                rel_path=rel,
                stem=item.stem,
                frontmatter=fm,
                body=body,
                parse_error=err,
                aliases=aliases,
            )
            notes.append(note)
            by_rel_path[rel] = note
            by_stem.setdefault(item.stem, []).append(note)
            valid_targets.add(item.stem)
            valid_targets.add(item.name)
            valid_targets.add(rel)
            valid_targets.add(rel[:-3])
            for alias in aliases:
                valid_targets.add(alias)
        else:
            if any(part in dirs for part in parts[:-1]):
                continue
            valid_targets.add(item.name)
            valid_targets.add(rel)

    return VaultIndex(
        vault_root=vault_root,
        notes=notes,
        by_rel_path=by_rel_path,
        by_stem=by_stem,
        valid_targets=valid_targets,
    )
