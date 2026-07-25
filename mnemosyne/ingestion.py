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
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from mnemosyne.errors import ValidationError
from mnemosyne.identifiers import (
    ClockProvider,
    RandomProvider,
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

if TYPE_CHECKING:
    pass

# ---------------------------------------------------------------------------
# Current-content resolution
# ---------------------------------------------------------------------------


def _parse_rfc3339(ts: str) -> datetime:
    """Parse an RFC 3339 / ISO 8601 timestamp into a timezone-aware datetime."""
    return datetime.fromisoformat(ts)


def resolve_current_source(
    registry: SourceRegistry,
    origin_id: str,
) -> SourceRecord | None:
    """Return the current source record for *origin_id*.

    Ordering (most recent wins):
    1. Newest ``observed_at`` instant (timezone-aware)
    2. Newest ``recorded_at`` instant (timezone-aware)
    3. Newest ``transaction_id`` (descending lexical)
    4. Newest ``source_id`` (descending lexical)

    This implements the tie-breaking rules from the spec §11.4.
    """
    origin_sources = [src for src in registry.sources if src.origin_id == origin_id]

    if not origin_sources:
        return None

    def _sort_key(src: SourceRecord) -> tuple[datetime, datetime, str, str]:
        if src.observations:
            newest_obs = max(
                src.observations,
                key=lambda o: (
                    _parse_rfc3339(o.observed_at),
                    _parse_rfc3339(o.recorded_at),
                    o.transaction_id,
                ),
            )
            observed_dt = _parse_rfc3339(newest_obs.observed_at)
            recorded_dt = _parse_rfc3339(newest_obs.recorded_at)
            transaction_id = newest_obs.transaction_id
        else:
            observed_dt = datetime.min.replace(tzinfo=UTC)
            recorded_dt = datetime.min.replace(tzinfo=UTC)
            transaction_id = ""

        return (observed_dt, recorded_dt, transaction_id, src.source_id)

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
    """Find an existing source record with matching origin + SHA-256."""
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
    raw_hashes: dict[str, str] = field(default_factory=dict)


def stage_ingestion(
    staging_root: Path,
    *,
    wiki_root: Path,
    registry_content: str,
    raw_files: dict[str, bytes] | None = None,
) -> StagingResult:
    """Stage planned files into an isolated staging directory.

    Parameters
    ----------
    staging_root:
        The staging directory.  Must not be the live wiki root.
    wiki_root:
        The live wiki root, used for containment validation.
    registry_content:
        The full resulting registry YAML content.
    raw_files:
        Mapping of repo-relative raw paths to their exact bytes.

    Raises
    ------
    ValidationError
        If staging paths escape the staging directory, staging equals
        the wiki root, or hashes don't match after writing.
    """
    # --- Validate staging root isolation ---
    staging_resolved = staging_root.resolve()
    wiki_resolved = wiki_root.resolve()

    if staging_resolved == wiki_resolved:
        raise ValidationError(
            "Staging root must not equal the live wiki root",
            code="STAGING_IS_WIKI_ROOT",
        )

    # Check staging is not inside the live stable raw tree
    live_raw = wiki_resolved / "raw"
    if live_raw.exists() and staging_resolved.is_relative_to(live_raw):
        raise ValidationError(
            "Staging root must not be inside the live raw/ tree",
            code="STAGING_INSIDE_LIVE_RAW",
        )

    # Create staging directory if needed
    if not staging_root.exists():
        staging_root.mkdir(parents=True, exist_ok=True)

    # --- Stage registry at raw/_sources.yaml inside staging tree ---
    staged_registry_dir = staging_root / "raw"
    staged_registry_dir.mkdir(parents=True, exist_ok=True)
    staged_registry = staged_registry_dir / "_sources.yaml"

    # Reject if target already exists
    if staged_registry.exists():
        raise ValidationError(
            f"Staged registry already exists: {staged_registry}",
            code="STAGING_TARGET_EXISTS",
        )

    # Check tmp doesn't exist either
    tmp_registry = staged_registry.with_suffix(staged_registry.suffix + ".tmp")
    if tmp_registry.exists():
        raise ValidationError(
            f"Temporary file already exists: {tmp_registry}",
            code="STAGING_TMP_EXISTS",
        )

    _stage_file_exclusive(staged_registry, registry_content.encode("utf-8"), staging_resolved)

    # --- Stage raw files ---
    raw_hashes: dict[str, str] = {}
    staged_raw_paths: list[Path] = []

    if raw_files:
        for rel_path, content in raw_files.items():
            staged_raw = staging_root / rel_path
            staged_resolved = staged_raw.resolve()

            # Validate containment
            if not staged_resolved.is_relative_to(staging_resolved):
                raise ValidationError(
                    f"Staged raw path escapes staging directory: '{rel_path}'",
                    code="STAGING_ESCAPE",
                )

            # Reject if target already exists
            if staged_raw.exists():
                raise ValidationError(
                    f"Staged raw file already exists: {staged_raw}",
                    code="STAGING_TARGET_EXISTS",
                )

            tmp_raw = staged_raw.with_suffix(staged_raw.suffix + ".tmp")
            if tmp_raw.exists():
                raise ValidationError(
                    f"Temporary file already exists: {tmp_raw}",
                    code="STAGING_TMP_EXISTS",
                )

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
    """Write to a file using exclusive creation (xb mode).

    Fails if the target already exists.  Cleans up the tmp file on failure.
    """
    resolved = path.resolve()
    if not resolved.is_relative_to(staging_root):
        raise ValidationError(
            f"Staging path escapes staging directory: '{path}'",
            code="STAGING_ESCAPE",
        )

    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        # Use exclusive creation — fails if file exists
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(fd, "wb") as f:
            f.write(content)
        # Move tmp to final destination using rename (fails if target exists)
        os.rename(str(tmp), str(path))
    except (FileExistsError, OSError) as exc:
        # Clean up only the tmp file we created
        try:
            if tmp.exists():
                os.unlink(str(tmp))
        except OSError:
            pass
        raise ValidationError(
            f"Failed to stage file (target may exist): {path}",
            code="STAGING_WRITE_ERROR",
        ) from exc


# ---------------------------------------------------------------------------
# Stale-plan validation
# ---------------------------------------------------------------------------


def validate_plan_freshness(
    plan: IngestionPlan,
    current_registry: SourceRegistry,
) -> None:
    """Reject a plan when the registry has changed since planning.

    Raises
    ------
    ValidationError
        If the current registry hash does not match the plan's
        ``starting_registry_hash``.
    """
    current_hash = compute_registry_sha256(current_registry)
    if current_hash != plan.starting_registry_hash:
        raise ValidationError(
            f"Stale plan: registry hash {current_hash} does not match "
            f"plan starting hash {plan.starting_registry_hash}",
            code="STALE_PLAN",
        )


def validate_proposed_registry(plan: IngestionPlan) -> None:
    """Validate that a plan's proposed YAML is structurally valid.

    Raises
    ------
    ValidationError
        If the proposed registry YAML cannot be parsed or fails
        model validation.
    """
    import yaml

    if not plan.proposed_registry_yaml:
        raise ValidationError(
            "Plan has no proposed registry YAML",
            code="MISSING_PROPOSED_REGISTRY",
        )

    try:
        data = yaml.safe_load(plan.proposed_registry_yaml)
    except yaml.YAMLError as exc:
        raise ValidationError(
            f"Malformed proposed registry YAML: {exc}",
            code="MALFORMED_PROPOSED_REGISTRY",
        ) from exc

    try:
        SourceRegistry(**data)
    except Exception as exc:
        raise ValidationError(
            f"Proposed registry failed model validation: {exc}",
            code="INVALID_PROPOSED_REGISTRY",
        ) from exc


# ---------------------------------------------------------------------------
# Idempotence check
# ---------------------------------------------------------------------------


def observation_already_recorded(
    registry: SourceRegistry,
    transaction_id: str,
) -> bool:
    """Return True if *transaction_id* already appears in the registry."""
    for src in registry.sources:
        for obs in src.observations:
            if obs.transaction_id == transaction_id:
                return True
    return False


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
        _clock: ClockProvider | None = None,
        _random: RandomProvider | None = None,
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
            Pre-computed secret scan result.  Required — missing scans
            cause the plan to be rejected.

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

        # --- Mandatory secret scan ---
        if secret_scan_result is None:
            txn_id = generate_transaction_id(self._clock, self._random)
            return IngestionPlan(
                transaction_id=txn_id,
                starting_registry_hash=self.starting_registry_hash,
                origin_id=origin_id,
                origin_action="no-op/rejected",
                source_action=SourceAction(action="no-op/rejected"),
                rejected=True,
                rejection_reason="Secret scan result is required but was not provided",
                warnings=warnings,
            )

        if secret_scan_result.scanner_failed:
            txn_id = generate_transaction_id(self._clock, self._random)
            return IngestionPlan(
                transaction_id=txn_id,
                starting_registry_hash=self.starting_registry_hash,
                origin_id=origin_id,
                origin_action="no-op/rejected",
                source_action=SourceAction(action="no-op/rejected"),
                rejected=True,
                rejection_reason="Secret scanner failed — ingestion aborted",
                warnings=warnings,
            )

        if secret_scan_result.scanner_unavailable:
            txn_id = generate_transaction_id(self._clock, self._random)
            return IngestionPlan(
                transaction_id=txn_id,
                starting_registry_hash=self.starting_registry_hash,
                origin_id=origin_id,
                origin_action="no-op/rejected",
                source_action=SourceAction(action="no-op/rejected"),
                rejected=True,
                rejection_reason="Secret scanner unavailable — ingestion aborted",
                warnings=warnings,
            )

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
                source_action=SourceAction(action="no-op/rejected"),
                rejected=True,
                rejection_reason=f"Origin '{origin_id}' not found in registry",
                secret_scan=secret_scan_result,
                warnings=warnings,
            )

        # Secret scan rejection
        if secret_scan_result.has_findings:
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
                    source_action=SourceAction(action="no-op/rejected"),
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
                secret_scan=secret_scan_result,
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
                secret_scan=secret_scan_result,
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
        secret_scan: SecretScanResult,
    ) -> IngestionPlan:
        """Plan appending an observation to an existing source."""
        # Idempotence: skip if this transaction_id is already recorded
        if observation_already_recorded(self._registry, txn_id):
            return IngestionPlan(
                transaction_id=txn_id,
                starting_registry_hash=self.starting_registry_hash,
                origin_id=origin_id,
                origin_action="no-op",
                source_action=SourceAction(
                    action="no-op",
                    source_id=existing_source.source_id,
                ),
                source_id=existing_source.source_id,
                observed_at=observed_at,
                recorded_at=recorded_at,
                input_sha256=inspection.sha256,
                input_size=inspection.size,
                source_type=source_type,
                raw_file_created=False,
                observation_appended=False,
                secret_scan=secret_scan,
                warnings=warnings,
                rejection_reason="Observation already recorded (idempotent no-op)",
            )

        new_obs = Observation(
            observed_at=observed_at,
            recorded_at=recorded_at,
            transaction_id=txn_id,
            uri=uri,
        )

        new_registry = self._registry.model_copy(deep=True)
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
            origin_action="unchanged",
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
            secret_scan=secret_scan,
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
        secret_scan: SecretScanResult,
    ) -> IngestionPlan:
        """Plan creating a new source record and raw file."""
        # Generate source ID with collision detection
        existing_source_ids = {s.source_id for s in self._registry.sources}
        source_id = generate_source_id(self._clock, self._random)
        max_attempts = 100
        for _ in range(max_attempts):
            if source_id not in existing_source_ids:
                break
            source_id = generate_source_id(self._clock, self._random)
        else:
            return IngestionPlan(
                transaction_id=txn_id,
                starting_registry_hash=self.starting_registry_hash,
                origin_id=origin_id,
                origin_action="no-op/rejected",
                source_action=SourceAction(action="no-op/rejected"),
                rejected=True,
                rejection_reason=f"Cannot generate unique source ID after {max_attempts} attempts",
                secret_scan=secret_scan,
                warnings=warnings,
            )

        # Plan raw destination
        existing_raw_files = {s.path for s in self._registry.sources}
        raw_plan = plan_raw_destination(
            source_type=source_type,
            origin_id=origin_id,
            original_filename=source_path.name,
            _clock=self._clock,
            _random=self._random,
            existing_raw_files=existing_raw_files,
        )

        new_obs = Observation(
            observed_at=observed_at,
            recorded_at=recorded_at,
            transaction_id=txn_id,
            uri=uri,
        )

        new_source = SourceRecord(
            source_id=source_id,
            origin_id=origin_id,
            path=raw_plan.repo_relative_path,
            sha256=inspection.sha256,
            observations=[new_obs],
        )

        new_registry = self._registry.model_copy(deep=True)
        new_registry.sources = [*list(new_registry.sources), new_source]

        proposed_yaml = serialize_registry(new_registry)
        result_hash = hashlib.sha256(proposed_yaml.encode("utf-8")).hexdigest()

        return IngestionPlan(
            transaction_id=txn_id,
            starting_registry_hash=self.starting_registry_hash,
            origin_id=origin_id,
            origin_action="unchanged",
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
            secret_scan=secret_scan,
            uri=uri,
            warnings=warnings,
        )
