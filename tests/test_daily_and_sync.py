"""Tests for daily note appending, concurrency locking, highlights, and custom Schema v2.0."""

from __future__ import annotations

import concurrent.futures
import json
from pathlib import Path

import pytest

from obsidian_vault_factory.core.locking import vault_lock_path
from obsidian_vault_factory.services.notes import append_daily, run_sync_on_save


def _seed_vault(vault: Path) -> None:
    (vault / "Home.md").write_text(
        "---\ntype: dashboard\ntitle: Home\nstatus: active\ncategory: hub\n"
        "tags: [hub/home]\ncreated: 2026-12-27\nupdated: 2026-12-27\n---\n",
        encoding="utf-8",
    )
    (vault / "Projects").mkdir(parents=True)
    for name in ("alpha", "beta"):
        (vault / "Projects" / f"{name}.md").write_text(
            f"---\ntype: project\ntitle: {name}\nstatus: active\ncategory: projects\n"
            f"up: '[[Home]]'\ntags: [project]\ncreated: 2026-12-27\nupdated: 2026-12-27\n---\n",
            encoding="utf-8",
        )


def test_creates_daily_is_idempotent_and_syncs_highlights(tmp_path: Path) -> None:
    _seed_vault(tmp_path)
    res1 = append_daily(
        tmp_path,
        "2026-12-27",
        projects=["[[alpha]]", "beta"],
        logs=["[[alpha]]: validation complete."],
        decisions=["**[alpha]** *Initial idea:* X -> *Result:* Y"],
        focus=["Ship [[alpha|Alpha Service]] with `locking`"],
        highlights=["Key milestone [[beta]]"],
    )
    assert res1["ok"] is True, res1
    assert res1["created"] is True
    daily = tmp_path / "Daily" / "2026" / "12" / "2026-12-27.md"
    text = daily.read_text(encoding="utf-8")
    assert "[[alpha]]: validation complete." in text
    assert "Ship Alpha Service with locking" in text
    assert "Key milestone beta" in text

    res2 = append_daily(
        tmp_path,
        "2026-12-27",
        projects=["[[alpha]]"],
        logs=["[[alpha]]: validation complete."],
        decisions=["**[alpha]** *Initial idea:* X -> *Result:* Y"],
        focus=["Ship [[alpha|Alpha Service]] with `locking`"],
        highlights=["Key milestone [[beta]]"],
    )
    assert res2["ok"] is True, res2
    assert res2["added_entries"] == 0
    text2 = daily.read_text(encoding="utf-8")
    assert text2.count("[[alpha]]: validation complete.") == 1
    assert text2.count("Ship Alpha Service with locking") == 1


def test_blocks_secrets_by_default_and_redacts_when_requested(tmp_path: Path) -> None:
    _seed_vault(tmp_path)
    blocked = append_daily(
        tmp_path,
        "2026-12-28",
        logs=["Configured with API_KEY=supersecretvalue999"],
    )
    assert blocked["ok"] is False
    assert blocked["blocked"] is True
    assert not (tmp_path / "Daily" / "2026" / "12" / "2026-12-28.md").exists()

    redacted = append_daily(
        tmp_path,
        "2026-12-28",
        logs=["Configured with API_KEY=supersecretvalue999"],
        redact=True,
    )
    assert redacted["ok"] is True
    assert redacted["redacted"] is True
    content = (tmp_path / "Daily" / "2026" / "12" / "2026-12-28.md").read_text(encoding="utf-8")
    assert "supersecretvalue999" not in content
    assert "[REDACTED]" in content


def test_concurrent_appends_and_vault_lock_isolation(tmp_path: Path) -> None:
    vault_a = tmp_path / "vault-a"
    vault_b = tmp_path / "vault-b"
    vault_a.mkdir()
    vault_b.mkdir()
    _seed_vault(vault_a)
    assert vault_lock_path(vault_a, "daily-2026-12-29") != vault_lock_path(
        vault_b, "daily-2026-12-29"
    )

    def worker(idx: int) -> bool:
        res = append_daily(
            vault_a,
            "2026-12-29",
            projects=["[[alpha]]" if idx % 2 == 0 else "[[beta]]"],
            logs=[f"Concurrent entry #{idx}"],
        )
        return bool(res["ok"])

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        outcomes = list(pool.map(worker, range(12)))
    assert all(outcomes)
    content = (vault_a / "Daily" / "2026" / "12" / "2026-12-29.md").read_text(encoding="utf-8")
    for idx in range(12):
        assert f"Concurrent entry #{idx}" in content


def test_custom_v2_schema_sections_and_template(tmp_path: Path) -> None:
    _seed_vault(tmp_path)
    custom_schema = {
        "schema_version": "2.0",
        "ignored_dirs": ["Templates"],
        "ignored_files": [],
        "layout": {
            "daily_path": "Journal/{year}/{date}.md",
            "daily_template": "Templates/Custom-Daily.md",
        },
        "daily": {
            "title_template": "Journal — {date}",
            "default_up": "[[Home]]",
            "default_tags": ["journal"],
            "sections": {
                "focus": "Daily Priorities",
                "logs": "Work Log",
                "decisions": "Key Choices",
                "machine": "System Notes",
                "pending": "Next Actions",
            },
            "placeholders": ["-"],
        },
        "canonical_field_order": ["type", "title", "status", "category", "up", "date", "tags"],
        "$defs": {
            "base": {
                "required": ["type", "title", "status", "category", "tags", "created", "updated"],
                "properties": {
                    "type": {"type": "string"},
                    "tags": {"type": "array", "minItems": 1},
                },
            }
        },
        "schemas": {
            "daily": {
                "path_patterns": ["Journal/**/*.md"],
                "type": ["daily"],
                "category": ["daily"],
                "status": ["active"],
                "require_up": True,
                "required_fields": ["date", "projects"],
                "required_sections": [
                    "Daily Priorities",
                    "Work Log",
                    "Key Choices",
                    "System Notes",
                    "Next Actions",
                ],
            }
        },
    }
    schema_path = tmp_path / ".vault-factory" / "schema.json"
    schema_path.parent.mkdir()
    schema_path.write_text(json.dumps(custom_schema), encoding="utf-8")

    tpl_dir = tmp_path / "Templates"
    tpl_dir.mkdir()
    (tpl_dir / "Custom-Daily.md").write_text(
        "---\ntype: daily\ntitle: 'Journal — {{date}}'\nstatus: active\ncategory: daily\n"
        "up: '[[Home]]'\ndate: '{{date}}'\nprojects: []\ntags: [journal]\n"
        "created: '{{date}}'\nupdated: '{{date}}'\n---\n\n"
        "## Daily Priorities\n\n- [ ] \n\n## Work Log\n\n- \n\n"
        "## Key Choices\n\n- \n\n## System Notes\n\n- \n\n## Next Actions\n\n- [ ] \n",
        encoding="utf-8",
    )

    res = append_daily(
        tmp_path,
        "2026-12-27",
        projects=["[[alpha]]"],
        focus=["Finish schema v2"],
        logs=["Updated custom journal template."],
        schema_data=custom_schema,
    )
    assert res["ok"] is True, res
    journal = tmp_path / "Journal" / "2026" / "2026-12-27.md"
    assert journal.is_file()
    assert "Finish schema v2" in journal.read_text(encoding="utf-8")
    missing = run_sync_on_save(tmp_path / "does-not-exist.md", tmp_path, schema_data=custom_schema)
    assert missing["ok"] is False


def test_pending_checkbox_project_redaction_and_template_traversal(tmp_path: Path) -> None:
    _seed_vault(tmp_path)
    res = append_daily(
        tmp_path,
        "2026-12-30",
        projects=["[[alpha]]"],
        focus=["Completed task"],
        pending=["Open carry-over task"],
    )
    assert res["ok"] is True, res
    content = (tmp_path / "Daily" / "2026" / "12" / "2026-12-30.md").read_text(encoding="utf-8")
    assert "- [x] Completed task" in content
    assert "- [ ] Open carry-over task" in content

    res_redact = append_daily(
        tmp_path,
        "2026-12-30",
        projects=["API_KEY=projsecret999"],
        redact=True,
    )
    assert res_redact["redacted"] is True
    updated = (tmp_path / "Daily" / "2026" / "12" / "2026-12-30.md").read_text(encoding="utf-8")
    assert "projsecret999" not in updated
    assert "[REDACTED]" in updated

    evil_tpl = {"layout": {"daily_template": "../../etc/passwd"}}
    with pytest.raises(ValueError, match="escapes vault root"):
        append_daily(tmp_path, "2026-12-31", logs=["test"], schema_data=evil_tpl)


def test_scalar_projects_null_updated_quoted_title_and_missing_vault(tmp_path: Path) -> None:
    _seed_vault(tmp_path)
    daily = tmp_path / "Daily" / "2026" / "12" / "2026-12-27.md"
    daily.parent.mkdir(parents=True, exist_ok=True)
    daily.write_text(
        "---\ntype: daily\ntitle: Daily\nstatus: active\ncategory: daily\n"
        "up: '[[Home]]'\ndate: 2026-12-27\nprojects: '[[alpha]]'\n"
        "tags: [daily]\ncreated: 2026-12-27\nupdated:\n---\n\n"
        "## Focus\n\n## Project & Session Log\n\n## Decisions & Pivots\n\n"
        "## Machine & Backups\n\n## Carry-Over\n",
        encoding="utf-8",
    )
    res = append_daily(
        tmp_path,
        "2026-12-27",
        projects=["[[beta]]"],
        logs=["Merged scalar project"],
        updated_date="2026-12-27",
    )
    assert res["ok"] is True, res
    text = daily.read_text(encoding="utf-8")
    assert "[[alpha]]" in text
    assert "[[beta]]" in text
    assert "updated: '2026-12-27'" in text or "updated: 2026-12-27" in text
    assert "updated: None" not in text

    (tmp_path / "Owner's Home.md").write_text(
        "---\ntype: dashboard\ntitle: Owner's Home\nstatus: active\ncategory: hub\n"
        "tags: [hub/home]\ncreated: 2026-12-27\nupdated: 2026-12-27\n---\n",
        encoding="utf-8",
    )
    quoted_schema = {
        "daily": {"title_template": 'Daily "Ops" — {date}', "default_up": "[[Owner's Home]]"}
    }
    res_q = append_daily(tmp_path, "2026-12-28", logs=["Quoted check"], schema_data=quoted_schema)
    assert res_q["ok"] is True, res_q

    with pytest.raises(FileNotFoundError):
        append_daily(tmp_path / "no-such-vault", "2026-12-27", logs=["fail"])
