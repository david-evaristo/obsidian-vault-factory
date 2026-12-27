"""Safe Markdown and YAML frontmatter reader/writer preserving vault conventions."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

import yaml

WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")
H2_HEADING_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
FENCED_CODE_RE = re.compile(r"```.*?```|~~~.*?~~~", re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")


def _normalize_scalar(value: Any) -> Any:
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, list):
        return [_normalize_scalar(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _normalize_scalar(v) for k, v in value.items()}
    return value


def split_frontmatter(text: str) -> tuple[dict[str, Any] | None, str, str | None]:
    """Split markdown text into (frontmatter_dict, body, parse_error)."""
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        return None, text, None

    normalized = text.replace("\r\n", "\n")
    rest = normalized[4:]
    match = re.search(r"(?:^|\n)---[ \t]*(?:\n|$)", rest)
    if not match:
        return None, text, "Unclosed YAML frontmatter (missing closing '---')."

    yaml_raw = rest[: match.start()]
    body = rest[match.end() :]

    try:
        parsed = yaml.safe_load(yaml_raw)
    except yaml.YAMLError as exc:
        return None, body, f"Invalid YAML frontmatter: {exc}"

    if parsed is None:
        return {}, body, None
    if not isinstance(parsed, dict):
        return None, body, "YAML frontmatter must be a mapping (key: value)."
    return _normalize_scalar(parsed), body, None


def order_frontmatter(
    data: dict[str, Any],
    canonical_order: list[str],
) -> dict[str, Any]:
    """Order frontmatter keys according to canonical_order, preserving extra keys."""
    ordered: dict[str, Any] = {}
    for key in canonical_order:
        if key in data:
            ordered[key] = data[key]
    for key, value in data.items():
        if key not in ordered:
            ordered[key] = value
    return ordered


def dump_frontmatter(
    data: dict[str, Any],
    canonical_order: list[str] | None = None,
) -> str:
    """Serialize frontmatter dict into a YAML block."""
    payload = _normalize_scalar(data)
    if canonical_order:
        payload = order_frontmatter(payload, canonical_order)
    dumped = yaml.safe_dump(
        payload,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=1000,
    ).strip()
    return f"---\n{dumped}\n---\n"


def join_frontmatter(
    data: dict[str, Any],
    body: str,
    canonical_order: list[str] | None = None,
) -> str:
    """Join serialized frontmatter and markdown body."""
    fm_block = dump_frontmatter(data, canonical_order=canonical_order)
    clean_body = body.lstrip("\n")
    if clean_body:
        return f"{fm_block}\n{clean_body}"
    return fm_block


def extract_h2_sections(body: str) -> list[str]:
    """Return H2 headings found outside fenced code blocks."""
    stripped = FENCED_CODE_RE.sub("", body)
    return [m.group(1).strip() for m in H2_HEADING_RE.finditer(stripped)]


def extract_wikilink_target(raw: str) -> str | None:
    """Extract target stem from '[[Target]]' or '[[Target|Alias]]'."""
    match = WIKILINK_RE.fullmatch(raw.strip())
    if not match:
        return None
    return match.group(1).strip()


def extract_body_wikilinks(body: str) -> list[str]:
    """Extract wikilink targets from body, ignoring fenced and inline code."""
    cleaned = FENCED_CODE_RE.sub("", body)
    cleaned = INLINE_CODE_RE.sub("", cleaned)
    targets: list[str] = []
    for match in WIKILINK_RE.finditer(cleaned):
        target = match.group(1).strip()
        if target:
            targets.append(target)
    return targets


def normalize_wikilink(value: str) -> str:
    """Normalize a note reference into '[[Target]]' preserving alias if present."""
    raw = value.strip()
    if raw.startswith("[[") and raw.endswith("]]"):
        return raw
    return f"[[{raw}]]"
