"""Tests for summary collection, git discovery, optional Antigravity radar, and reviews."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from obsidian_vault_factory.services.summary import (
    collect_day,
    discover_git_repos,
    extract_transcript,
    generate_monthly,
    generate_weekly,
)


def _git(cwd: Path, *args: str, env_extra: dict[str, str] | None = None) -> None:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _make_repo(path: Path, message: str, date_iso: str, file_count: int = 1) -> None:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-b", "main")
    _git(path, "config", "user.name", "Test")
    _git(path, "config", "user.email", "test@example.com")
    for idx in range(file_count):
        (path / f"f_{idx:02d}.txt").write_text("sample\n", encoding="utf-8")
    _git(path, "add", ".")
    _git(
        path,
        "commit",
        "-m",
        message,
        env_extra={"GIT_AUTHOR_DATE": date_iso, "GIT_COMMITTER_DATE": date_iso},
    )


def _seed_summary_workspace(root: Path) -> tuple[Path, Path, Path, Path]:
    vault = root / "Obsidian" / "main-vault"
    projects = root / "Projects"
    obsidian = root / "Obsidian"
    agy_dir = root / "antigravity-cli"

    (vault / "Daily" / "2026" / "12").mkdir(parents=True)
    (vault / "Reviews" / "Weekly").mkdir(parents=True)
    (vault / "Reviews" / "Monthly").mkdir(parents=True)
    (vault / "Reviews" / "INDEX-Reviews.md").write_text(
        "---\ntype: index\ntitle: Reviews\nstatus: active\ncategory: review\n"
        "up: '[[Home]]'\ntags: [review/index]\ncreated: 2026-12-27\nupdated: 2026-12-27\n---\n",
        encoding="utf-8",
    )
    (vault / "Projects").mkdir(parents=True)
    (vault / "Projects" / "demo.md").write_text(
        "---\ntype: project\ntitle: Demo\nstatus: active\ncategory: projects\n"
        "up: '[[Home]]'\ntags: [project]\ncreated: 2026-12-23\nupdated: 2026-12-23\n---\n",
        encoding="utf-8",
    )

    _make_repo(vault, "docs: vault commit", "2026-12-23T09:00:00-03:00")
    _make_repo(projects / "apps" / "demo", "fix: today commit", "2026-12-23T11:30:00-03:00")
    _make_repo(
        projects / "apps" / "group" / "nested",
        "feat: nested big commit",
        "2026-12-23T12:00:00-03:00",
        file_count=22,
    )
    _make_repo(projects / "archive" / "old", "chore: old commit", "2026-12-23T10:00:00-03:00")

    (agy_dir / "cache").mkdir(parents=True)
    meta = {
        "conversations": {
            "aaaa1111-0000-0000-0000-000000000001": {
                "summary": {"ID": "aaaa1111-0000-0000-0000-000000000001", "Title": "Today session"},
                "is_internal": False,
                "last_modified_time": "2026-12-23T14:15:00-03:00",
            },
            "bbbb2222-0000-0000-0000-000000000002": {
                "summary": {"ID": "bbbb2222-0000-0000-0000-000000000002", "Title": "Internal"},
                "is_internal": True,
                "last_modified_time": "2026-12-23T14:20:00-03:00",
            },
        }
    }
    (agy_dir / "cache" / "conversation_metadata.json").write_text(
        json.dumps(meta), encoding="utf-8"
    )

    tdir = (
        agy_dir / "brain" / "aaaa1111-0000-0000-0000-000000000001" / ".system_generated" / "logs"
    )
    tdir.mkdir(parents=True)
    lines = [
        {
            "step_index": 0,
            "source": "USER_EXPLICIT",
            "type": "USER_INPUT",
            "content": (
                "<USER_REQUEST>\nConfigure deploy with API_KEY=supersecretvalue123\n"
                "</USER_REQUEST>\n<ADDITIONAL_METADATA>\nignore\n</ADDITIONAL_METADATA>"
            ),
        },
        {
            "step_index": 1,
            "source": "MODEL",
            "type": "PLANNER_RESPONSE",
            "content": (
                "Picked stdlib locking. Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc.def."
            ),
        },
    ]
    (tdir / "transcript.jsonl").write_text(
        "\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8"
    )
    return vault, projects, obsidian, agy_dir


def test_collect_discovers_vault_nested_repos_and_filters_subdirs(tmp_path: Path) -> None:
    vault, projects, obsidian, agy_dir = _seed_summary_workspace(tmp_path)
    schema = {
        "discovery": {"project_subdirs": ["apps"], "vault_names": []},
    }
    collected = collect_day(
        "2026-12-23",
        vault_root=vault,
        projects_root=projects,
        obsidian_root=obsidian,
        antigravity_dir=agy_dir,
        include_sessions=True,
        schema_data=schema,
    )
    md = collected["markdown"]
    assert "vault commit" in md
    assert "fix: today commit" in md
    assert "nested big commit" in md
    assert "22 files changed" in md
    assert "f_21.txt" not in md
    assert "old commit" not in md
    assert "aaaa1111" in md
    assert "Internal" not in md

    no_sessions = collect_day(
        "2026-12-23",
        vault_root=vault,
        projects_root=projects,
        obsidian_root=obsidian,
        antigravity_dir=agy_dir,
        include_sessions=False,
        schema_data=schema,
    )
    assert no_sessions["sessions_included"] is False
    assert "Session radar" not in no_sessions["markdown"]

    missing_agy = collect_day(
        "2026-12-23",
        vault_root=vault,
        projects_root=projects,
        antigravity_dir=tmp_path / "missing-agy",
        include_sessions=True,
        schema_data=schema,
    )
    assert "skipped" in missing_agy["markdown"]


def test_transcript_redacts_secrets_and_rejects_invalid_prefix(tmp_path: Path) -> None:
    _, _, _, agy_dir = _seed_summary_workspace(tmp_path)
    text = extract_transcript("aaaa1111", agy_dir)
    assert "Picked stdlib locking" in text
    assert "supersecretvalue123" not in text
    assert "[REDACTED]" in text

    with pytest.raises(ValueError):
        extract_transcript("*", agy_dir)
    with pytest.raises(FileNotFoundError):
        extract_transcript("zzzz9999", agy_dir)


def test_weekly_and_monthly_generation_and_overwrite_guard(tmp_path: Path) -> None:
    vault, projects, obsidian, _ = _seed_summary_workspace(tmp_path)
    (vault / "Daily" / "2026" / "12" / "2026-12-23.md").write_text(
        "---\ntype: daily\ntitle: Daily\nstatus: active\ncategory: daily\n"
        "up: '[[Home]]'\ndate: 2026-12-23\nprojects:\n  - '[[demo]]'\ntags: [daily]\n"
        "created: 2026-12-23\nupdated: 2026-12-23\n---\n\n"
        "## Decisions & Pivots\n\n- **[demo]** *Initial idea:* A -> *Result:* B\n",
        encoding="utf-8",
    )

    w1 = generate_weekly(vault, "2026-W52", projects_root=projects, obsidian_root=obsidian)
    assert w1["ok"] is True, w1
    wfile = vault / "Reviews" / "Weekly" / "2026-W52.md"
    assert "[[2026-12-23]]" in wfile.read_text(encoding="utf-8")

    w2 = generate_weekly(vault, "2026-W52", projects_root=projects, obsidian_root=obsidian)
    assert w2["ok"] is False
    assert "--force" in w2["reason"]

    m1 = generate_monthly(vault, "2026-12", projects_root=projects, obsidian_root=obsidian)
    assert m1["ok"] is True, m1
    mfile = vault / "Reviews" / "Monthly" / "2026-12.md"
    assert "[[demo]]" in mfile.read_text(encoding="utf-8")


def test_summary_edge_cases_decisions_yaml_and_ambiguity(tmp_path: Path) -> None:
    vault, projects, obsidian, agy_dir = _seed_summary_workspace(tmp_path)
    # Non-bold decision + placeholder + apostrophe in project name
    (vault / "Projects" / "owner's-app.md").write_text(
        "---\ntype: project\ntitle: Owner's App\nstatus: active\ncategory: projects\n"
        "up: '[[Home]]'\ntags: [project]\ncreated: 2026-12-23\nupdated: 2026-12-23\n---\n",
        encoding="utf-8",
    )
    (vault / "Daily" / "2026" / "12" / "2026-12-23.md").write_text(
        "---\ntype: daily\ntitle: Daily\nstatus: active\ncategory: daily\n"
        "up: '[[Home]]'\ndate: 2026-12-23\nprojects:\n  - \"[[owner's-app]]\"\ntags: [daily]\n"
        "created: 2026-12-23\nupdated: 2026-12-23\n---\n\n"
        "## Decisions & Pivots\n\n- \n- Chose PyYAML over custom parser\n",
        encoding="utf-8",
    )

    w = generate_weekly(vault, "2026-W52", projects_root=projects, obsidian_root=obsidian)
    assert w["ok"] is True, w
    wtext = (vault / "Reviews" / "Weekly" / "2026-W52.md").read_text(encoding="utf-8")
    assert "Chose PyYAML over custom parser" in wtext
    assert "owner's-app" in wtext

    # summary: null in metadata must not crash
    meta_path = agy_dir / "cache" / "conversation_metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["conversations"]["cccc3333-0000-0000-0000-000000000003"] = {
        "summary": None,
        "is_internal": False,
        "last_modified_time": "2026-12-23T15:00:00-03:00",
    }
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    collected = collect_day(
        "2026-12-23",
        vault_root=vault,
        projects_root=projects,
        antigravity_dir=agy_dir,
        include_sessions=True,
    )
    assert "(untitled)" in collected["markdown"]

    # Ambiguous session prefix and invalid max_chars
    tdir2 = (
        agy_dir / "brain" / "aaaa9999-0000-0000-0000-000000000009" / ".system_generated" / "logs"
    )
    tdir2.mkdir(parents=True)
    (tdir2 / "transcript.jsonl").write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="ambiguous"):
        extract_transcript("aaaa", agy_dir)
    with pytest.raises(ValueError, match="positive integer"):
        extract_transcript("aaaa1111", agy_dir, max_chars=0)

    # discover_git_repos does not descend into already-matched git repos
    parent_repo = projects / "top-repo"
    _make_repo(parent_repo, "init top", "2026-12-23T10:00:00-03:00")
    _make_repo(parent_repo / "nested-repo", "init nested", "2026-12-23T10:00:00-03:00")
    found = discover_git_repos(
        vault_root=vault,
        projects_root=projects,
        project_subdirs=("top-repo",),
    )
    labels = [label for label, _ in found]
    assert "top-repo" in labels
    assert "top-repo/nested-repo" not in labels
