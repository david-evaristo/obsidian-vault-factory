"""Tests for Schema v2.0 matching, hidden directory exclusion, and vault indexing."""

from __future__ import annotations

from pathlib import Path

import pytest

from obsidian_vault_factory.core.config import (
    get_daily_config,
    get_layout_config,
    load_bundled_schema,
    load_schema,
)
from obsidian_vault_factory.core.markdown_model import split_frontmatter
from obsidian_vault_factory.core.schema_validator import match_schema, validate_note_text
from obsidian_vault_factory.core.vault_indexer import build_vault_index, is_ignored_rel_path
from obsidian_vault_factory.core.vault_paths import (
    daily_note_path,
    monthly_note_path,
    weekly_note_path,
)
from obsidian_vault_factory.services.notes import check_compliance


def test_hidden_dirs_always_ignored_regression(tmp_path: Path) -> None:
    (tmp_path / "Home.md").write_text(
        "---\ntype: dashboard\ntitle: Home\nstatus: active\ncategory: hub\n"
        "tags: [hub/home]\ncreated: 2026-12-27\nupdated: 2026-12-27\n---\n",
        encoding="utf-8",
    )
    (tmp_path / ".pytest_cache").mkdir()
    (tmp_path / ".pytest_cache" / "README.md").write_text("# cache readme\n", encoding="utf-8")
    (tmp_path / ".custom_hidden" / "sub").mkdir(parents=True)
    (tmp_path / ".custom_hidden" / "sub" / "note.md").write_text(
        "no frontmatter\n", encoding="utf-8"
    )
    (tmp_path / "AGENTS.md").write_text("# root agent instructions\n", encoding="utf-8")
    (tmp_path / "Bases").mkdir()
    (tmp_path / "Bases" / "Overview.base").write_text("views: []\n", encoding="utf-8")

    assert is_ignored_rel_path(".pytest_cache/README.md", ignored_dirs={"Templates"})
    assert is_ignored_rel_path(".custom_hidden/sub/note.md", ignored_dirs={"Templates"})
    assert not is_ignored_rel_path("Docs/guide.md", ignored_dirs={"Templates"})

    report = check_compliance(tmp_path, check_all=True)
    checked_paths = [item["path"] for item in report["results"]]
    assert checked_paths == ["Home.md"]
    assert report["ok"] is True

    index = build_vault_index(tmp_path, ignored_dirs={"Templates"}, ignored_files={"AGENTS.md"})
    assert "AGENTS" in index.valid_targets
    assert "Overview" in index.valid_targets
    assert "Overview.base" in index.valid_targets
    assert ".pytest_cache/README.md" not in index.by_rel_path


def test_v11_schema_falls_back_cleanly_to_english_defaults() -> None:
    v1_schema = {
        "schema_version": "1.1",
        "ignored_dirs": ["Templates"],
        "ignored_files": ["AGENTS.md"],
        "$defs": {"base": {"required": ["title"], "properties": {}}},
        "schemas": {},
    }
    layout = get_layout_config(v1_schema)
    daily = get_daily_config(v1_schema)
    assert layout["daily_path"] == "Daily/{year}/{month}/{date}.md"
    assert daily["sections"]["focus"] == "Focus"


def test_default_schema_matching_and_validation() -> None:
    schema = load_bundled_schema("default")
    assert match_schema("Home.md", schema)[0] == "dashboard"
    assert match_schema("Docs/guide.md", schema)[0] == "doc"
    assert match_schema("Docs/INDEX-Docs.md", schema)[0] == "index"
    assert match_schema("Projects/demo.md", schema)[0] == "project"
    assert match_schema("Daily/2026/12/2026-12-27.md", schema)[0] == "daily"
    assert match_schema("Reviews/Weekly/2026-W52.md", schema)[0] == "weekly"
    assert match_schema("Reviews/Monthly/2026-12.md", schema)[0] == "monthly"

    bad = validate_note_text("Docs/bad.md", "plain text without frontmatter\n", schema)
    assert bad["ok"] is False
    assert "Missing YAML frontmatter." in bad["validation_issues"]

    invalid_yaml = validate_note_text("Docs/bad.md", "---\ntitle: [unclosed\n---\n", schema)
    assert invalid_yaml["ok"] is False
    assert any("Invalid YAML" in msg for msg in invalid_yaml["validation_issues"])

    unclosed = validate_note_text("Docs/bad.md", "---\ntitle: missing end\n", schema)
    assert unclosed["ok"] is False
    assert any("Unclosed YAML" in msg for msg in unclosed["validation_issues"])


def test_minimal_preset_validates_base_frontmatter_without_unmapped_warnings() -> None:
    schema = load_bundled_schema("minimal")
    valid = validate_note_text("Note.md", "---\ntitle: Hello\ntags: [general]\n---\n", schema)
    assert valid["ok"] is True, valid
    assert valid["warnings"] == []

    missing_title = validate_note_text("Note.md", "---\ntags: [general]\n---\n", schema)
    assert missing_title["ok"] is False
    assert any("title" in msg for msg in missing_title["validation_issues"])

    bad_tags = validate_note_text("Note.md", "---\ntitle: Hi\ntags: not-a-list\n---\n", schema)
    assert bad_tags["ok"] is False
    assert any("tags" in msg for msg in bad_tags["validation_issues"])


def test_multisegment_glob_and_empty_frontmatter() -> None:
    schema = {
        "schemas": {
            "adr": {
                "path_patterns": ["Docs/**/adr/*.md"],
                "type": ["doc"],
            }
        }
    }
    assert match_schema("Docs/service/adr/001.md", schema)[0] == "adr"
    assert match_schema("Docs/a/b/adr/002.md", schema)[0] == "adr"
    assert match_schema("Docs/service/001.md", schema)[0] is None

    fm, body, err = split_frontmatter("---\n---\n# Body\n")
    assert err is None
    assert fm == {}
    assert body == "# Body\n"

    fm2, body2, err2 = split_frontmatter("---\n---")
    assert err2 is None
    assert fm2 == {}
    assert body2 == ""


def test_indexer_includes_attachments_and_non_dict_schema_rejected(tmp_path: Path) -> None:
    (tmp_path / "Assets").mkdir()
    (tmp_path / "Assets" / "diagram.png").write_bytes(b"\x89PNG")
    (tmp_path / "Docs").mkdir()
    (tmp_path / "Docs" / "spec.pdf").write_bytes(b"%PDF")
    index = build_vault_index(tmp_path)
    assert "diagram.png" in index.valid_targets
    assert "Assets/diagram.png" in index.valid_targets
    assert "spec.pdf" in index.valid_targets
    assert "Docs/spec.pdf" in index.valid_targets
    assert "missing.png" not in index.valid_targets

    bad_schema = tmp_path / "bad.json"
    bad_schema.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON object"):
        load_schema(schema_path=bad_schema)


def test_layout_path_traversal_and_invalid_iso_week(tmp_path: Path) -> None:
    evil_daily = {"layout": {"daily_path": "../../outside-{date}.md"}}
    with pytest.raises(ValueError, match="escapes vault root"):
        daily_note_path(tmp_path, "2026-12-27", schema_data=evil_daily)

    evil_abs = {"layout": {"weekly_path": "/tmp/outside-{week}.md"}}
    with pytest.raises(ValueError, match="escapes vault root"):
        weekly_note_path(tmp_path, "2026-W52", schema_data=evil_abs)

    evil_monthly = {"layout": {"monthly_path": "../escape/{month}.md"}}
    with pytest.raises(ValueError, match="escapes vault root"):
        monthly_note_path(tmp_path, "2026-12", schema_data=evil_monthly)

    # 2025 only has 52 ISO weeks.
    with pytest.raises(ValueError):
        weekly_note_path(tmp_path, "2025-W53")
