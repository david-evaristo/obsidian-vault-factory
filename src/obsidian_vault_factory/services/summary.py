"""Multi-source daily collection, optional Antigravity transcript reader, and review generator."""

from __future__ import annotations

import calendar
import datetime as dt
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from obsidian_vault_factory.core.config import (
    get_daily_config,
    get_discovery_config,
    get_reviews_config,
    load_schema,
    require_vault_dir,
)
from obsidian_vault_factory.core.locking import (
    atomic_write_text,
    note_lock_key,
    vault_file_lock,
)
from obsidian_vault_factory.core.markdown_model import (
    extract_wikilink_target,
    join_frontmatter,
    split_frontmatter,
)
from obsidian_vault_factory.core.secrets import redact_secrets
from obsidian_vault_factory.core.vault_paths import (
    daily_note_path,
    monthly_note_path,
    week_date_range,
    weekly_note_path,
)
from obsidian_vault_factory.services.notes import run_sync_on_save

USER_REQUEST_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.DOTALL)
METADATA_TAG_RE = re.compile(r"<ADDITIONAL_METADATA>.*?</ADDITIONAL_METADATA>", re.DOTALL)
VALID_ID_PREFIX_RE = re.compile(r"^[A-Za-z0-9\-]+$")
SKIP_DIR_NAMES = {"node_modules", ".venv", "venv", "__pycache__"}


def _iter_dates(date_start: str, date_end: str) -> list[str]:
    cur = dt.date.fromisoformat(date_start)
    end = dt.date.fromisoformat(date_end)
    out: list[str] = []
    while cur <= end:
        out.append(cur.isoformat())
        cur += dt.timedelta(days=1)
    return out


def discover_git_repos(
    vault_root: Path,
    projects_root: Path | None = None,
    obsidian_root: Path | None = None,
    project_subdirs: tuple[str, ...] = (),
    vault_names: tuple[str, ...] = (),
) -> list[tuple[str, Path]]:
    """Discover Git repositories: active vault + optional projects_root + configured vaults."""
    repos: list[tuple[str, Path]] = []
    seen: set[Path] = set()

    def add_if_git(label: str, path: Path) -> None:
        if not path.is_dir():
            return
        resolved = path.resolve()
        if resolved in seen:
            return
        if (path / ".git").exists():
            seen.add(resolved)
            repos.append((label, path))

    # Always include the active vault when it is a Git repository.
    add_if_git(f"vault/{vault_root.name}", vault_root)

    if projects_root is not None and projects_root.is_dir():
        bases: list[tuple[str, Path]]
        if project_subdirs:
            bases = [(sub, projects_root / sub) for sub in project_subdirs]
        else:
            bases = [
                (child.name, child)
                for child in sorted(projects_root.iterdir())
                if child.is_dir()
                and not child.name.startswith(".")
                and child.name not in SKIP_DIR_NAMES
            ]

        for base_label, base in bases:
            if not base.is_dir():
                continue
            if (base / ".git").exists():
                add_if_git(base_label, base)
                continue
            for child in sorted(base.iterdir()):
                if not child.is_dir() or child.name.startswith(".") or child.name in SKIP_DIR_NAMES:
                    continue
                if (child / ".git").exists():
                    add_if_git(f"{base_label}/{child.name}", child)
                else:
                    for grand in sorted(child.iterdir()):
                        if (
                            grand.is_dir()
                            and not grand.name.startswith(".")
                            and grand.name not in SKIP_DIR_NAMES
                        ):
                            add_if_git(f"{base_label}/{child.name}/{grand.name}", grand)

    if obsidian_root is not None and obsidian_root.is_dir() and vault_names:
        for vault_name in vault_names:
            add_if_git(f"vault/{vault_name}", obsidian_root / vault_name)

    return repos


def collect_existing_daily(
    date_str: str,
    vault_root: Path,
    schema_data: dict[str, Any],
) -> tuple[str, str]:
    """Return formatted markdown section and raw text for an existing daily note."""
    dpath = daily_note_path(vault_root, date_str, schema_data=schema_data)
    rel = dpath.relative_to(vault_root).as_posix()
    lines: list[str] = [f"## 1. Existing daily note (`{rel}`)"]
    if dpath.is_file():
        content = dpath.read_text(encoding="utf-8").strip()
        lines.append(content)
        return "\n".join(lines), content
    lines.append(f"- No daily note exists yet for `{date_str}`.")
    return "\n".join(lines), ""


def collect_git_logs(
    date_start: str,
    date_end: str,
    vault_root: Path,
    projects_root: Path | None = None,
    obsidian_root: Path | None = None,
    project_subdirs: tuple[str, ...] = (),
    vault_names: tuple[str, ...] = (),
    heading: str = "## 2. Git log across repositories",
) -> str:
    """Collect oneline git log + capped stat output across discovered repositories."""
    lines: list[str] = [heading]
    found_any = False
    since = f"{date_start} 00:00:00"
    until = f"{date_end} 23:59:59"

    repos = discover_git_repos(
        vault_root=vault_root,
        projects_root=projects_root,
        obsidian_root=obsidian_root,
        project_subdirs=project_subdirs,
        vault_names=vault_names,
    )
    for label, repo_path in repos:
        try:
            proc = subprocess.run(
                [
                    "git",
                    "--no-optional-locks",
                    "-C",
                    str(repo_path),
                    "log",
                    f"--since={since}",
                    f"--until={until}",
                    "--oneline",
                    "--stat",
                    "--stat-count=15",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                env={**os.environ, "LC_ALL": "C"},
                check=False,
            )
        except subprocess.TimeoutExpired:
            lines.append(f"### `{label}`")
            lines.append("- Git log timed out after 30s (skipped).")
            continue
        out = proc.stdout.strip()
        if proc.returncode == 0 and out:
            found_any = True
            lines.append(f"### `{label}`")
            lines.append("```text")
            lines.append(out)
            lines.append("```")

    if not found_any:
        label_period = date_start if date_start == date_end else f"{date_start}..{date_end}"
        lines.append(f"- No commits recorded in {label_period}.")
    return "\n".join(lines)


def collect_session_radar(
    date_str: str,
    antigravity_dir: Path | None,
    daily_text: str = "",
) -> str:
    """Collect optional Antigravity session metadata with graceful degradation."""
    lines: list[str] = ["## 3. Session radar (optional Antigravity integration)"]
    if antigravity_dir is None or not antigravity_dir.is_dir():
        lines.append("- Antigravity session directory not configured or not found (skipped).")
        return "\n".join(lines)

    meta_path = antigravity_dir / "cache" / "conversation_metadata.json"
    if not meta_path.is_file():
        lines.append("- `conversation_metadata.json` not found (skipped).")
        return "\n".join(lines)

    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        lines.append(f"- Invalid or unreadable `conversation_metadata.json`: {exc}")
        return "\n".join(lines)

    convs = data.get("conversations", {})
    rows: list[tuple[str, str, str]] = []
    for cid, info in convs.items():
        if not isinstance(info, dict) or info.get("is_internal"):
            continue
        mtime = str(info.get("last_modified_time", ""))
        if not mtime.startswith(date_str):
            continue
        summary_obj = info.get("summary")
        title_raw = summary_obj.get("Title", "") if isinstance(summary_obj, dict) else ""
        title = str(title_raw).strip() or "(untitled)"
        rows.append((mtime[:19].replace("T", " "), str(cid)[:8], title))

    if not rows:
        lines.append(f"- No sessions found for {date_str}.")
    else:
        for ts, short_id, title in sorted(rows):
            status = "covered" if (daily_text and short_id in daily_text) else "uncovered"
            marker = f"[{status}]" if daily_text else ""
            lines.append(f"- `{ts}` · `{short_id}` · {title} {marker}".rstrip())
    return "\n".join(lines)


def _clean_user_content(raw: str) -> str:
    match = USER_REQUEST_RE.search(raw)
    if match:
        return match.group(1).strip()
    return METADATA_TAG_RE.sub("", raw).strip()


def extract_transcript(
    id_prefix: str,
    antigravity_dir: Path | None,
    max_chars: int = 600,
) -> str:
    """Selectively extract redacted user/assistant messages from an Antigravity transcript."""
    if max_chars <= 0:
        raise ValueError("max_chars must be a positive integer.")
    if not VALID_ID_PREFIX_RE.fullmatch(id_prefix):
        raise ValueError(
            f"Invalid session prefix: '{id_prefix}'. Use only letters, digits, and hyphens."
        )
    if antigravity_dir is None or not antigravity_dir.is_dir():
        raise FileNotFoundError(
            "Antigravity directory is not configured or does not exist. "
            "Pass --antigravity-dir or set OVF_ANTIGRAVITY_DIR."
        )

    brain_dir = antigravity_dir / "brain"
    matches: list[tuple[str, Path]] = []
    if brain_dir.is_dir():
        for entry in sorted(brain_dir.iterdir()):
            if entry.is_dir() and entry.name.startswith(id_prefix):
                tpath = entry / ".system_generated" / "logs" / "transcript.jsonl"
                if tpath.is_file():
                    matches.append((entry.name, tpath))

    if not matches:
        raise FileNotFoundError(f"Session '{id_prefix}' not found in {brain_dir}.")
    if len(matches) > 1:
        candidates = ", ".join(cid[:8] for cid, _ in matches)
        raise ValueError(f"Prefix '{id_prefix}' is ambiguous; matching sessions: {candidates}")

    conv_id, transcript_path = matches[0]
    lines: list[str] = [f"# Selective transcript extract for session `{conv_id[:8]}`"]

    with transcript_path.open(encoding="utf-8") as fh:
        for raw_line in fh:
            raw_line = raw_line.strip()
            if not raw_line:
                continue
            try:
                obj = json.loads(raw_line)
            except json.JSONDecodeError:
                continue
            step_type = obj.get("type")
            content = obj.get("content")
            if not isinstance(content, str) or not content.strip():
                continue

            if step_type == "USER_INPUT" and obj.get("source") == "USER_EXPLICIT":
                cleaned = redact_secrets(_clean_user_content(content))
                if len(cleaned) > max_chars:
                    cleaned = cleaned[:max_chars].rstrip() + "..."
                lines.append(f"\n**[User]** {cleaned}")
            elif step_type == "PLANNER_RESPONSE" and not obj.get("tool_calls"):
                cleaned = redact_secrets(content.strip())
                if len(cleaned) > max_chars:
                    cleaned = cleaned[:max_chars].rstrip() + "..."
                lines.append(f"\n**[Assistant]** {cleaned}")

    return "\n".join(lines)


def collect_day(
    date_str: str,
    vault_root: Path,
    projects_root: Path | None = None,
    obsidian_root: Path | None = None,
    antigravity_dir: Path | None = None,
    include_sessions: bool = True,
    schema_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Collect daily evidence across existing note, git logs, and optional session radar."""
    require_vault_dir(vault_root)
    dt.date.fromisoformat(date_str)
    schema = schema_data if schema_data is not None else load_schema(vault_root=vault_root)
    discovery = get_discovery_config(schema)
    daily_sec, daily_text = collect_existing_daily(date_str, vault_root, schema)
    git_sec = collect_git_logs(
        date_str,
        date_str,
        vault_root=vault_root,
        projects_root=projects_root,
        obsidian_root=obsidian_root,
        project_subdirs=tuple(discovery["project_subdirs"]),
        vault_names=tuple(discovery["vault_names"]),
    )
    sections = [f"# Daily collection — {date_str}", daily_sec, git_sec]
    radar_sec = ""
    if include_sessions:
        radar_sec = collect_session_radar(date_str, antigravity_dir, daily_text=daily_text)
        sections.append(radar_sec)

    markdown = "\n\n".join(sections)
    return {
        "ok": True,
        "date": date_str,
        "has_daily": bool(daily_text),
        "sessions_included": include_sessions,
        "markdown": markdown,
        "sections": {
            "daily": daily_sec,
            "git": git_sec,
            "sessions": radar_sec if include_sessions else None,
        },
    }


def _collect_period_dailies(
    vault_root: Path,
    date_start: str,
    date_end: str,
    schema_data: dict[str, Any],
) -> tuple[list[str], list[str], list[str]]:
    daily_cfg = get_daily_config(schema_data)
    decisions_heading = f"## {daily_cfg['sections']['decisions']}"
    placeholders = {str(p).strip() for p in daily_cfg["placeholders"]}

    daily_links: list[str] = []
    projects_seen: set[str] = set()
    projects: list[str] = []
    decisions: list[str] = []

    for ds in _iter_dates(date_start, date_end):
        dpath = daily_note_path(vault_root, ds, schema_data=schema_data)
        if not dpath.is_file():
            continue
        daily_links.append(f"[[{ds}]]")
        fm, body, _ = split_frontmatter(dpath.read_text(encoding="utf-8"))
        if isinstance(fm, dict) and isinstance(fm.get("projects"), list):
            for proj in fm["projects"]:
                if isinstance(proj, str):
                    stem = extract_wikilink_target(proj) or proj
                    if stem not in projects_seen:
                        projects_seen.add(stem)
                        projects.append(proj)
        in_dec = False
        for line in body.splitlines():
            stripped = line.strip()
            if stripped == decisions_heading:
                in_dec = True
                continue
            if in_dec and stripped.startswith("## "):
                break
            if (
                in_dec
                and stripped.startswith("- ")
                and stripped not in placeholders
                and stripped[2:].strip()
            ):
                decisions.append(f"({ds}) {stripped[2:].strip()}")
    return daily_links, projects, decisions


def generate_weekly(
    vault_root: Path,
    week_str: str,
    projects_root: Path | None = None,
    obsidian_root: Path | None = None,
    force: bool = False,
    today_str: str | None = None,
    schema_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a weekly review note from Schema v2.0 sections/labels and daily notes."""
    require_vault_dir(vault_root)
    schema = schema_data if schema_data is not None else load_schema(vault_root=vault_root)
    rev = get_reviews_config(schema, "weekly")
    discovery = get_discovery_config(schema)
    target = weekly_note_path(vault_root, week_str, schema_data=schema)

    date_start, date_end = week_date_range(week_str)
    created = today_str or dt.date.today().isoformat()
    daily_links, projects, decisions = _collect_period_dailies(
        vault_root, date_start, date_end, schema
    )
    sections = rev["sections"]
    labels = rev["labels"]
    git_summary = collect_git_logs(
        date_start,
        date_end,
        vault_root=vault_root,
        projects_root=projects_root,
        obsidian_root=obsidian_root,
        project_subdirs=tuple(discovery["project_subdirs"]),
        vault_names=tuple(discovery["vault_names"]),
        heading=str(labels["commits_heading"]),
    )
    summary = str(rev["summary_template"]).format(
        week=week_str,
        date_start=date_start,
        date_end=date_end,
        daily_count=len(daily_links),
        project_count=len(projects),
    )[:500]
    title = str(rev["title_template"]).format(week=week_str)
    tags: list[str] = list(rev["default_tags"])

    fm: dict[str, Any] = {
        "type": "weekly",
        "title": title,
        "status": "active",
        "category": "review",
        "up": str(rev["default_up"]),
        "week": week_str,
        "date_start": date_start,
        "date_end": date_end,
        "summary": summary,
    }
    if projects:
        fm["projects"] = projects
    fm["tags"] = tags
    fm["created"] = created
    fm["updated"] = created

    body_lines = [
        f"# {title}",
        "",
        f"## {sections['executive']}",
        "",
        f"- {labels['period']}: `{date_start}` .. `{date_end}`.",
        f"- {labels['dailies']}: {', '.join(daily_links) if daily_links else labels['none']}.",
        "",
        f"## {sections['deliveries']}",
        "",
        *([f"- {proj}" for proj in projects] if projects else [f"- {labels['no_projects']}"]),
        "",
        git_summary,
        "",
        f"## {sections['decisions']}",
        "",
        *([f"- {dec}" for dec in decisions] if decisions else [f"- {labels['no_decisions']}"]),
        "",
        f"## {sections['next_steps']}",
        "",
        f"- [ ] {labels['next_steps_todo']}",
        "",
    ]
    content = join_frontmatter(
        fm, "\n".join(body_lines), canonical_order=schema.get("canonical_field_order")
    )

    with vault_file_lock(vault_root, note_lock_key(vault_root, target)):
        if target.is_file() and not force:
            return {
                "ok": False,
                "path": target.relative_to(vault_root).as_posix(),
                "reason": f"File already exists ({target.name}). Use --force to overwrite.",
            }
        atomic_write_text(target, content)
        return run_sync_on_save(target, vault_root, schema_data=schema)


def generate_monthly(
    vault_root: Path,
    month_str: str,
    projects_root: Path | None = None,
    obsidian_root: Path | None = None,
    force: bool = False,
    today_str: str | None = None,
    schema_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a monthly review note from Schema v2.0 sections/labels and daily notes."""
    require_vault_dir(vault_root)
    schema = schema_data if schema_data is not None else load_schema(vault_root=vault_root)
    rev = get_reviews_config(schema, "monthly")
    discovery = get_discovery_config(schema)
    target = monthly_note_path(vault_root, month_str, schema_data=schema)

    year_s, mon_s = month_str.split("-")
    year, mon = int(year_s), int(mon_s)
    last_day = calendar.monthrange(year, mon)[1]
    date_start = f"{year:04d}-{mon:02d}-01"
    date_end = f"{year:04d}-{mon:02d}-{last_day:02d}"
    created = today_str or dt.date.today().isoformat()

    daily_links, projects, decisions = _collect_period_dailies(
        vault_root, date_start, date_end, schema
    )
    sections = rev["sections"]
    labels = rev["labels"]
    git_summary = collect_git_logs(
        date_start,
        date_end,
        vault_root=vault_root,
        projects_root=projects_root,
        obsidian_root=obsidian_root,
        project_subdirs=tuple(discovery["project_subdirs"]),
        vault_names=tuple(discovery["vault_names"]),
        heading=str(labels["commits_heading"]),
    )
    summary = str(rev["summary_template"]).format(
        month=month_str,
        daily_count=len(daily_links),
        project_count=len(projects),
    )[:500]
    title = str(rev["title_template"]).format(month=month_str)
    tags: list[str] = list(rev["default_tags"])

    fm: dict[str, Any] = {
        "type": "monthly",
        "title": title,
        "status": "active",
        "category": "review",
        "up": str(rev["default_up"]),
        "month": month_str,
        "summary": summary,
    }
    if projects:
        fm["projects"] = projects
    fm["tags"] = tags
    fm["created"] = created
    fm["updated"] = created

    body_lines = [
        f"# {title}",
        "",
        f"## {sections['executive']}",
        "",
        f"- {labels['period']}: `{date_start}` .. `{date_end}`.",
        f"- {labels['dailies']}: {', '.join(daily_links) if daily_links else labels['none']}.",
        "",
        f"## {sections['milestones']}",
        "",
        *([f"- {proj}" for proj in projects] if projects else [f"- {labels['no_projects']}"]),
        "",
        git_summary,
        "",
        f"## {sections['decisions']}",
        "",
        *([f"- {dec}" for dec in decisions] if decisions else [f"- {labels['no_decisions']}"]),
        "",
        f"## {sections['next_focus']}",
        "",
        f"- [ ] {labels['next_focus_todo']}",
        "",
    ]
    content = join_frontmatter(
        fm, "\n".join(body_lines), canonical_order=schema.get("canonical_field_order")
    )

    with vault_file_lock(vault_root, note_lock_key(vault_root, target)):
        if target.is_file() and not force:
            return {
                "ok": False,
                "path": target.relative_to(vault_root).as_posix(),
                "reason": f"File already exists ({target.name}). Use --force to overwrite.",
            }
        atomic_write_text(target, content)
        return run_sync_on_save(target, vault_root, schema_data=schema)
