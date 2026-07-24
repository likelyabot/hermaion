"""Source-registry repository layer.

Loads, validates, and serialises ``raw/_sources.yaml`` using the
existing Pydantic models.  During Phase 2A, writes target an
explicitly supplied staging path — never the live registry.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import yaml

from mnemosyne.errors import ValidationError
from mnemosyne.models import SourceRegistry

# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def load_registry(path: Path) -> SourceRegistry:
    """Load and validate a source registry from *path*.

    Raises
    ------
    ValidationError
        If the YAML is malformed, missing required keys, or fails
        model validation (duplicate IDs, invalid references, etc.).
    FileNotFoundError
        If *path* does not exist.
    """
    if not path.exists():
        raise FileNotFoundError(f"Registry not found: {path}")

    try:
        raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValidationError(
            f"Malformed registry YAML at {path}: {exc}", code="MALFORMED_REGISTRY"
        ) from exc

    if not isinstance(raw, dict):
        raise ValidationError(
            f"Registry at {path} must be a YAML mapping, got {type(raw).__name__}",
            code="MALFORMED_REGISTRY",
        )

    try:
        return SourceRegistry(**raw)
    except Exception as exc:
        raise ValidationError(
            f"Registry validation failed: {exc}", code="INVALID_REGISTRY"
        ) from exc


# ---------------------------------------------------------------------------
# Deterministic serialization
# ---------------------------------------------------------------------------


def serialize_registry(registry: SourceRegistry) -> str:
    """Serialize *registry* to deterministic YAML bytes.

    Produces stable output: origins are sorted by ID, sources by
    source_id, observations in their original order.  Preserves human
    notes and metadata.
    """

    def _origin_representer(dumper: yaml.SafeDumper, origin: Any) -> yaml.MappingNode:
        mapping = {
            "source_type": origin.source_type,
            "system": origin.system,
            "account": origin.account,
            "locator": origin.locator,
            "review_required": origin.review_required,
            "note": origin.note,
        }
        return dumper.represent_mapping("tag:yaml.org,2002:map", mapping)

    def _observation_representer(dumper: yaml.SafeDumper, obs: Any) -> yaml.MappingNode:
        mapping: dict[str, Any] = {
            "observed_at": obs.observed_at,
            "recorded_at": obs.recorded_at,
            "transaction_id": obs.transaction_id,
        }
        if obs.uri is not None:
            mapping["uri"] = obs.uri
        return dumper.represent_mapping("tag:yaml.org,2002:map", mapping)

    def _sourcerecord_representer(dumper: yaml.SafeDumper, src: Any) -> yaml.MappingNode:
        mapping: dict[str, Any] = {
            "source_id": src.source_id,
            "origin_id": src.origin_id,
            "path": src.path,
            "sha256": src.sha256,
            "observations": src.observations,
            "state": src.state,
            "superseded_by": src.superseded_by,
        }
        if src.note is not None:
            mapping["note"] = src.note
        return dumper.represent_mapping("tag:yaml.org,2002:map", mapping)

    class _DeterministicDumper(yaml.SafeDumper):
        pass

    _DeterministicDumper.add_representer(
        type(registry.origins[next(iter(registry.origins))]) if registry.origins else None,  # type: ignore[arg-type]
        _origin_representer,
    )
    _DeterministicDumper.add_representer(
        type(registry.sources[0]) if registry.sources else None,  # type: ignore[arg-type]
        _sourcerecord_representer,
    )
    _DeterministicDumper.add_representer(
        type(registry.sources[0].observations[0])
        if registry.sources and registry.sources[0].observations
        else None,  # type: ignore[arg-type]
        _observation_representer,
    )

    # Build the output dict with deterministic ordering
    sorted_origins = dict(sorted(registry.origins.items()))
    sorted_sources = sorted(registry.sources, key=lambda s: s.source_id)

    output: dict[str, Any] = {
        "schema_version": registry.schema_version,
        "origins": sorted_origins,
        "sources": sorted_sources,
    }

    return yaml.dump(
        output,
        Dumper=_DeterministicDumper,
        default_flow_style=False,
        sort_keys=False,
        allow_unicode=True,
    )


def compute_registry_sha256(registry: SourceRegistry) -> str:
    """Compute SHA-256 of the deterministic serialization of *registry*."""
    content = serialize_registry(registry)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Hash verification
# ---------------------------------------------------------------------------


def verify_source_hash(source_path: Path) -> str:
    """Read *source_path* in binary mode and return its SHA-256 hex digest.

    Streams the file to handle large files without loading them fully
    into memory.

    Raises
    ------
    FileNotFoundError
        If *source_path* does not exist.
    IsADirectoryError
        If *source_path* is a directory.
    ValidationError
        If the file is not readable.
    """
    if not source_path.exists():
        raise FileNotFoundError(f"Source file not found: {source_path}")
    if source_path.is_dir():
        raise IsADirectoryError(f"Expected a file, got directory: {source_path}")

    try:
        h = hashlib.sha256()
        with open(source_path, "rb") as f:
            while True:
                chunk = f.read(65536)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()
    except PermissionError as exc:
        raise ValidationError(
            f"Cannot read source file: {source_path}", code="UNREADABLE_SOURCE"
        ) from exc
