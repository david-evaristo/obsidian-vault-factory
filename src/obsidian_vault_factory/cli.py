"""Unified command-line interface for obsidian-vault-factory."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from obsidian_vault_factory import __version__
from obsidian_vault_factory.core.config import (
    resolve_antigravity_dir,
    resolve_runtime_config,
    resolve_vault_root,
)
from obsidian_vault_factory.core.link_rules import scan_vault_links
from obsidian_vault_factory.services.fixer import fix_compliance
from obsidian_vault_factory.services.init_vault import init_vault
from obsidian_vault_factory.services.links import apply_link_fixes
from obsidian_vault_factory.services.notes import append_daily, check_compliance, run_sync_on_save
from obsidian_vault_factory.services.summary import (
    collect_day,
    extract_transcript,
    generate_monthly,
    generate_weekly,
)


def _add_common_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--vault", type=Path, default=None, help="Path to Obsidian vault root")
    parser.add_argument("--schema", type=Path, default=None, help="Path to Schema v2.0 JSON file")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output")


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argparse parser for obsidian-vault-factory."""
    parser = argparse.ArgumentParser(
        prog="obsidian-vault-factory",
        description="Schema-driven CLI for safe, validated Obsidian vault automation.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Create .vault-factory/schema.json in a vault")
    p_init.add_argument(
        "--preset",
        choices=("default", "minimal"),
        default="default",
        help="Built-in Schema v2.0 preset to install",
    )
    p_init.add_argument("--force", action="store_true", help="Overwrite existing schema file")
    _add_common_flags(p_init)

    p_daily = sub.add_parser(
        "daily",
        help="Safely and idempotently append entries into a daily note (cross-platform lock)",
    )
    p_daily.add_argument(
        "--date",
        default=dt.date.today().isoformat(),
        help="Target date in YYYY-MM-DD format",
    )
    p_daily.add_argument("--project", action="append", default=[], help="Project wikilink or stem")
    p_daily.add_argument("--log", action="append", default=[], help="Log section entry")
    p_daily.add_argument("--decision", action="append", default=[], help="Decision section entry")
    p_daily.add_argument("--focus", action="append", default=[], help="Focus checkbox entry")
    p_daily.add_argument("--machine", action="append", default=[], help="Machine/backups entry")
    p_daily.add_argument("--pending", action="append", default=[], help="Carry-over checkbox entry")
    p_daily.add_argument(
        "--highlight",
        action="append",
        default=[],
        help="Optional explicit highlight for frontmatter highlights:",
    )
    p_daily.add_argument(
        "--redact",
        action="store_true",
        help="Redact detected secrets with [REDACTED] instead of blocking the write",
    )
    _add_common_flags(p_daily)

    p_sync = sub.add_parser("sync", help="Validate a single note after saving")
    p_sync.add_argument("note", type=Path, help="Absolute or vault-relative path to the note")
    _add_common_flags(p_sync)

    p_check = sub.add_parser("check", help="Run read-only compliance and secret auditing")
    p_check.add_argument("target", nargs="?", type=Path, help="File or directory to audit")
    p_check.add_argument("--all", action="store_true", help="Audit the entire vault")
    _add_common_flags(p_check)

    p_fix = sub.add_parser("fix", help="Normalize frontmatter order, types, and missing sections")
    p_fix.add_argument("target", nargs="?", type=Path, help="File or directory to normalize")
    p_fix.add_argument("--all", action="store_true", help="Process the entire vault")
    p_fix.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate changes and validate in memory without writing to disk",
    )
    _add_common_flags(p_fix)

    p_links = sub.add_parser("links", help="Audit and repair wikilink graph integrity")
    links_sub = p_links.add_subparsers(dest="links_command", required=True)

    p_lscan = links_sub.add_parser(
        "scan",
        help="Scan for missing backlinks, broken links, and orphans",
    )
    p_lscan.add_argument("--note", default=None, help="Filter by note stem or relative path")
    p_lscan.add_argument("--all", action="store_true", help="Audit the entire vault")
    _add_common_flags(p_lscan)

    p_lfix = links_sub.add_parser("fix", help="Preview or apply missing bidirectional backlinks")
    p_lfix.add_argument("--note", default=None, help="Filter by note stem or relative path")
    p_lfix.add_argument("--all", action="store_true", help="Process the entire vault")
    p_lfix.add_argument(
        "--date",
        default=dt.date.today().isoformat(),
        help="Date to write into 'updated:' (YYYY-MM-DD)",
    )
    mode_group = p_lfix.add_mutually_exclusive_group()
    mode_group.add_argument("--dry-run", action="store_true", help="Preview only (default)")
    mode_group.add_argument("--apply", action="store_true", help="Write changes to disk")
    _add_common_flags(p_lfix)

    p_sum = sub.add_parser("summary", help="Collect daily evidence and generate periodic reviews")
    sum_sub = p_sum.add_subparsers(dest="summary_command", required=True)

    p_col = sum_sub.add_parser(
        "collect",
        help="Collect existing daily note, git logs, and optional Antigravity session radar",
    )
    p_col.add_argument(
        "date",
        nargs="?",
        default=dt.date.today().isoformat(),
        help="Target date in YYYY-MM-DD format",
    )
    p_col.add_argument(
        "--projects-root",
        type=Path,
        default=None,
        help="Optional root containing project Git repositories",
    )
    p_col.add_argument(
        "--obsidian-root",
        type=Path,
        default=None,
        help="Optional root containing additional Obsidian vaults",
    )
    p_col.add_argument(
        "--antigravity-dir",
        type=Path,
        default=None,
        help="Optional Antigravity CLI directory for session radar",
    )
    p_col.add_argument(
        "--no-sessions",
        action="store_true",
        help="Skip optional Antigravity session radar",
    )
    _add_common_flags(p_col)

    p_tr = sum_sub.add_parser(
        "transcript",
        help="Selectively extract redacted messages from an Antigravity session transcript",
    )
    p_tr.add_argument("id_prefix", help="Alphanumeric session ID prefix")
    p_tr.add_argument("--max-chars", type=int, default=600, help="Maximum chars per message")
    p_tr.add_argument(
        "--antigravity-dir",
        type=Path,
        default=None,
        help="Optional Antigravity CLI directory",
    )
    _add_common_flags(p_tr)

    p_wk = sum_sub.add_parser("weekly", help="Generate a weekly review skeleton")
    p_wk.add_argument("week", help="ISO week in YYYY-Www format (e.g., 2026-W52)")
    p_wk.add_argument("--force", action="store_true", help="Overwrite if file already exists")
    p_wk.add_argument("--projects-root", type=Path, default=None, help="Optional projects root")
    p_wk.add_argument("--obsidian-root", type=Path, default=None, help="Optional vaults root")
    _add_common_flags(p_wk)

    p_mo = sum_sub.add_parser("monthly", help="Generate a monthly review skeleton")
    p_mo.add_argument("month", help="Month in YYYY-MM format (e.g., 2026-12)")
    p_mo.add_argument("--force", action="store_true", help="Overwrite if file already exists")
    p_mo.add_argument("--projects-root", type=Path, default=None, help="Optional projects root")
    p_mo.add_argument("--obsidian-root", type=Path, default=None, help="Optional vaults root")
    _add_common_flags(p_mo)

    return parser


def _print_json(payload: object) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    """Entrypoint for the obsidian-vault-factory CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "init":
            vault_root = resolve_vault_root(args.vault)
            result = init_vault(vault_root, preset=args.preset, force=args.force)
            _print_json(result)
            return 0 if result.get("ok") else 1

        if args.command == "daily":
            cfg = resolve_runtime_config(vault=args.vault, schema=args.schema)
            result = append_daily(
                vault_root=cfg.vault_root,
                date_str=args.date,
                projects=args.project,
                logs=args.log,
                decisions=args.decision,
                focus=args.focus,
                machine=args.machine,
                pending=args.pending,
                highlights=args.highlight,
                redact=args.redact,
                schema_data=cfg.schema,
            )
            _print_json(result)
            return 0 if result.get("ok") else 1

        if args.command == "sync":
            cfg = resolve_runtime_config(vault=args.vault, schema=args.schema)
            note_path = args.note if args.note.is_absolute() else (cfg.vault_root / args.note)
            result = run_sync_on_save(note_path, cfg.vault_root, schema_data=cfg.schema)
            _print_json(result)
            return 0 if result.get("ok") else 1

        if args.command == "check":
            cfg = resolve_runtime_config(vault=args.vault, schema=args.schema)
            report = check_compliance(
                cfg.vault_root,
                target=args.target,
                check_all=args.all or args.target is None,
                schema_data=cfg.schema,
            )
            if args.json:
                _print_json(report)
            else:
                print(
                    f"Notes checked: {report['checked']} | "
                    f"Failures: {report['failed']} | "
                    f"Secrets: {report['secret_issues_total']}"
                )
                for item in report["results"]:
                    if not item["ok"] or item["warnings"]:
                        status = "OK" if item["ok"] else "ERROR"
                        print(f"[{status}] {item['path']} (schema={item['schema']})")
                        for issue in item["validation_issues"]:
                            print(f"  - {issue}")
                        for sec in item["secret_issues"]:
                            print(f"  - [SECRET:{sec['pattern']}:L{sec['line']}] {sec['snippet']}")
                        for warn in item["warnings"]:
                            print(f"  - [WARN] {warn}")
            return 0 if report["ok"] else 1

        if args.command == "fix":
            cfg = resolve_runtime_config(vault=args.vault, schema=args.schema)
            report = fix_compliance(
                cfg.vault_root,
                target=args.target,
                fix_all=args.all or args.target is None,
                dry_run=args.dry_run,
                schema_data=cfg.schema,
            )
            if args.json:
                _print_json(report)
            elif not report.get("ok") and report.get("error"):
                print(report["error"], file=sys.stderr)
            else:
                print(
                    f"Notes checked: {report.get('checked', 0)} | "
                    f"Changed: {report.get('changed', 0)} | "
                    f"dry_run={args.dry_run}"
                )
                for item in report.get("results", []):
                    print(f"- {item['path']}:")
                    for act in item["actions"]:
                        print(f"    + {act}")
                    for issue in item["unresolved"]:
                        print(f"    ! {issue}")
            return 0 if report.get("ok") else 1

        if args.command == "links":
            cfg = resolve_runtime_config(vault=args.vault, schema=args.schema)
            if args.links_command == "scan":
                report = scan_vault_links(
                    cfg.vault_root,
                    note_filter=None if args.all else args.note,
                    schema_data=cfg.schema,
                )
                if args.json:
                    _print_json(report)
                else:
                    print(
                        f"Notes: {report['notes_scanned']} | "
                        f"Missing backlinks: {len(report['findings'])} | "
                        f"Broken: {len(report['broken'])} | "
                        f"Orphans: {len(report['orphans'])}"
                    )
                    for item in report["findings"]:
                        print(f"[BACKLINK] {item['reason']}")
                    for item in report["broken"]:
                        print(
                            f"[BROKEN] {item['source']} ({item['field']}) -> [[{item['target']}]]"
                        )
                    for item in report["orphans"]:
                        print(f"[ORPHAN] {item['source']}: {item['reason']}")
                return 0 if report["ok"] else 1

            if args.links_command == "fix":
                result = apply_link_fixes(
                    vault_root=cfg.vault_root,
                    date_str=args.date,
                    note_filter=None if args.all else args.note,
                    apply=bool(args.apply),
                    schema_data=cfg.schema,
                )
                if args.json:
                    _print_json(result)
                else:
                    print(f"Mode: {result['mode']} | Notes affected: {result['changes_count']}")
                    for ch in result["changes"]:
                        print(f"- {ch['target']}: +{', '.join(ch['add_to_related'])}")
                return 0

        if args.command == "summary":
            if args.summary_command == "transcript":
                agy_dir = resolve_antigravity_dir(args.antigravity_dir)
                text = extract_transcript(
                    args.id_prefix,
                    agy_dir,
                    max_chars=args.max_chars,
                )
                if args.json:
                    _print_json({"ok": True, "id_prefix": args.id_prefix, "transcript": text})
                else:
                    print(text)
                return 0

            cfg = resolve_runtime_config(
                vault=args.vault,
                schema=args.schema,
                projects_root=args.projects_root,
                obsidian_root=args.obsidian_root,
                antigravity_dir=getattr(args, "antigravity_dir", None),
            )
            if args.summary_command == "collect":
                collected = collect_day(
                    args.date,
                    vault_root=cfg.vault_root,
                    projects_root=cfg.projects_root,
                    obsidian_root=cfg.obsidian_root,
                    antigravity_dir=cfg.antigravity_dir,
                    include_sessions=not args.no_sessions,
                    schema_data=cfg.schema,
                )
                if args.json:
                    _print_json(collected)
                else:
                    print(collected["markdown"])
                return 0

            if args.summary_command == "weekly":
                result = generate_weekly(
                    cfg.vault_root,
                    args.week,
                    projects_root=cfg.projects_root,
                    obsidian_root=cfg.obsidian_root,
                    force=args.force,
                    schema_data=cfg.schema,
                )
                _print_json(result)
                return 0 if result.get("ok") else 1

            if args.summary_command == "monthly":
                result = generate_monthly(
                    cfg.vault_root,
                    args.month,
                    projects_root=cfg.projects_root,
                    obsidian_root=cfg.obsidian_root,
                    force=args.force,
                    schema_data=cfg.schema,
                )
                _print_json(result)
                return 0 if result.get("ok") else 1

        return 2
    except (FileNotFoundError, ValueError, OSError) as exc:
        if getattr(args, "json", False):
            _print_json({"ok": False, "error": str(exc)})
        else:
            print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
