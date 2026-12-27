"""Tests for secret detection and redaction (11 patterns)."""

from __future__ import annotations

from obsidian_vault_factory.core.secrets import find_secrets, redact_secrets


def test_detects_and_redacts_all_major_patterns() -> None:
    samples = [
        (
            "private_key_pem",
            (
                "-----BEGIN RSA PRIVATE KEY-----\n"
                "MIIEowIBAAKCAQEAsecret\n"
                "-----END RSA PRIVATE KEY-----"
            ),
            "MIIEowIBAAKCAQEAsecret",
        ),
        (
            "auth_header",
            "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc.def",
            "eyJhbGciOiJIUzI1NiJ9",
        ),
        (
            "bearer_token",
            "Bearer abcdefghijklmnopqrstuvwxyz1234",
            "abcdefghijklmnopqrstuvwxyz1234",
        ),
        ("cookie_header", "Cookie: session_id=cookieval777", "cookieval777"),
        ("url_credentials", "mysql://admin:dbpass99@localhost/db", "dbpass99"),
        (
            "github_pat_fine_grained",
            "github_pat_11ABCDEF0123456789_xyz987654321",
            "11ABCDEF0123456789",
        ),
        (
            "github_token",
            "ghp_1234567890abcdef1234567890abcdef1234",
            "1234567890abcdef1234567890abcdef1234",
        ),
        ("openai_like_key", "sk-1234567890abcdefghijklmnop", "1234567890abcdefghijklmnop"),
        ("google_api_key", "AIzaSyD1234567890abcdefghijklmno", "AIzaSyD1234567890"),
        ("aws_access_key", "AKIAIOSFODNN7EXAMPLE", "AKIAIOSFODNN7EXAMPLE"),
        ("secret_assignment", 'API_KEY="quoted_secret_123"', "quoted_secret_123"),
        ("secret_assignment", "PASSWORD='single_quoted_pw'", "single_quoted_pw"),
        ("secret_assignment", '{"api_key": "json_secret_123"}', "json_secret_123"),
    ]
    for expected_pattern, text, leaked in samples:
        findings = find_secrets(text)
        assert any(f["pattern"] == expected_pattern for f in findings), (
            f"Expected {expected_pattern} for {text!r}, got {findings}"
        )
        redacted = redact_secrets(text)
        assert leaked not in redacted
        assert "[REDACTED]" in redacted


def test_ignores_safe_placeholders_and_already_redacted() -> None:
    safe_texts = [
        "API_KEY=[REDACTED]",
        'TOKEN=""',
        "PASSWORD='<SECRET>'",
        "Authorization: Bearer [REDACTED]",
        "Authorization: Bearer <TOKEN>",
        "Cookie: [REDACTED]",
        "Cookie: session=<COOKIE>",
        "mysql://admin:[REDACTED]@localhost/db",
        "mysql://admin:<PASSWORD>@localhost/db",
        "Mentioning API_KEY/SECRET/TOKEN inside documentation prose.",
    ]
    for text in safe_texts:
        assert find_secrets(text) == [], f"False positive on: {text!r}"
