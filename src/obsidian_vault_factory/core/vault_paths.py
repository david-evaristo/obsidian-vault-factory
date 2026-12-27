"""Schema-driven path helpers for daily, weekly, and monthly vault notes."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any

from obsidian_vault_factory.core.config import get_layout_config

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ISO_WEEK_RE = re.compile(r"^\d{4}-W(?:0[1-9]|[1-4]\d|5[0-3])$")
ISO_MONTH_RE = re.compile(r"^\d{4}-(?:0[1-9]|1[0-2])$")


def safe_vault_path(vault_root: Path, rel: str) -> Path:
    """Resolve a relative path safely within vault_root, blocking absolute or traversal paths."""
    if not rel or not rel.strip():
        raise ValueError("Vault-relative path must not be empty.")
    rel_path = Path(rel)
    if rel_path.is_absolute():
        raise ValueError(f"Path escapes vault root: '{rel}'.")
    resolved_root = vault_root.resolve()
    candidate = (resolved_root / rel_path).resolve()
    try:
        rel_resolved = candidate.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError(f"Path escapes vault root: '{rel}'.") from exc
    return vault_root / rel_resolved


def daily_note_path(
    vault_root: Path,
    date_str: str,
    schema_data: dict[str, Any] | None = None,
) -> Path:
    """Resolve the path of a daily note using the schema layout template."""
    if not ISO_DATE_RE.fullmatch(date_str):
        raise ValueError(f"Invalid date: '{date_str}'. Use YYYY-MM-DD.")
    dt.date.fromisoformat(date_str)
    year, month, day = date_str.split("-")
    layout = get_layout_config(schema_data)
    rel = layout["daily_path"].format(year=year, month=month, day=day, date=date_str)
    return safe_vault_path(vault_root, rel)


def weekly_note_path(
    vault_root: Path,
    week_str: str,
    schema_data: dict[str, Any] | None = None,
) -> Path:
    """Resolve the path of a weekly review note using the schema layout template."""
    week_date_range(week_str)
    year = week_str.split("-W", 1)[0]
    layout = get_layout_config(schema_data)
    rel = layout["weekly_path"].format(year=year, week=week_str)
    return safe_vault_path(vault_root, rel)


def monthly_note_path(
    vault_root: Path,
    month_str: str,
    schema_data: dict[str, Any] | None = None,
) -> Path:
    """Resolve the path of a monthly review note using the schema layout template."""
    if not ISO_MONTH_RE.fullmatch(month_str):
        raise ValueError(f"Invalid month: '{month_str}'. Use YYYY-MM (e.g., 2026-12).")
    year, mon = month_str.split("-")
    layout = get_layout_config(schema_data)
    rel = layout["monthly_path"].format(year=year, month_num=mon, month=month_str)
    return safe_vault_path(vault_root, rel)


def week_date_range(week_str: str) -> tuple[str, str]:
    """Return (YYYY-MM-DD Monday, YYYY-MM-DD Sunday) for an ISO week string YYYY-Www."""
    if not ISO_WEEK_RE.fullmatch(week_str):
        raise ValueError(f"Invalid ISO week: '{week_str}'. Use YYYY-Www.")
    year_s, w_s = week_str.split("-W")
    year, week = int(year_s), int(w_s)
    start = dt.date.fromisocalendar(year, week, 1)
    end = dt.date.fromisocalendar(year, week, 7)
    return start.isoformat(), end.isoformat()
