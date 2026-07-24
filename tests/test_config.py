"""Tests for configuration model."""

from __future__ import annotations

from pathlib import Path

import pytest

from mnemosyne.config import (
    generate_config,
    load_config,
    write_config,
)
from mnemosyne.errors import ConfigError


def test_valid_home_config(valid_config_dir: Path) -> None:
    """Load a valid home configuration."""
    config = load_config(valid_config_dir)
    assert config.environment == "home"
    assert config.mnemosyne_version == "0.1.0-alpha"


def test_valid_work_config(valid_work_config_dir: Path) -> None:
    """Load a valid work configuration."""
    config = load_config(valid_work_config_dir)
    assert config.environment == "work"
    assert config.classification.default == "confidential"
    assert config.classification.enforcement == "error"


def test_missing_config_file(tmp_path: Path) -> None:
    """Missing config.yaml raises ConfigError."""
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path)


def test_invalid_yaml(tmp_path: Path) -> None:
    """Malformed YAML raises ConfigError."""
    (tmp_path / "config.yaml").write_text("{{invalid: yaml: [}")
    with pytest.raises(ConfigError):
        load_config(tmp_path)


def test_invalid_environment(tmp_path: Path) -> None:
    """Invalid environment value raises ConfigError."""
    (tmp_path / "config.yaml").write_text("environment: invalid_value\n")
    with pytest.raises(ConfigError):
        load_config(tmp_path)


def test_negative_freshness_days(tmp_path: Path) -> None:
    """Negative freshness days raises ConfigError."""
    content = "environment: home\nfreshness:\n  service_days: -1\n"
    (tmp_path / "config.yaml").write_text(content)
    with pytest.raises(ConfigError):
        load_config(tmp_path)


def test_unknown_keys_rejected(tmp_path: Path) -> None:
    """Unknown top-level keys are rejected."""
    content = "environment: home\nunknown_key: value\n"
    (tmp_path / "config.yaml").write_text(content)
    with pytest.raises(ConfigError):
        load_config(tmp_path)


def test_generate_home_config() -> None:
    """Generate default home config."""
    config = generate_config("home", "Test Home")
    assert config.environment == "home"
    assert config.instance_name == "Test Home"
    assert config.classification.default == "internal"


def test_generate_work_config() -> None:
    """Generate default work config."""
    config = generate_config("work", "Test Work")
    assert config.environment == "work"
    assert config.classification.default == "confidential"
    assert config.classification.enforcement == "error"
    assert config.approvals.create_domain is True


def test_roundtrip(tmp_path: Path) -> None:
    """Write and reload config produces equivalent data."""
    config = generate_config("home", "Roundtrip Test")
    write_config(config, tmp_path)
    loaded = load_config(tmp_path)
    assert loaded.environment == config.environment
    assert loaded.instance_name == config.instance_name
    assert loaded.mnemosyne_version == config.mnemosyne_version


@pytest.fixture()
def valid_config_dir(tmp_path: Path) -> Path:
    """Create a directory with a valid home config."""
    config = generate_config("home", "Test")
    write_config(config, tmp_path)
    return tmp_path


@pytest.fixture()
def valid_work_config_dir(tmp_path: Path) -> Path:
    """Create a directory with a valid work config."""
    config = generate_config("work", "Test Work")
    write_config(config, tmp_path)
    return tmp_path
