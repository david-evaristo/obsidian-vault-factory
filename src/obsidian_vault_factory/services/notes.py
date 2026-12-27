"""Daily note appends, post-save sync validation, and read-only compliance checks."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any

from obsidian_vault_factory.core.config import (
    get_daily_config,
    get_layout_config,
    load_schema,
    require_vault_dir,
)
from obsidian_vault_factory.core.link_rules import scan_note_links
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
from obsidian_vault_factory.core.schema_validator import validate_note
from obsidian_vault_factory.core.secrets import find_secrets, redact_secrets
from obsidian_vault_factory.core.vault_indexer import is_ignored_rel_path
from obsidian_vault_factory.core.vault_paths import ISO_DATE_RE, daily_note_path, safe_vault_path


def _render_daily_template(
    vault_root: Path,
    date_str: str,
    schema_data: dict[str, Any],
) -> str:
    layout = get_layout_config(schema_data)
    daily_cfg = get_daily_config(schema_data)
    tpl_path = safe_vault_path(vault_root, layout["daily_template"])
    if tpl_path.is_file():
        return tpl_path.read_text(encoding="utf-8").replace("{{date}}", date_str)

    sections: dict[str, str] = daily_cfg["sections"]
    title = str(daily_cfg["title_template"]).format(date=date_str)
    default_up = str(daily_cfg["default_up"])
    tags: list[str] = list(daily_cfg["default_tags"])
    fm: dict[str, Any] = {
        "type": "daily",
        "title": title,
        "status": "active",
        "category": "daily",
        "up": default_up,
        "date": date_str,
        "highlights": [],
        "projects": [],
        "tags": tags,
        "created": date_str,
        "updated": date_str,
    }
    body = (
        f"# {date_str}\n\n"
        f"## {sections['focus']}\n\n- [ ] \n\n"
        f"## {sections['logs']}\n\n- \n\n"
        f"## {sections['decisions']}\n\n- \n\n"
        f"## {sections['machine']}\n\n- \n\n"
        f"## {sections['pending']}\n\n- [ ] \n"
    )
    return join_frontmatter(fm, body, canonical_order=schema_data.get("canonical_field_order"))


def _clean_highlight_text(raw: str) -> str:
    text = re.sub(r"^\s*-\s*(?:\[[ xX]\]\s*)?", "", raw.strip())
    text = re.sub(
        r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]",
        lambda m: (m.group(2) or m.group(1)).strip(),
        text,
    )
    text = text.replace("`", "")
    return re.sub(r"\s+", " ", text).strip()


def _extract_focus_highlights(
    body: str,
    focus_heading: str,
    placeholders: set[str],
) -> list[str]:
    lines = body.replace("\r\n", "\n").splitlines()
    target_h2 = f"## {focus_heading}"
    start_idx = next((i for i, line in enumerate(lines) if line.strip() == target_h2), None)
    if start_idx is None:
        return []
    end_idx = len(lines)
    for i in range(start_idx + 1, len(lines)):
        if re.match(r"^##\s+", lines[i]):
            end_idx = i
            break
    seen: set[str] = set()
    items: list[str] = []
    for line in lines[start_idx + 1 : end_idx]:
        stripped = line.strip()
        if not stripped or stripped in placeholders or not stripped.startswith("- "):
            continue
        cleaned = _clean_highlight_text(stripped)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            items.append(cleaned)
    return items


def _format_bullet(text: str, checkbox_mark: str | None = None) -> str:
    stripped = text.strip()
    if checkbox_mark is not None:
        if stripped.startswith(("- [ ]", "- [x]", "- [X]")):
            return stripped
        if stripped.startswith("- "):
            return f"- [{checkbox_mark}] {stripped[2:].strip()}"
        return f"- [{checkbox_mark}] {stripped}"
    if stripped.startswith("- "):
        return stripped
    return f"- {stripped}"


def _append_to_h2_section(
    body: str,
    section_title: str,
    entries: list[str],
    placeholders: set[str],
    checkbox_mark: str | None = None,
) -> tuple[str, int]:
    if not entries:
        return body, 0

    lines = body.replace("\r\n", "\n").splitlines()
    heading_target = f"## {section_title}"
    start_idx = next((i for i, line in enumerate(lines) if line.strip() == heading_target), None)

    if start_idx is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append(heading_target)
        lines.append("")
        start_idx = len(lines) - 2
        end_idx = len(lines)
    else:
        end_idx = len(lines)
        for i in range(start_idx + 1, len(lines)):
            if re.match(r"^##\s+", lines[i]):
                end_idx = i
                break

    sec_lines = lines[start_idx + 1 : end_idx]
    trailing_blanks: list[str] = []
    while sec_lines and not sec_lines[-1].strip():
        trailing_blanks.append(sec_lines.pop())
    while sec_lines and not sec_lines[0].strip():
        sec_lines.pop(0)

    sec_lines = [line for line in sec_lines if line.strip() not in placeholders]
    existing_norm = {line.strip() for line in sec_lines}

    added = 0
    for raw in entries:
        bullet = _format_bullet(raw, checkbox_mark=checkbox_mark)
        if bullet.strip() in existing_norm:
            continue
        sec_lines.append(bullet)
        existing_norm.add(bullet.strip())
        added += 1

    rebuilt = [""] + sec_lines + ([""] if trailing_blanks or end_idx < len(lines) else [])
    new_lines = lines[: start_idx + 1] + rebuilt + lines[end_idx:]
    return "\n".join(new_lines) + "\n", added


def run_sync_on_save(
    note_path: Path,
    vault_root: Path,
    schema_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate a single note (schema, secrets, and links) after saving."""
    require_vault_dir(vault_root)
    schema = schema_data if schema_data is not None else load_schema(vault_root=vault_root)
    resolved_note = note_path.expanduser().resolve()
    if not resolved_note.is_file():
        return {
            "ok": False,
            "path": str(note_path),
            "schema": None,
            "validation_issues": [f"File not found: {note_path}"],
            "secret_issues": [],
            "link_findings": [],
            "broken_links": [],
            "orphans": [],
            "warnings": [],
        }

    result = validate_note(resolved_note, vault_root, schema_data=schema)
    link_report = scan_note_links(resolved_note, vault_root, schema_data=schema)
    result["link_findings"] = link_report["findings"]
    result["broken_links"] = link_report["broken"]
    result["orphans"] = link_report["orphans"]
    result["ok"] = (
        len(result["validation_issues"]) == 0
        and len(result["secret_issues"]) == 0
        and len(link_report["broken"]) == 0
    )
    return result


def check_compliance(
    vault_root: Path,
    target: Path | None = None,
    check_all: bool = False,
    schema_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run read-only compliance and secret auditing across a file, directory, or vault."""
    require_vault_dir(vault_root)
    schema = schema_data if schema_data is not None else load_schema(vault_root=vault_root)
    ignored_dirs = set(schema.get("ignored_dirs", []))
    ignored_files = set(schema.get("ignored_files", []))

    files: list[Path] = []
    if check_all or target is None:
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
            return {
                "ok": False,
                "checked": 0,
                "failed": 1,
                "secret_issues_total": 0,  # nosec B105
                "results": [
                    {
                        "ok": False,
                        "path": str(target),
                        "schema": None,
                        "validation_issues": [f"Path not found: {target}"],
                        "secret_issues": [],
                        "warnings": [],
                    }
                ],
            }

    results = [validate_note(path, vault_root, schema_data=schema) for path in files]
    failed = sum(1 for item in results if not item["ok"])
    secrets_count = sum(len(item["secret_issues"]) for item in results)
    return {
        "ok": failed == 0,
        "checked": len(results),
        "failed": failed,
        "secret_issues_total": secrets_count,
        "results": results,
    }


def append_daily(
    vault_root: Path,
    date_str: str,
    projects: list[str] | None = None,
    logs: list[str] | None = None,
    decisions: list[str] | None = None,
    focus: list[str] | None = None,
    machine: list[str] | None = None,
    pending: list[str] | None = None,
    highlights: list[str] | None = None,
    redact: bool = False,
    updated_date: str | None = None,
    schema_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Safely and idempotently append structured entries into a daily note."""
    require_vault_dir(vault_root)
    schema = schema_data if schema_data is not None else load_schema(vault_root=vault_root)
    daily_cfg = get_daily_config(schema)
    sections: dict[str, str] = daily_cfg["sections"]
    placeholders = {str(p).strip() for p in daily_cfg["placeholders"]}

    target = daily_note_path(vault_root, date_str, schema_data=schema)
    today_str = updated_date or dt.date.today().isoformat()
    if not ISO_DATE_RE.fullmatch(today_str):
        raise ValueError(f"Invalid updated date: '{today_str}'. Use YYYY-MM-DD.")
    dt.date.fromisoformat(today_str)

    proj_in = list(projects or [])
    log_in = list(logs or [])
    dec_in = list(decisions or [])
    focus_in = list(focus or [])
    mach_in = list(machine or [])
    pend_in = list(pending or [])
    highlight_in = list(highlights or [])

    all_text = "\n".join(proj_in + log_in + dec_in + focus_in + mach_in + pend_in + highlight_in)
    secret_hits = find_secrets(all_text)
    if secret_hits and not redact:
        return {
            "ok": False,
            "blocked": True,
            "path": target.relative_to(vault_root).as_posix(),
            "reason": "Secrets detected. Write blocked; remove sensitive values or pass --redact.",
            "secret_issues": secret_hits,
        }

    if redact and secret_hits:
        proj_in = [redact_secrets(x) for x in proj_in]
        log_in = [redact_secrets(x) for x in log_in]
        dec_in = [redact_secrets(x) for x in dec_in]
        focus_in = [redact_secrets(x) for x in focus_in]
        mach_in = [redact_secrets(x) for x in mach_in]
        pend_in = [redact_secrets(x) for x in pend_in]
        highlight_in = [redact_secrets(x) for x in highlight_in]

    with vault_file_lock(vault_root, note_lock_key(vault_root, target)):
        created = False
        if target.is_file():
            raw = target.read_text(encoding="utf-8")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            raw = _render_daily_template(vault_root, date_str, schema)
            created = True

        fm, body, parse_error = split_frontmatter(raw)
        if parse_error or fm is None:
            return {
                "ok": False,
                "blocked": True,
                "path": target.relative_to(vault_root).as_posix(),
                "reason": parse_error or "Missing YAML frontmatter in daily note.",
                "secret_issues": [],
            }

        raw_proj = fm.get("projects")
        if isinstance(raw_proj, list):
            existing_proj: list[Any] = raw_proj
        elif isinstance(raw_proj, str) and raw_proj.strip():
            existing_proj = [normalize_wikilink(raw_proj)]
        else:
            existing_proj = []
        seen_targets: set[str] = set()
        merged_projects: list[str] = []
        for entry in [*existing_proj, *(normalize_wikilink(x) for x in proj_in if x.strip())]:
            if not isinstance(entry, str):
                continue
            target_stem = extract_wikilink_target(entry)
            key = (target_stem or entry).strip()
            if key in seen_targets:
                continue
            seen_targets.add(key)
            merged_projects.append(entry.strip())
        projects_changed = merged_projects != raw_proj
        fm["projects"] = merged_projects

        added_total = 0
        body, n = _append_to_h2_section(
            body, sections["focus"], focus_in, placeholders, checkbox_mark="x"
        )
        added_total += n
        body, n = _append_to_h2_section(
            body, sections["logs"], log_in, placeholders, checkbox_mark=None
        )
        added_total += n
        body, n = _append_to_h2_section(
            body, sections["decisions"], dec_in, placeholders, checkbox_mark=None
        )
        added_total += n
        body, n = _append_to_h2_section(
            body, sections["machine"], mach_in, placeholders, checkbox_mark=None
        )
        added_total += n
        body, n = _append_to_h2_section(
            body, sections["pending"], pend_in, placeholders, checkbox_mark=" "
        )
        added_total += n

        existing_highlights_raw = fm.get("highlights")
        existing_highlights = (
            [x.strip() for x in existing_highlights_raw if isinstance(x, str) and x.strip()]
            if isinstance(existing_highlights_raw, list)
            else []
        )
        seen_hl: set[str] = set()
        merged_highlights: list[str] = []
        focus_items = _extract_focus_highlights(body, sections["focus"], placeholders)
        for item in (
            existing_highlights
            + focus_items
            + [_clean_highlight_text(x) for x in highlight_in if x.strip()]
        ):
            if item and item not in seen_hl:
                seen_hl.add(item)
                merged_highlights.append(item)
        highlights_changed = merged_highlights != existing_highlights or (
            bool(merged_highlights) and "highlights" not in fm
        )
        if merged_highlights or "highlights" in fm:
            fm["highlights"] = merged_highlights

        if created or added_total > 0 or projects_changed or highlights_changed:
            if created:
                fm["updated"] = date_str
            else:
                prev_updated = fm.get("updated")
                if isinstance(prev_updated, str) and ISO_DATE_RE.fullmatch(prev_updated):
                    fm["updated"] = max(prev_updated, today_str)
                else:
                    fm["updated"] = today_str
            content = join_frontmatter(
                fm, body, canonical_order=schema.get("canonical_field_order")
            )
            atomic_write_text(target, content)

        validation = run_sync_on_save(target, vault_root, schema_data=schema)
        validation["created"] = created
        validation["added_entries"] = added_total
        validation["redacted"] = bool(redact and secret_hits)
        return validation
