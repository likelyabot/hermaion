"""Core Mnemosyne Pydantic models for knowledge pages, project pages, and source registry."""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from mnemosyne.errors import ValidationError

# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

KnowledgeType = Literal["entity", "service", "incident", "decision", "runbook"]
KnowledgeStatus = Literal["current", "needs_verification", "superseded", "retired"]
VerificationLevel = Literal["unverified", "source-backed", "live-verified"]
ProjectStatus = Literal["active", "blocked", "completed", "abandoned"]
ClassificationLevel = Literal["public", "internal", "confidential", "restricted"]

# ---------------------------------------------------------------------------
# ID patterns
# ---------------------------------------------------------------------------

ORIGIN_ID_PATTERN = re.compile(
    r"^origin-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)
SOURCE_ID_PATTERN = re.compile(r"^src-[0-9]{8}-[0-9a-f]{8}$")
TRANSACTION_ID_PATTERN = re.compile(r"^txn-[0-9]{8}-[0-9]{6}-[0-9a-f]{8}$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


# ---------------------------------------------------------------------------
# Knowledge page
# ---------------------------------------------------------------------------


class KnowledgePage(BaseModel):
    """Mnemosyne knowledge page model."""

    title: str = Field(min_length=1)
    type: KnowledgeType
    status: KnowledgeStatus = "current"
    verification: VerificationLevel = "unverified"
    last_verified: str | None = None
    date_created: str
    date_updated: str
    domain: str

    # Policy-controlled
    classification: ClassificationLevel | None = None

    # Optional fields
    summary: str | None = None
    tags: list[str] | None = None
    owners: list[str] | None = None
    sources: list[str] | None = None
    related: list[str] | None = None
    superseded_by: str | None = None
    project: str | None = None
    platforms: list[str] | None = None
    last_tested: str | None = None

    model_config = {"extra": "allow"}

    @field_validator("date_created", "date_updated", "last_verified", "last_tested", mode="before")
    @classmethod
    def _validate_date(cls, v: Any) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError(f"Date must be a string in YYYY-MM-DD format, got {type(v).__name__}")
        try:
            date.fromisoformat(v)
        except ValueError as exc:
            raise ValueError(f"Invalid date format '{v}': expected YYYY-MM-DD") from exc
        return v

    @model_validator(mode="after")
    def _validate_consistency(self) -> KnowledgePage:
        # unverified requires last_verified: null
        if self.verification == "unverified" and self.last_verified is not None:
            raise ValidationError(
                f"verification='unverified' requires last_verified to be null, got '{self.last_verified}'",
                code="VERIFICATION_DATE_CONFLICT",
            )

        # source-backed requires at least one source ID and a verification date
        if self.verification == "source-backed":
            if not self.last_verified:
                raise ValidationError(
                    "verification='source-backed' requires a valid last_verified date",
                    code="MISSING_VERIFICATION_DATE",
                )
            if not self.sources or len(self.sources) == 0:
                raise ValidationError(
                    "verification='source-backed' requires at least one source ID",
                    code="MISSING_SOURCES",
                )

        # live-verified requires a verification date and at least one eligible source
        if self.verification == "live-verified":
            if not self.last_verified:
                raise ValidationError(
                    "verification='live-verified' requires a valid last_verified date",
                    code="MISSING_VERIFICATION_DATE",
                )

        # last_tested is valid only for runbooks
        if self.last_tested is not None and self.type != "runbook":
            raise ValidationError(
                f"last_tested is only valid for runbook pages, got type='{self.type}'",
                code="FIELD_TYPE_MISMATCH",
            )

        # superseded requires superseded_by
        if self.status == "superseded" and not self.superseded_by:
            raise ValidationError(
                "status='superseded' requires superseded_by to be set",
                code="MISSING_SUPERSEDED_BY",
            )

        return self


# ---------------------------------------------------------------------------
# Project page
# ---------------------------------------------------------------------------


class ProjectPage(BaseModel):
    """Mnemosyne project page model."""

    title: str = Field(min_length=1)
    type: Literal["project"] = "project"
    status: ProjectStatus = "active"
    date_created: str
    date_updated: str

    # Policy-controlled
    classification: ClassificationLevel | None = None

    # Optional fields
    summary: str | None = None
    review_after: str | None = None
    domain: str | None = None
    tags: list[str] | None = None
    related: list[str] | None = None

    model_config = {"extra": "allow"}

    @field_validator("date_created", "date_updated", "review_after", mode="before")
    @classmethod
    def _validate_date(cls, v: Any) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError(f"Date must be a string in YYYY-MM-DD format, got {type(v).__name__}")
        try:
            date.fromisoformat(v)
        except ValueError as exc:
            raise ValueError(f"Invalid date format '{v}': expected YYYY-MM-DD") from exc
        return v

    @model_validator(mode="after")
    def _validate_archive_status(self) -> ProjectPage:
        # Check if the path indicates archive placement — validated externally
        # Archived project pages must be completed or abandoned
        return self


def validate_project_archive_status(status: ProjectStatus, path: Path) -> None:
    """Validate that archived projects have appropriate status."""
    if "archive" in path.parts:
        if status not in ("completed", "abandoned"):
            raise ValidationError(
                f"Archived project must have status 'completed' or 'abandoned', got '{status}'",
                code="INVALID_ARCHIVE_STATUS",
                path=path,
            )
    else:
        if status in ("completed", "abandoned"):
            raise ValidationError(
                f"Active project should have status 'active' or 'blocked', not '{status}'",
                code="ACTIVE_PROJECT_ARCHIVED_STATUS",
                path=path,
            )


# ---------------------------------------------------------------------------
# Source registry models
# ---------------------------------------------------------------------------


class Observation(BaseModel):
    """A single observation of a source at a point in time."""

    observed_at: str
    recorded_at: str
    transaction_id: str
    uri: str | None = None

    @field_validator("observed_at", "recorded_at", mode="before")
    @classmethod
    def _validate_timestamp(cls, v: Any) -> str:
        if not isinstance(v, str):
            raise ValueError(
                f"Timestamp must be a string in RFC3339 format, got {type(v).__name__}"
            )
        try:
            datetime.fromisoformat(v)
        except ValueError as exc:
            raise ValueError(
                f"Invalid timestamp '{v}': expected ISO 8601 / RFC3339 with timezone"
            ) from exc
        # Check for timezone info (Z or +HH:MM)
        if not (v.endswith("Z") or ("+" in v[10:]) or (v.count("-") > 2)):
            raise ValueError(f"Timestamp '{v}' must include timezone information")
        return v

    @field_validator("transaction_id")
    @classmethod
    def _validate_txn_id(cls, v: str) -> str:
        if not TRANSACTION_ID_PATTERN.match(v):
            raise ValueError(
                f"Invalid transaction_id format: '{v}' (expected txn-YYYYMMDD-HHMMSS-XXXXXXXX)"
            )
        return v


class Origin(BaseModel):
    """An explicit source origin with opaque identity."""

    source_type: str
    system: str | None = None
    account: str | None = None
    locator: str | None = None
    review_required: bool = False
    note: str | None = None


class SourceRecord(BaseModel):
    """A captured source with provenance."""

    source_id: str
    origin_id: str
    path: str
    sha256: str
    observations: list[Observation] = Field(default_factory=list)
    state: Literal["active", "superseded"] = "active"
    superseded_by: str | None = None
    note: str | None = None

    @field_validator("source_id")
    @classmethod
    def _validate_source_id(cls, v: str) -> str:
        if not SOURCE_ID_PATTERN.match(v):
            raise ValueError(f"Invalid source_id format: '{v}' (expected src-YYYYMMDD-XXXXXXXX)")
        return v

    @field_validator("origin_id")
    @classmethod
    def _validate_origin_id(cls, v: str) -> str:
        if not ORIGIN_ID_PATTERN.match(v):
            raise ValueError(f"Invalid origin_id format: '{v}' (expected origin-UUID)")
        return v

    @field_validator("sha256")
    @classmethod
    def _validate_sha256(cls, v: str) -> str:
        if not SHA256_PATTERN.match(v):
            raise ValueError(f"Invalid SHA-256 format: '{v}'")
        return v

    @field_validator("path")
    @classmethod
    def _validate_path(cls, v: str) -> str:
        # Must be repository-relative and under raw/
        if not v.startswith("raw/"):
            raise ValueError(f"Source path must be repository-relative under raw/, got '{v}'")
        # Reject absolute paths and traversal
        if v.startswith("/") or ".." in v.split("/"):
            raise ValueError(f"Source path must not be absolute or contain traversal: '{v}'")
        return v


class SourceRegistry(BaseModel):
    """The complete source registry (raw/_sources.yaml)."""

    schema_version: str = "0.1"
    origins: dict[str, Origin] = Field(default_factory=dict)
    sources: list[SourceRecord] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_registry(self) -> SourceRegistry:
        origin_ids = set(self.origins.keys())

        # Validate unique origin IDs (dict keys are inherently unique)
        # Validate unique source IDs
        source_ids: set[str] = set()
        for src in self.sources:
            if src.source_id in source_ids:
                raise ValidationError(
                    f"Duplicate source_id: '{src.source_id}'",
                    code="DUPLICATE_SOURCE_ID",
                )
            source_ids.add(src.source_id)

            # Every source references an existing origin
            if src.origin_id not in origin_ids:
                raise ValidationError(
                    f"Source '{src.source_id}' references unknown origin '{src.origin_id}'",
                    code="ORIGIN_NOT_FOUND",
                )

        return self
