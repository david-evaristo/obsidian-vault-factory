"""Secret detection and redaction (11 patterns) for vault safety."""

from __future__ import annotations

import re
from typing import Any

SECRET_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "private_key_pem",
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
            re.DOTALL,
        ),
        "[REDACTED]",
    ),
    (
        "auth_header",
        re.compile(r"(Authorization\s*:\s*(?:Bearer|Basic)\s+)([^\s\"']+)", re.IGNORECASE),
        r"\1[REDACTED]",
    ),
    (
        "bearer_token",
        re.compile(r"\bBearer\s+[A-Za-z0-9._\-+/=]{12,}\b"),
        "Bearer [REDACTED]",
    ),
    (
        "cookie_header",
        re.compile(r"((?:Set-)?Cookie\s*:\s*)([^\r\n]+)", re.IGNORECASE),
        r"\1[REDACTED]",
    ),
    (
        "url_credentials",
        re.compile(
            r"([a-zA-Z][a-zA-Z0-9+.\-]*://[^:/\s\"']+:)(?!\[REDACTED\])([^@\s\"']+)(@)"
        ),
        r"\1[REDACTED]\3",
    ),
    (
        "github_pat_fine_grained",
        re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
        "[REDACTED]",
    ),
    (
        "github_token",
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
        "[REDACTED]",
    ),
    (
        "openai_like_key",
        re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"),
        "[REDACTED]",
    ),
    (
        "google_api_key",
        re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"),
        "[REDACTED]",
    ),
    (
        "aws_access_key",
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "[REDACTED]",
    ),
    (
        "secret_assignment",
        re.compile(
            r'(["\']?[A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE_KEY)[A-Z0-9_]*["\']?\s*[=:]\s*)'
            r'(?:"([^"]*)"|\'([^\']*)\'|([^\s"\'`,;{}]+))',
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
]

SAFE_PLACEHOLDER_VALUES = {
    "",
    "[REDACTED]",
    "REDACTED",
    "...",
    "<REDACTED>",
    "<SECRET>",
    "<TOKEN>",
    "<PASSWORD>",
    "CHANGEME",
}


def _is_safe_placeholder(value: str) -> bool:
    cleaned = value.strip()
    if cleaned in SAFE_PLACEHOLDER_VALUES:
        return True
    if cleaned.startswith("[REDACTED]"):
        return True
    return cleaned.startswith("<") and cleaned.endswith(">") and len(cleaned) >= 2


def _cookie_value_is_safe(raw_value: str) -> bool:
    cleaned = raw_value.strip()
    if _is_safe_placeholder(cleaned):
        return True
    parts = [part.strip() for part in cleaned.split(";") if part.strip()]
    if not parts:
        return True
    for part in parts:
        if "=" not in part:
            if not _is_safe_placeholder(part):
                return False
            continue
        _, val = part.split("=", 1)
        if not _is_safe_placeholder(val):
            return False
    return True


def _assignment_value_is_safe(match: re.Match[str]) -> bool:
    raw_val = match.group(2)
    if raw_val is None:
        raw_val = match.group(3)
    if raw_val is None:
        raw_val = match.group(4) or ""
    return _is_safe_placeholder(raw_val)


def _match_is_safe(name: str, match: re.Match[str]) -> bool:
    if name == "secret_assignment":
        return _assignment_value_is_safe(match)
    if name == "auth_header":
        return _is_safe_placeholder(match.group(2))
    if name == "cookie_header":
        return _cookie_value_is_safe(match.group(2))
    if name == "url_credentials":
        return _is_safe_placeholder(match.group(2))
    return False


def redact_secrets(text: str) -> str:
    """Replace detected secrets with [REDACTED] while preserving safe placeholders."""
    for name, pattern, repl in SECRET_PATTERNS:
        if name in ("secret_assignment", "auth_header", "cookie_header", "url_credentials"):

            def _sub(
                match: re.Match[str],
                _name: str = name,
                _repl: str = repl,
            ) -> str:
                if _match_is_safe(_name, match):
                    return match.group(0)
                return match.expand(_repl)

            text = pattern.sub(_sub, text)
        else:
            text = pattern.sub(repl, text)
    return text


def find_secrets(text: str) -> list[dict[str, Any]]:
    """Return list of {pattern, line, snippet} with snippets already redacted."""
    findings: list[dict[str, Any]] = []
    for name, pattern, _ in SECRET_PATTERNS:
        for match in pattern.finditer(text):
            if _match_is_safe(name, match):
                continue
            line_no = text.count("\n", 0, match.start()) + 1
            snippet = redact_secrets(match.group(0))
            if len(snippet) > 80:
                snippet = snippet[:77] + "..."
            findings.append({"pattern": name, "line": line_no, "snippet": snippet})
    return findings
