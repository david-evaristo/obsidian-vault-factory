"""Tests for vault initialization presets and config/schema resolution precedence."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from obsidian_vault_factory.core.config import (
    get_discovery_config,
    resolve_schema_path,
    resolve_vault_root,
)
from obsidian_vault_factory.services.init_vault import init_vault


def test_init_default_and_minimal_and_overwrite_protection(tmp_path: Path) -> None:
    res = init_vault(tmp_path, preset="default")
    assert res["ok"] is True
    schema_file = tmp_path / ".vault-factory" / "schema.json"
    assert schema_file.is_file()
    data = json.loads(schema_file.read_text(encoding="utf-8"))
    assert data["schema_version"] == "2.0"
    assert "daily" in data["schemas"]

    blocked = init_vault(tmp_path, preset="minimal")
    assert blocked["ok"] is False
    assert "--force" in blocked["reason"]

    overwritten = init_vault(tmp_path, preset="minimal", force=True)
    assert overwritten["ok"] is True
    data_min = json.loads(schema_file.read_text(encoding="utf-8"))
    assert data_min["schemas"] == {}


def test_schema_and_vault_resolution_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    vault_schema = vault / ".vault-factory" / "schema.json"
    vault_schema.parent.mkdir()
    vault_schema.write_text("{}", encoding="utf-8")

    env_schema = tmp_path / "env-schema.json"
    env_schema.write_text("{}", encoding="utf-8")
    cli_schema = tmp_path / "cli-schema.json"
    cli_schema.write_text("{}", encoding="utf-8")

    # Vault preset discovered automatically
    monkeypatch.delenv("OVF_SCHEMA_PATH", raising=False)
    assert resolve_schema_path(vault) == vault_schema.resolve()

    # Env overrides vault preset
    monkeypatch.setenv("OVF_SCHEMA_PATH", str(env_schema))
    assert resolve_schema_path(vault) == env_schema.resolve()

    # Explicit CLI overrides env
    assert resolve_schema_path(vault, explicit=cli_schema) == cli_schema.resolve()

    # Vault root precedence
    monkeypatch.setenv("OVF_VAULT_PATH", str(vault))
    monkeypatch.setenv("DEV_HUB_PATH", str(tmp_path / "other"))
    assert resolve_vault_root() == vault.resolve()
    assert resolve_vault_root(tmp_path) == tmp_path.resolve()


def test_discovery_env_overrides_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    schema = {"discovery": {"project_subdirs": ["apps"], "vault_names": ["main"]}}
    monkeypatch.setenv("OVF_PROJECT_SUBDIRS", "services, tools")
    monkeypatch.setenv("OVF_VAULT_NAMES", "alpha, beta")
    disc = get_discovery_config(schema)
    assert disc["project_subdirs"] == ["services", "tools"]
    assert disc["vault_names"] == ["alpha", "beta"]
