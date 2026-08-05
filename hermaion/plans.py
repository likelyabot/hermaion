"""Immutable ingestion planning domain objects.

Plans record enough information for the Phase 2B transaction engine to
apply changes safely.  During Phase 2A, plans are produced but not
applied to the live repository.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

# ---------------------------------------------------------------------------
# Action types
# ---------------------------------------------------------------------------

IngestionAction = Literal[
    "create-origin",
    "create-source",
    "append-observation",
    "create-origin-and-source",
    "no-op",
    "unchanged",
    "no-op/rejected",
]


# ---------------------------------------------------------------------------
# Secret scan result
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SecretScanResult:
    """Result of a secret preflight scan on source content."""

    clean: bool
    findings: list[SecretFinding] = field(default_factory=list)
    scanner_failed: bool = False
    scanner_unavailable: bool = False

    @property
    def has_findings(self) -> bool:
        return len(self.findings) > 0


@dataclass(frozen=True)
class SecretFinding:
    """A single secret finding."""

    category: str
    file: str
    line: int | None = None
    severity: Literal["low", "medium", "high", "critical"] = "medium"


# ---------------------------------------------------------------------------
# Warning
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class IngestionWarning:
    """A non-blocking warning during planning."""

    code: str
    message: str


# ---------------------------------------------------------------------------
# Source action (what happens to a source record)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SourceAction:
    """What happens to a source record during ingestion."""

    action: Literal["create", "append-observation", "no-op", "no-op/rejected"]
    source_id: str | None = None  # Set when creating
    observation_index: int | None = None  # New index after append


# ---------------------------------------------------------------------------
# Ingestion Plan
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class IngestionPlan:
    """Immutable plan for a source ingestion operation.

    This plan records everything needed for the Phase 2B transaction
    engine to apply the change safely.  It does **not** contain raw
    secret values.

    Attributes
    ----------
    transaction_id:
        The transaction ID carried into Phase 2B.
    starting_registry_hash:
        SHA-256 of the registry at planning time.  A stale hash on
        replanning indicates the registry changed and the plan should
        be regenerated.
    origin_id:
        The origin ID this ingestion relates to.
    origin_action:
        What happens to the origin (create, no-op, etc.).
    source_action:
        What happens to the source record.
    source_id:
        Source ID when creating a new source.
    observed_at:
        RFC3339 timestamp of when the content was observed.
    recorded_at:
        RFC3339 timestamp of when the plan was created (Phase 2A) or
        the transaction will be recorded (Phase 2B).
    input_sha256:
        SHA-256 of the exact input bytes.
    input_size:
        Size of the input in bytes.
    source_type:
        The source type category.
    planned_raw_destination:
        Proposed repository-relative path for the raw file.
    raw_file_created:
        Whether a new raw file will be created.
    observation_appended:
        Whether an observation will be appended to an existing source.
    proposed_registry_yaml:
        The full resulting registry YAML content after applying this
        plan.
    resulting_registry_sha256:
        SHA-256 of the proposed registry YAML.
    secret_scan:
        Result of the secret preflight scan.
    warnings:
        Non-blocking warnings generated during planning.
    rejected:
        Whether the plan was rejected (e.g. due to secrets).
    rejection_reason:
        Human-readable reason for rejection, if any.
    uri:
        Source URI, when applicable.
    """

    transaction_id: str
    starting_registry_hash: str
    origin_id: str
    origin_action: IngestionAction
    source_action: SourceAction
    source_id: str | None = None
    observed_at: str = ""
    recorded_at: str = ""
    input_sha256: str = ""
    input_size: int = 0
    source_type: str = ""
    planned_raw_destination: str = ""
    raw_file_created: bool = False
    observation_appended: bool = False
    proposed_registry_yaml: str = ""
    resulting_registry_sha256: str = ""
    secret_scan: SecretScanResult | None = None
    warnings: list[IngestionWarning] = field(default_factory=list)
    rejected: bool = False
    rejection_reason: str = ""
    uri: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a plain dict for JSON output.

        The output contains exactly the fields that IngestionPlan's
        constructor accepts (plus a small set of read-only metadata
        prefixed with ``_meta_`` so the CLI can filter them out).
        This guarantees a lossless JSON round-trip.
        """
        result: dict[str, Any] = {
            "transaction_id": self.transaction_id,
            "starting_registry_hash": self.starting_registry_hash,
            "origin_id": self.origin_id,
            "origin_action": self.origin_action,
            "source_action": {
                "action": self.source_action.action,
                "source_id": self.source_action.source_id,
            },
            "source_id": self.source_id,
            "observed_at": self.observed_at,
            "recorded_at": self.recorded_at,
            "input_sha256": self.input_sha256,
            "input_size": self.input_size,
            "source_type": self.source_type,
            "planned_raw_destination": self.planned_raw_destination,
            "raw_file_created": self.raw_file_created,
            "observation_appended": self.observation_appended,
            "proposed_registry_yaml": self.proposed_registry_yaml,
            "resulting_registry_sha256": self.resulting_registry_sha256,
            "warnings": [{"code": w.code, "message": w.message} for w in self.warnings],
            "rejected": self.rejected,
            "rejection_reason": self.rejection_reason,
            "uri": self.uri,
        }
        # Read-only metadata (not IngestionPlan fields) — prefixed so CLI
        # can safely filter them out during reconstruction.
        if self.secret_scan is not None:
            result["_meta_secret_scan_clean"] = self.secret_scan.clean
            result["_meta_secret_scan_findings"] = len(self.secret_scan.findings)
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IngestionPlan:
        """Reconstruct an IngestionPlan from a dict (e.g. JSON).

        Filters out ``_meta_`` prefix keys and reconstructs the
        nested ``SourceAction`` and ``IngestionWarning`` objects.
        """
        import copy

        data = copy.deepcopy(data)

        # Remove metadata-only keys
        meta_keys = [k for k in data if k.startswith("_meta_")]
        for k in meta_keys:
            del data[k]

        # Reconstruct SourceAction from dict
        if isinstance(data.get("source_action"), dict):
            sa = data["source_action"]
            data["source_action"] = SourceAction(
                action=sa["action"],
                source_id=sa.get("source_id"),
            )

        # Reconstruct warnings from dicts
        if "warnings" in data:
            data["warnings"] = [
                IngestionWarning(code=w["code"], message=w["message"]) for w in data["warnings"]
            ]

        return cls(**data)
