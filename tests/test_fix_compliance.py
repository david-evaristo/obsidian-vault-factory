"""Tests for frontmatter normalization and in-memory dry-run validation."""

from __future__ import annotations

from pathlib import Path

from obsidian_vault_factory.services.fixer import fix_compliance


def test_dry_run_validates_in_memory_and_apply_persists(tmp_path: Path) -> None:
    docs = tmp_path / "Docs"
    docs.mkdir()
    (docs / "INDEX-Docs.md").write_text(
        "---\ntype: index\ntitle: Docs\nstatus: active\ncategory: docs\n"
        "up: '[[Home]]'\ntags: [doc/index]\ncreated: 2026-12-27\nupdated: 2026-12-27\n---\n",
        encoding="utf-8",
    )
    doc = docs / "guide.md"
    original = (
        "---\npermalink: vault/docs/guide\nupdated: 2026-12-27\ncreated: 2026-12-27\n"
        "tags: doc/guide\nstatus: active\ntitle: Guide\n---\n\n# Guide\n"
    )
    doc.write_text(original, encoding="utf-8")

    dry = fix_compliance(tmp_path, target=doc, dry_run=True)
    assert dry["ok"] is True
    assert dry["changed"] == 1
    assert dry["results"][0]["unresolved"] == []
    # File on disk remains untouched during dry-run
    assert doc.read_text(encoding="utf-8") == original

    applied = fix_compliance(tmp_path, target=doc, dry_run=False)
    assert applied["ok"] is True
    assert applied["changed"] == 1
    updated = doc.read_text(encoding="utf-8")
    assert "permalink: vault/docs/guide" in updated
    assert "category: docs" in updated
    assert "up: '[[INDEX-Docs]]'" in updated
    assert "## Context" in updated
    assert "## Details" in updated
    assert "## References" in updated
    assert updated.startswith("---\ntype: doc\ntitle: Guide\n")
    assert applied["results"][0]["unresolved"] == []


def test_missing_frontmatter_is_reported_not_invented(tmp_path: Path) -> None:
    docs = tmp_path / "Docs"
    docs.mkdir()
    doc = docs / "plain.md"
    doc.write_text("# Plain note\n", encoding="utf-8")

    res = fix_compliance(tmp_path, target=doc, dry_run=False)
    assert res["changed"] == 0
    assert res["results"][0]["unresolved"]
    assert doc.read_text(encoding="utf-8") == "# Plain note\n"
