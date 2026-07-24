"""Mnemosyne configuration model and loading."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from mnemosyne.errors import ConfigError

# ---------------------------------------------------------------------------
# Sub-models
# ---------------------------------------------------------------------------


class FreshnessConfig(BaseModel):
    """Freshness windows in days."""

    service_days: int = Field(default=7, ge=1)
    entity_days: int = Field(default=30, ge=1)
    incident_days: int = Field(default=90, ge=1)
    decision_days: int = Field(default=180, ge=1)
    runbook_verification_days: int = Field(default=30, ge=1)
    runbook_test_days: int = Field(default=90, ge=1)


class ClassificationConfig(BaseModel):
    """Classification policy."""

    default: Literal["public", "internal", "confidential", "restricted"] = "internal"
    enforcement: Literal["off", "warn", "error"] = "off"


class ApprovalsConfig(BaseModel):
    """Approval boundaries for automated writes."""

    create_domain: bool = False
    delete_page: bool = True
    major_rewrite: bool = True
    resolve_conflict: bool = True
    modify_platform_files: bool = True
    modify_schema: bool = True


class TransactionsConfig(BaseModel):
    """Transaction safety settings."""

    require_clean_repository: bool = True
    lock_timeout_seconds: int = Field(default=30, ge=1)


class SearchConfig(BaseModel):
    """Search backend selection."""

    backend: Literal["auto", "ripgrep", "python"] = "auto"


class SecurityConfig(BaseModel):
    """Security scanning settings."""

    secret_scan_enabled: bool = True


class GitConfig(BaseModel):
    """Git identity for automated commits."""

    commit_user: str = "mnemosyne-agent"
    commit_email: str = "mnemosyne@local"


# ---------------------------------------------------------------------------
# Root configuration
# ---------------------------------------------------------------------------


class MnemosyneConfig(BaseModel):
    """Complete Mnemosyne instance configuration."""

    mnemosyne_version: str = Field(default="0.1.0-alpha", min_length=1)
    wiki_schema_version: str = Field(default="0.1", min_length=1)

    environment: Literal["home", "work"] = "home"
    instance_name: str = Field(default="Mnemosyne", min_length=1)

    freshness: FreshnessConfig = Field(default_factory=FreshnessConfig)
    classification: ClassificationConfig = Field(default_factory=ClassificationConfig)
    approvals: ApprovalsConfig = Field(default_factory=ApprovalsConfig)
    transactions: TransactionsConfig = Field(default_factory=TransactionsConfig)
    search: SearchConfig = Field(default_factory=SearchConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    git: GitConfig = Field(default_factory=GitConfig)

    model_config = {"extra": "forbid"}


# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------


def load_config(root: Path) -> MnemosyneConfig:
    """Load and validate ``config.yaml`` from *root*."""
    config_path = root / "config.yaml"
    if not config_path.exists():
        raise ConfigError(f"config.yaml not found at {config_path}")

    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"Failed to parse config.yaml: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigError("config.yaml must be a YAML mapping")

    try:
        return MnemosyneConfig(**raw)
    except Exception as exc:
        raise ConfigError(f"Invalid configuration: {exc}") from exc


def generate_config(
    environment: Literal["home", "work"] = "home", instance_name: str = "Mnemosyne"
) -> MnemosyneConfig:
    """Generate a default configuration for a new instance."""
    if environment == "work":
        return MnemosyneConfig(
            environment="work",
            instance_name=instance_name,
            classification=ClassificationConfig(default="confidential", enforcement="error"),
            approvals=ApprovalsConfig(
                create_domain=True,
                delete_page=True,
                major_rewrite=True,
                resolve_conflict=True,
                modify_platform_files=True,
                modify_schema=True,
            ),
        )
    return MnemosyneConfig(
        environment="home",
        instance_name=instance_name,
    )


def write_config(config: MnemosyneConfig, root: Path) -> None:
    """Write *config* as ``config.yaml`` into *root*."""
    config_path = root / "config.yaml"
    raw = config.model_dump(by_alias=True, exclude_defaults=False)
    config_path.write_text(
        yaml.dump(raw, default_flow_style=False, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
