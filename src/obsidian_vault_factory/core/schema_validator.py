"""Schema matcher and note validator with in-memory text validation support."""

from __future__ import annotations

import datetime as dt
import fnmatch
import re
from pathlib import Path
from typing import Any

from obsidian_vault_factory.core.config import load_schema
from obsidian_vault_factory.core.markdown_model import extract_h2_sections, split_frontmatter
from obsidian_vault_factory.core.secrets import find_secrets
from obsidian_vault_factory.core.vault_paths import ISO_DATE_RE, ISO_MONTH_RE, ISO_WEEK_RE


def _match_segments(rel_parts: list[str], pat_parts: list[str]) -> bool:
    if not pat_parts:
        return not rel_parts
    head, *rest = pat_parts
    if head == "**":
        if _match_segments(rel_parts, rest):
            return True
        return bool(rel_parts) and _match_segments(rel_parts[1:], pat_parts)
    if not rel_parts:
        return False
    return fnmatch.fnmatch(rel_parts[0], head) and _match_segments(rel_parts[1:], rest)


def _matches_pattern(rel_path: str, pattern: str) -> bool:
    if "/" not in pattern:
        return rel_path == pattern
    return _match_segments(rel_path.split("/"), pattern.split("/"))


def match_schema(
    rel_path: str,
    schema_data: dict[str, Any],
) -> tuple[str | None, dict[str, Any] | None]:
    """Return (schema_name, schema_spec) for a vault-relative POSIX path."""
    file_name = Path(rel_path).name
    schemas: dict[str, Any] = schema_data.get("schemas", {})
    for name, spec in schemas.items():
        excludes = spec.get("exclude_prefixes", [])
        if any(file_name.startswith(pref) for pref in excludes):
            continue
        for pattern in spec.get("path_patterns", []):
            if _matches_pattern(rel_path, pattern):
                return name, spec
    return None, None


def _check_type(value: Any, expected_type: str) -> bool:
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "object":
        return isinstance(value, dict)
    return True


def validate_note_text(
    rel_path: str,
    text: str,
    schema_data: dict[str, Any],
) -> dict[str, Any]:
    """Validate note content in memory against schema rules and secret patterns."""
    fm, body, parse_error = split_frontmatter(text)
    schema_name, spec = match_schema(rel_path, schema_data)
    issues: list[str] = []
    warnings: list[str] = []
    secret_issues = find_secrets(text)
    file_path = Path(rel_path)

    if parse_error:
        issues.append(parse_error)
        return {
            "ok": False,
            "path": rel_path,
            "schema": schema_name,
            "validation_issues": issues,
            "secret_issues": secret_issues,
            "warnings": warnings,
        }

    if fm is None:
        issues.append("Missing YAML frontmatter.")
        return {
            "ok": False,
            "path": rel_path,
            "schema": schema_name,
            "validation_issues": issues,
            "secret_issues": secret_issues,
            "warnings": warnings,
        }

    base_defs = schema_data.get("$defs", {}).get("base", {})
    base_props = base_defs.get("properties", {})
    base_required = base_defs.get("required", [])

    for field in base_required:
        value = fm.get(field)
        if field not in fm or value is None or (isinstance(value, str) and not value.strip()):
            issues.append(f"Missing or empty required field: '{field}'.")

    require_up = bool(spec.get("require_up", True)) if spec is not None else ("up" in base_required)
    if require_up:
        up_val = fm.get("up")
        if not isinstance(up_val, str) or not re.fullmatch(r"\[\[[^\]]+\]\]", up_val.strip()):
            issues.append("Required field 'up' is missing or not in '[[Note]]' format.")

    for field, prop in base_props.items():
        if field not in fm or fm[field] is None:
            continue
        val = fm[field]
        expected_type = prop.get("type")
        if expected_type and not _check_type(val, expected_type):
            issues.append(f"Field '{field}' must be of type {expected_type}.")
            continue
        if "enum" in prop and val not in prop["enum"]:
            issues.append(f"Invalid value in '{field}': '{val}' (expected: {prop['enum']}).")
        if "pattern" in prop and isinstance(val, str) and not re.fullmatch(prop["pattern"], val):
            issues.append(f"Invalid format in '{field}': '{val}'.")
        if expected_type == "array":
            if "minItems" in prop and len(val) < prop["minItems"]:
                issues.append(f"Field '{field}' requires at least {prop['minItems']} item(s).")
            item_spec = prop.get("items", {})
            for idx, item in enumerate(val):
                if "type" in item_spec and not _check_type(item, item_spec["type"]):
                    issues.append(f"Item {idx} in '{field}' must be {item_spec['type']}.")
                elif (
                    "pattern" in item_spec
                    and isinstance(item, str)
                    and not re.fullmatch(item_spec["pattern"], item)
                ):
                    issues.append(f"Item '{item}' in '{field}' does not match expected format.")

    if schema_name is None or spec is None:
        if schema_data.get("schemas"):
            warnings.append(f"No specific schema mapped for '{rel_path}'.")
        return {
            "ok": len(issues) == 0 and len(secret_issues) == 0,
            "path": rel_path,
            "schema": None,
            "validation_issues": issues,
            "secret_issues": secret_issues,
            "warnings": warnings,
        }

    for key in ("type", "category", "status"):
        allowed = spec.get(key)
        if allowed and key in fm and fm[key] not in allowed:
            issues.append(
                f"Schema '{schema_name}': invalid '{key}'='{fm[key]}' (expected: {allowed})."
            )

    field_types = spec.get("field_types", {})
    for field in spec.get("required_fields", []):
        if field not in fm or fm[field] is None:
            issues.append(f"Schema '{schema_name}': missing required field '{field}'.")
            continue
        if field in field_types and not _check_type(fm[field], field_types[field]):
            issues.append(
                f"Schema '{schema_name}': field '{field}' must be {field_types[field]}."
            )

    if schema_name == "doc" and spec.get("doc_prefix_map"):
        doc_kind = fm.get("doc_kind")
        allowed_kinds = spec.get("doc_kind_enum", [])
        if doc_kind is not None and allowed_kinds and doc_kind not in allowed_kinds:
            issues.append(f"Invalid 'doc_kind': '{doc_kind}' (expected: {allowed_kinds}).")
        prefix_map = spec["doc_prefix_map"]
        fname = file_path.name
        matched_prefix = next((p for p in prefix_map if fname.startswith(p)), None)
        if matched_prefix is None:
            issues.append(
                f"Filename '{fname}' must start with one of: {list(prefix_map.keys())}."
            )
        elif doc_kind and prefix_map[matched_prefix] != doc_kind:
            issues.append(
                f"Prefix '{matched_prefix}' requires doc_kind='{prefix_map[matched_prefix]}', "
                f"found '{doc_kind}'."
            )

    if schema_name == "daily" and isinstance(fm.get("date"), str):
        date_val = fm["date"]
        if not ISO_DATE_RE.fullmatch(date_val):
            issues.append(f"Invalid 'date' value: '{date_val}'.")
        else:
            try:
                dt.date.fromisoformat(date_val)
            except ValueError:
                issues.append(f"Non-existent calendar date in 'date': '{date_val}'.")
        if file_path.stem != date_val:
            warnings.append(f"Filename '{file_path.name}' differs from date='{date_val}'.")

    if schema_name == "weekly":
        week_val = fm.get("week")
        if isinstance(week_val, str):
            if not ISO_WEEK_RE.fullmatch(week_val):
                issues.append(f"Invalid 'week' value: '{week_val}' (use YYYY-Www).")
            else:
                year_s, w_s = week_val.split("-W")
                try:
                    dt.date.fromisocalendar(int(year_s), int(w_s), 1)
                except ValueError:
                    issues.append(f"Non-existent ISO week in 'week': '{week_val}'.")
        for df in ("date_start", "date_end"):
            dv = fm.get(df)
            if isinstance(dv, str):
                if not ISO_DATE_RE.fullmatch(dv):
                    issues.append(f"Invalid '{df}' value: '{dv}'.")
                else:
                    try:
                        dt.date.fromisoformat(dv)
                    except ValueError:
                        issues.append(f"Non-existent calendar date in '{df}': '{dv}'.")

    if schema_name == "monthly":
        month_val = fm.get("month")
        if isinstance(month_val, str) and not ISO_MONTH_RE.fullmatch(month_val):
            issues.append(f"Invalid 'month' value: '{month_val}' (use YYYY-MM).")

    max_summary = spec.get("summary_max_length")
    if max_summary and isinstance(fm.get("summary"), str) and len(fm["summary"]) > max_summary:
        issues.append(f"Field 'summary' exceeds {max_summary} characters ({len(fm['summary'])}).")

    required_sections = spec.get("required_sections", [])
    if required_sections:
        found_h2 = set(extract_h2_sections(body))
        for section in required_sections:
            if section not in found_h2:
                issues.append(f"Missing required section: '## {section}'.")

    ok = len(issues) == 0 and len(secret_issues) == 0
    return {
        "ok": ok,
        "path": rel_path,
        "schema": schema_name,
        "validation_issues": issues,
        "secret_issues": secret_issues,
        "warnings": warnings,
    }


def validate_note(
    note_path: Path,
    vault_root: Path,
    schema_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate a single markdown note on disk against the schema and secret rules."""
    schema = schema_data if schema_data is not None else load_schema(vault_root=vault_root)
    rel_path = note_path.resolve().relative_to(vault_root.resolve()).as_posix()
    text = note_path.read_text(encoding="utf-8")
    return validate_note_text(rel_path, text, schema)
