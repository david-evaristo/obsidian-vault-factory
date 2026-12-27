"""End-to-end CLI tests covering every subcommand and consistent flags."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from obsidian_vault_factory.cli import main


def test_cli_full_workflow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # 1. init
    assert main(["init", "--vault", str(tmp_path), "--preset", "default"]) == 0
    init_out = json.loads(capsys.readouterr().out)
    assert init_out["ok"] is True

    # Seed Home + project + Reviews index
    (tmp_path / "Home.md").write_text(
        "---\ntype: dashboard\ntitle: Home\nstatus: active\ncategory: hub\n"
        "tags: [hub/home]\ncreated: 2026-12-27\nupdated: 2026-12-27\n---\n",
        encoding="utf-8",
    )
    (tmp_path / "Projects").mkdir()
    (tmp_path / "Projects" / "demo.md").write_text(
        "---\ntype: project\ntitle: Demo\nstatus: active\ncategory: projects\n"
        "up: '[[Home]]'\ntags: [project]\ncreated: 2026-12-27\nupdated: 2026-12-27\n---\n",
        encoding="utf-8",
    )
    (tmp_path / "Reviews").mkdir()
    (tmp_path / "Reviews" / "INDEX-Reviews.md").write_text(
        "---\ntype: index\ntitle: Reviews\nstatus: active\ncategory: review\n"
        "up: '[[Home]]'\ntags: [review/index]\ncreated: 2026-12-27\nupdated: 2026-12-27\n---\n",
        encoding="utf-8",
    )

    # 2. daily
    assert (
        main(
            [
                "daily",
                "--vault",
                str(tmp_path),
                "--date",
                "2026-12-27",
                "--project",
                "[[demo]]",
                "--log",
                "Completed CLI wiring.",
                "--focus",
                "Verify CLI end to end",
            ]
        )
        == 0
    )
    daily_out = json.loads(capsys.readouterr().out)
    assert daily_out["ok"] is True

    # 3. sync
    assert main(["sync", "Daily/2026/12/2026-12-27.md", "--vault", str(tmp_path)]) == 0
    sync_out = json.loads(capsys.readouterr().out)
    assert sync_out["ok"] is True

    # 4. check (--json + text)
    assert main(["check", "--all", "--vault", str(tmp_path), "--json"]) == 0
    check_out = json.loads(capsys.readouterr().out)
    assert check_out["ok"] is True
    assert main(["check", "--all", "--vault", str(tmp_path)]) == 0
    assert "Failures: 0" in capsys.readouterr().out

    # 5. fix --dry-run
    assert main(["fix", "--all", "--vault", str(tmp_path), "--dry-run"]) == 0
    assert "dry_run=True" in capsys.readouterr().out

    # 6. links scan & fix
    assert main(["links", "scan", "--all", "--vault", str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert main(["links", "fix", "--all", "--vault", str(tmp_path), "--dry-run"]) == 0
    assert "Mode: dry-run" in capsys.readouterr().out

    # 7. summary collect, weekly, monthly
    assert (
        main(["summary", "collect", "2026-12-27", "--vault", str(tmp_path), "--no-sessions"]) == 0
    )
    assert "Completed CLI wiring." in capsys.readouterr().out

    assert main(["summary", "weekly", "2026-W52", "--vault", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True

    assert main(["summary", "monthly", "2026-12", "--vault", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True


def test_cli_error_reporting_for_missing_targets(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["fix", "missing.md", "--vault", str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert "Path not found" in captured.err

    missing_vault = tmp_path / "does-not-exist"
    assert main(["check", "--all", "--vault", str(missing_vault)]) == 1
    captured2 = capsys.readouterr()
    assert "Vault directory not found" in captured2.err
