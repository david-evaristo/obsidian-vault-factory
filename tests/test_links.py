"""Tests for wikilink graph scanning and bidirectional backlink fixes."""

from __future__ import annotations

from pathlib import Path

import pytest

from obsidian_vault_factory.core.config import load_bundled_schema
from obsidian_vault_factory.core.link_rules import scan_vault_links
from obsidian_vault_factory.services.links import apply_link_fixes


def _seed_graph(vault: Path) -> None:
    (vault / "Projects").mkdir(parents=True)
    (vault / "Docs").mkdir(parents=True)
    (vault / "Daily" / "2026" / "12").mkdir(parents=True)

    (vault / "Home.md").write_text(
        "---\ntype: dashboard\ntitle: Home\nstatus: active\ncategory: hub\n"
        "tags: [hub/home]\ncreated: 2026-12-27\nupdated: 2026-12-27\n---\n\n"
        "`[[IgnoredInline]]`\n```md\n[[IgnoredBlock]]\n```\n",
        encoding="utf-8",
    )
    (vault / "Projects" / "app-a.md").write_text(
        "---\ntype: project\ntitle: App A\nstatus: active\ncategory: projects\n"
        "up: '[[Home]]'\nrelated:\n  - '[[app-b]]'\ntags: [project]\n"
        "created: 2026-12-27\nupdated: 2026-12-27\n---\n",
        encoding="utf-8",
    )
    (vault / "Projects" / "app-b.md").write_text(
        "---\ntype: project\ntitle: App B\nstatus: active\ncategory: projects\n"
        "up: '[[Home]]'\ntags: [project]\ncreated: 2026-12-27\nupdated: 2026-12-27\n---\n",
        encoding="utf-8",
    )
    (vault / "Docs" / "guide.md").write_text(
        "---\ntype: doc\ntitle: Guide\nstatus: active\ncategory: docs\n"
        "up: '[[Home]]'\nprojects:\n  - '[[app-b]]'\ntags: [doc]\n"
        "created: 2026-12-27\nupdated: 2026-12-27\n---\n\n"
        "## Context\n\n## Details\n\n## References\n",
        encoding="utf-8",
    )
    # Daily references app-a; daily links stay unidirectional.
    (vault / "Daily" / "2026" / "12" / "2026-12-27.md").write_text(
        "---\ntype: daily\ntitle: Daily\nstatus: active\ncategory: daily\n"
        "up: '[[Home]]'\ndate: 2026-12-27\nprojects:\n  - '[[app-a]]'\ntags: [daily]\n"
        "created: 2026-12-27\nupdated: 2026-12-27\n---\n",
        encoding="utf-8",
    )


def test_rules_and_apply_fixes_dry_run_vs_apply(tmp_path: Path) -> None:
    _seed_graph(tmp_path)
    report = scan_vault_links(tmp_path)
    assert report["broken"] == []
    assert report["orphans"] == []
    missing = {(f["target"], f["missing_link"], f["rule"]) for f in report["findings"]}
    assert missing == {
        ("Projects/app-b.md", "[[app-a]]", "related_bidirectional"),
        ("Projects/app-b.md", "[[guide]]", "doc_project_backlink"),
    }

    dry = apply_link_fixes(tmp_path, date_str="2026-12-27", apply=False)
    assert dry["mode"] == "dry-run"
    assert dry["changes_count"] == 1
    assert "related:" not in (tmp_path / "Projects" / "app-b.md").read_text(encoding="utf-8")

    applied = apply_link_fixes(tmp_path, date_str="2026-12-27", apply=True)
    assert applied["mode"] == "apply"
    after = scan_vault_links(tmp_path)
    assert after["ok"] is True, after


def test_detects_broken_link_and_orphan(tmp_path: Path) -> None:
    _seed_graph(tmp_path)
    (tmp_path / "Docs" / "orphan.md").write_text(
        "---\ntype: doc\ntitle: Orphan\nstatus: active\ncategory: docs\n"
        "tags: [doc]\ncreated: 2026-12-27\nupdated: 2026-12-27\n---\n\nSee [[MissingNote]].\n",
        encoding="utf-8",
    )
    report = scan_vault_links(tmp_path)
    assert any(o["source"].endswith("orphan.md") for o in report["orphans"])
    assert any(b["target"] == "MissingNote" for b in report["broken"])


def test_path_qualified_backlinks_scalar_related_and_minimal_orphans(tmp_path: Path) -> None:
    _seed_graph(tmp_path)
    # Use path-qualified backlink in app-b for guide and scalar related in app-a.
    (tmp_path / "Projects" / "app-a.md").write_text(
        "---\ntype: project\ntitle: App A\nstatus: active\ncategory: projects\n"
        "up: '[[Home]]'\nrelated: '[[app-b]]'\ntags: [project]\n"
        "created: 2026-12-27\nupdated: 2026-12-27\n---\n",
        encoding="utf-8",
    )
    (tmp_path / "Projects" / "app-b.md").write_text(
        "---\ntype: project\ntitle: App B\nstatus: active\ncategory: projects\n"
        "up: '[[Home]]'\nrelated:\n  - '[[Docs/guide]]'\ntags: [project]\n"
        "created: 2026-12-27\nupdated: 2026-12-27\n---\n",
        encoding="utf-8",
    )
    (tmp_path / "Assets").mkdir()
    (tmp_path / "Assets" / "shot.png").write_bytes(b"\x89PNG")
    (tmp_path / "Home.md").write_text(
        "---\ntype: dashboard\ntitle: Home\nstatus: active\ncategory: hub\n"
        "tags: [hub/home]\ncreated: 2026-12-27\nupdated: 2026-12-27\n---\n\n"
        "![[shot.png]]\n",
        encoding="utf-8",
    )
    report = scan_vault_links(tmp_path)
    assert report["broken"] == []
    assert not any(
        f["target"] == "Projects/app-b.md" and f["missing_link"] == "[[guide]]"
        for f in report["findings"]
    )

    missing_filter = scan_vault_links(tmp_path, note_filter="nonexistent")
    assert missing_filter["notes_scanned"] == 0

    with pytest.raises(ValueError, match="Invalid date"):
        apply_link_fixes(tmp_path, date_str="not-a-date", apply=False)

    # Scalar related preserved during apply_link_fixes
    (tmp_path / "Docs" / "extra.md").write_text(
        "---\ntype: doc\ntitle: Extra\nstatus: active\ncategory: docs\n"
        "up: '[[Home]]'\nrelated:\n  - '[[app-a]]'\ntags: [doc]\n"
        "created: 2026-12-27\nupdated: 2026-12-27\n---\n\n"
        "## Context\n\n## Details\n\n## References\n",
        encoding="utf-8",
    )
    apply_link_fixes(tmp_path, date_str="2026-12-27", apply=True)
    app_a_text = (tmp_path / "Projects" / "app-a.md").read_text(encoding="utf-8")
    assert "[[app-b]]" in app_a_text
    assert "[[extra]]" in app_a_text

    # minimal preset does not treat notes without up: as orphans
    min_vault = tmp_path / "min-vault"
    min_vault.mkdir()
    (min_vault / "Simple.md").write_text(
        "---\ntitle: Simple\ntags: [note]\n---\n",
        encoding="utf-8",
    )
    min_report = scan_vault_links(min_vault, schema_data=load_bundled_schema("minimal"))
    assert min_report["ok"] is True, min_report
    assert min_report["orphans"] == []
