"""Ingestion planning engine — core Phase 2A logic.

Orchestrates:
- Registry loading and hash computation
- Origin lookup and creation planning
- Source deduplication (same origin + same SHA-256 → append)
- A → B → A content reversion
- Raw path planning
- Observation creation
- Staging layer
- Current-content resolution

Does **not** mutate the live registry or raw tree.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from mnemosyne.errors import ValidationError
from mnemosyne.identifiers import (
    SystemClock,
    SystemRandom,
    generate_source_id,
    generate_transaction_id,
)
from mnemosyne.models import Observation, SourceRecord, SourceRegistry
from mnemosyne.origins import OriginService
from mnemosyne.plans import (
    IngestionPlan,
    IngestionWarning,
    SecretScanResult,
    SourceAction,
)
from mnemosyne.registry import (
    compute_registry_sha256,
    serialize_registry,
)
from mnemosyne.source_inspection import SourceInspection, inspect_source
from mnemosyne.source_paths import plan_raw_destination

# ---------------------------------------------------------------------------
# Current-content resolution
# ---------------------------------------------------------------------------


def resolve_current_source(
    registry: SourceRegistry,
    origin_id: str,
) -> SourceRecord | None:
    """Return the current source record for *origin_id*.

    Ordering (most recent wins):
    1. Newest ``observed_at``
    2. Newest ``recorded_at``
    3. Newest ``transaction_id`` (descending lexical)
    4. Newest ``source_id`` (descending lexical)

    This implements the tie-breaking rules from the spec §11.4.
    """
    origin_sources = [src for src in registry.sources if src.origin_id == origin_id]

    if not origin_sources:
        return None

    def _sort_key(src: SourceRecord) -> tuple[str, str, str, str]:
        # Get the newest observation in this source record
        if src.observations:
            newest_obs = max(
                src.observations,
                key=lambda o: (o.observed_at, o.recorded_at, o.transaction_id),
            )
            observed_at = newest_obs.observed_at
            recorded_at = newest_obs.recorded_at
            transaction_id = newest_obs.transaction_id
        else:
            observed_at = ""
            recorded_at = ""
            transaction_id = ""

        return (observed_at, recorded_at, transaction_id, src.source_id)

    # Sort descending (newest first)
    sorted_sources = sorted(origin_sources, key=_sort_key, reverse=True)
    return sorted_sources[0]


# ---------------------------------------------------------------------------
# Deduplication
# ---------------------------------------------------------------------------


def find_matching_source(
    registry: SourceRegistry,
    origin_id: str,
    sha256: str,
) -> SourceRecord | None:
    """Find an existing source record with matching origin + SHA-256.

    Returns the first matching source, or ``None``.
    """
    for src in registry.sources:
        if src.origin_id == origin_id and src.sha256 == sha256:
            return src
    return None


# ---------------------------------------------------------------------------
# Staging layer
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StagingResult:
    """Result of staging planned files to an isolated directory."""

    staging_dir: Path
    staged_registry_path: Path | None = None
    staged_raw_paths: list[Path] = field(default_factory=list)
    registry_content: str = ""
    raw_hashes: dict[str, str] = field(default_factory=dict)  # repo_relative_path -> sha256


def stage_ingestion(
    staging_root: Path,
    *,
    registry_content: str,
    raw_files: dict[str, bytes] | None = None,
) -> StagingResult:
    """Stage planned files into an isolated staging directory.

    Parameters
    ----------
    staging_root:
        The staging directory.  Must not be the live wiki root.
    registry_content:
        The full resulting registry YAML content.
    raw_files:
        Mapping of repo-relative raw paths to their exact bytes.

    Raises
    ------
    ValidationError
        If staging paths escape the staging directory or hashes don't
        match after writing.
    """
    # Validate staging directory
    if not staging_root.exists():
        staging_root.mkdir(parents=True, exist_ok=True)

    staging_resolved = staging_root.resolve()

    # Stage registry
    staged_registry = staging_root / "_sources.yaml"
    _stage_file_exclusive(staged_registry, registry_content.encode("utf-8"), staging_resolved)

    # Stage raw files
    raw_hashes: dict[str, str] = {}
    staged_raw_paths: list[Path] = []

    if raw_files:
        for rel_path, content in raw_files.items():
            staged_raw = staging_root / rel_path
            # Validate containment
            staged_resolved = staged_raw.resolve()
            if not staged_resolved.is_relative_to(staging_resolved):
                raise ValidationError(
                    f"Staged raw path escapes staging directory: '{rel_path}'",
                    code="STAGING_ESCAPE",
                )

            # Write with exclusive creation
            staged_raw.parent.mkdir(parents=True, exist_ok=True)
            _stage_file_exclusive(staged_raw, content, staging_resolved)

            # Verify hash
            expected_hash = hashlib.sha256(content).hexdigest()
            actual_hash = hashlib.sha256(staged_raw.read_bytes()).hexdigest()
            if expected_hash != actual_hash:
                raise ValidationError(
                    f"Staged hash mismatch for '{rel_path}': "
                    f"expected {expected_hash}, got {actual_hash}",
                    code="STAGING_HASH_MISMATCH",
                )

            raw_hashes[rel_path] = expected_hash
            staged_raw_paths.append(staged_raw)

    return StagingResult(
        staging_dir=staging_root,
        staged_registry_path=staged_registry,
        staged_raw_paths=staged_raw_paths,
        registry_content=registry_content,
        raw_hashes=raw_hashes,
    )


def _stage_file_exclusive(path: Path, content: bytes, staging_root: Path) -> None:
    """Write to a file in the staging directory with containment check."""
    resolved = path.resolve()
    if not resolved.is_relative_to(staging_root):
        raise ValidationError(
            f"Staging path escapes staging directory: '{path}'",
            code="STAGING_ESCAPE",
        )

    # Write atomically
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(content)
    tmp.replace(path)


# ---------------------------------------------------------------------------
# Ingestion planner
# ---------------------------------------------------------------------------


class IngestionPlanner:
    """Plan source ingestion operations without mutating the live registry.

    During Phase 2A, this produces :class:`IngestionPlan` objects and
    stages files to an isolated directory.
    """

    def __init__(
        self,
        registry: SourceRegistry,
        wiki_root: Path,
        _clock: SystemClock | None = None,
        _random: SystemRandom | None = None,
    ) -> None:
        self._registry = registry
        self._wiki_root = wiki_root
        self._clock = _clock or SystemClock()
        self._random = _random or SystemRandom()

    @property
    def registry(self) -> SourceRegistry:
        return self._registry

    @property
    def starting_registry_hash(self) -> str:
        return compute_registry_sha256(self._registry)

    def plan_ingest(
        self,
        *,
        source_path: Path,
        origin_id: str,
        source_type: str,
        observed_at: str | None = None,
        uri: str | None = None,
        secret_scan_result: SecretScanResult | None = None,
    ) -> IngestionPlan:
        """Build an ingestion plan for *source_path* under *origin_id*.

        Parameters
        ----------
        source_path:
            Path to the source file to ingest.
        origin_id:
            The origin ID to associate with this ingestion.
        source_type:
            The source type (e.g. ``"live-api"``).
        observed_at:
            RFC3339 timestamp of when content was observed.
            Defaults to current UTC time.
        uri:
            Source URI, when applicable.
        secret_scan_result:
            Pre-computed secret scan result.  If the scan found
            high-confidence secrets, the plan is rejected.

        Returns
        -------
        IngestionPlan
            An immutable plan.  During Phase 2A, this plan is not
            applied to the live repository.
        """
        warnings: list[IngestionWarning] = []
        now = self._clock.now_utc()
        recorded_at = now.strftime("%Y-%m-%dT%H:%M:%S+00:00")

        if observed_at is None:
            observed_at = now.strftime("%Y-%m-%dT%H:%M:%S+00:00")

        # Inspect the source
        inspection = inspect_source(source_path)

        # Check origin exists
        origin_service = OriginService(self._registry)
        origin_result = origin_service.resolve_origin(origin_id)
        if not origin_result.found:
            # Rejected: origin doesn't exist
            txn_id = generate_transaction_id(self._clock, self._random)
            return IngestionPlan(
                transaction_id=txn_id,
                starting_registry_hash=self.starting_registry_hash,
                origin_id=origin_id,
                origin_action="no-op/rejected",
                source_action=SourceAction(action="no-op"),
                rejected=True,
                rejection_reason=f"Origin '{origin_id}' not found in registry",
                warnings=warnings,
            )

        # Secret scan rejection
        if secret_scan_result and secret_scan_result.has_findings:
            high_severity = [
                f for f in secret_scan_result.findings if f.severity in ("high", "critical")
            ]
            if high_severity:
                txn_id = generate_transaction_id(self._clock, self._random)
                return IngestionPlan(
                    transaction_id=txn_id,
                    starting_registry_hash=self.starting_registry_hash,
                    origin_id=origin_id,
                    origin_action="no-op/rejected",
                    source_action=SourceAction(action="no-op"),
                    rejected=True,
                    rejection_reason=f"Secret scan found {len(high_severity)} high-severity finding(s)",
                    secret_scan=secret_scan_result,
                    warnings=warnings,
                )
            else:
                warnings.append(
                    IngestionWarning(
                        code="SECRET_SCAN_LOW_SEVERITY",
                        message=f"Secret scan found {len(secret_scan_result.findings)} low-severity finding(s)",
                    )
                )

        # Deduplication check
        existing_source = find_matching_source(self._registry, origin_id, inspection.sha256)

        txn_id = generate_transaction_id(self._clock, self._random)

        if existing_source:
            # Same origin + same SHA-256 → append observation
            return self._plan_append_observation(
                txn_id=txn_id,
                existing_source=existing_source,
                observed_at=observed_at,
                recorded_at=recorded_at,
                uri=uri,
                inspection=inspection,
                origin_id=origin_id,
                source_type=source_type,
                warnings=warnings,
            )
        else:
            # New source record + new raw file
            return self._plan_new_source(
                txn_id=txn_id,
                origin_id=origin_id,
                source_type=source_type,
                observed_at=observed_at,
                recorded_at=recorded_at,
                uri=uri,
                inspection=inspection,
                source_path=source_path,
                warnings=warnings,
            )

    def _plan_append_observation(
        self,
        *,
        txn_id: str,
        existing_source: SourceRecord,
        observed_at: str,
        recorded_at: str,
        uri: str | None,
        inspection: SourceInspection,
        origin_id: str,
        source_type: str,
        warnings: list[IngestionWarning],
    ) -> IngestionPlan:
        """Plan appending an observation to an existing source."""
        # Create the new observation
        new_obs = Observation(
            observed_at=observed_at,
            recorded_at=recorded_at,
            transaction_id=txn_id,
            uri=uri,
        )

        # Build a new registry with the appended observation
        new_registry = self._registry.model_copy(deep=True)
        # Update the source in place
        for i, src in enumerate(new_registry.sources):
            if src.source_id == existing_source.source_id:
                new_registry.sources[i] = src.model_copy(deep=True)
                new_registry.sources[i].observations = [*list(src.observations), new_obs]
                break

        proposed_yaml = serialize_registry(new_registry)
        result_hash = hashlib.sha256(proposed_yaml.encode("utf-8")).hexdigest()

        return IngestionPlan(
            transaction_id=txn_id,
            starting_registry_hash=self.starting_registry_hash,
            origin_id=origin_id,
            origin_action="no-op/rejected",  # origin not changing
            source_action=SourceAction(
                action="append-observation",
                source_id=existing_source.source_id,
                observation_index=len(existing_source.observations),
            ),
            source_id=existing_source.source_id,
            observed_at=observed_at,
            recorded_at=recorded_at,
            input_sha256=inspection.sha256,
            input_size=inspection.size,
            source_type=source_type,
            raw_file_created=False,
            observation_appended=True,
            proposed_registry_yaml=proposed_yaml,
            resulting_registry_sha256=result_hash,
            uri=uri,
            warnings=warnings,
        )

    def _plan_new_source(
        self,
        *,
        txn_id: str,
        origin_id: str,
        source_type: str,
        observed_at: str,
        recorded_at: str,
        uri: str | None,
        inspection: SourceInspection,
        source_path: Path,
        warnings: list[IngestionWarning],
    ) -> IngestionPlan:
        """Plan creating a new source record and raw file."""
        # Generate source ID
        source_id = generate_source_id(self._clock, self._random)

        # Plan raw destination
        raw_plan = plan_raw_destination(
            source_type=source_type,
            origin_id=origin_id,
            original_filename=source_path.name,
            _clock=self._clock,
            existing_raw_files={s.path for s in self._registry.sources},
        )

        # Create the new observation
        new_obs = Observation(
            observed_at=observed_at,
            recorded_at=recorded_at,
            transaction_id=txn_id,
            uri=uri,
        )

        # Create the new source record
        new_source = SourceRecord(
            source_id=source_id,
            origin_id=origin_id,
            path=raw_plan.repo_relative_path,
            sha256=inspection.sha256,
            observations=[new_obs],
        )

        # Build new registry
        new_registry = self._registry.model_copy(deep=True)
        new_registry.sources = [*list(new_registry.sources), new_source]

        proposed_yaml = serialize_registry(new_registry)
        result_hash = hashlib.sha256(proposed_yaml.encode("utf-8")).hexdigest()

        return IngestionPlan(
            transaction_id=txn_id,
            starting_registry_hash=self.starting_registry_hash,
            origin_id=origin_id,
            origin_action="no-op/rejected",  # origin not changing
            source_action=SourceAction(
                action="create",
                source_id=source_id,
            ),
            source_id=source_id,
            observed_at=observed_at,
            recorded_at=recorded_at,
            input_sha256=inspection.sha256,
            input_size=inspection.size,
            source_type=source_type,
            planned_raw_destination=raw_plan.repo_relative_path,
            raw_file_created=True,
            observation_appended=False,
            proposed_registry_yaml=proposed_yaml,
            resulting_registry_sha256=result_hash,
            uri=uri,
            warnings=warnings,
        )
