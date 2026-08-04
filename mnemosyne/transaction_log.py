"""Append-only transaction log for audit and idempotency.

Records every applied transaction in ``raw/.transactions.yaml``.
Used by the transaction engine to detect duplicate applies and
provide an audit trail.

The log is append-only — entries are never edited or deleted.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from mnemosyne.errors import ValidationError


@dataclass(frozen=True)
class TransactionEntry:
    """A single entry in the transaction log."""

    transaction_id: str
    applied_at: str
    actions: list[str]
    registry_hash_before: str
    registry_hash_after: str
    notes: str | None = None


def _log_path(wiki_root: Path) -> Path:
    """Return the transaction log path for *wiki_root*."""
    raw_dir = wiki_root / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    return raw_dir / ".transactions.yaml"


def load_transaction_log(wiki_root: Path) -> list[TransactionEntry]:
    """Load the transaction log from *wiki_root*.

    Returns an empty list if the log does not yet exist.

    Raises
    ------
    ValidationError
        If the log exists but is malformed.
    """
    log = _log_path(wiki_root)
    if not log.exists():
        return []

    try:
        raw: Any = yaml.safe_load(log.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValidationError(
            f"Malformed transaction log at {log}: {exc}",
            code="MALFORMED_TRANSACTION_LOG",
        ) from exc

    if raw is None:
        return []

    if not isinstance(raw, list):
        raise ValidationError(
            f"Transaction log at {log} must be a YAML list, got {type(raw).__name__}",
            code="MALFORMED_TRANSACTION_LOG",
        )

    entries: list[TransactionEntry] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValidationError(
                f"Transaction log entry must be a mapping, got {type(item).__name__}",
                code="MALFORMED_TRANSACTION_LOG",
            )
        try:
            entries.append(TransactionEntry(**item))
        except TypeError as exc:
            raise ValidationError(
                f"Invalid transaction log entry: {exc}",
                code="MALFORMED_TRANSACTION_LOG",
            ) from exc

    return entries


def append_transaction(
    wiki_root: Path,
    *,
    transaction_id: str,
    applied_at: str,
    actions: list[str],
    registry_hash_before: str,
    registry_hash_after: str,
    notes: str | None = None,
) -> None:
    """Append a transaction entry to the log.

    Loads existing entries, appends the new one, and writes atomically
    via a temp file + rename.

    Raises
    ------
    ValidationError
        If the log is malformed or the write fails.
    """
    log = _log_path(wiki_root)
    existing = load_transaction_log(wiki_root)

    new_entry = TransactionEntry(
        transaction_id=transaction_id,
        applied_at=applied_at,
        actions=actions,
        registry_hash_before=registry_hash_before,
        registry_hash_after=registry_hash_after,
        notes=notes,
    )
    existing.append(new_entry)

    # Serialize to YAML list
    data: list[dict[str, Any]] = []
    for entry in existing:
        entry_dict: dict[str, Any] = {
            "transaction_id": entry.transaction_id,
            "applied_at": entry.applied_at,
            "actions": entry.actions,
            "registry_hash_before": entry.registry_hash_before,
            "registry_hash_after": entry.registry_hash_after,
        }
        if entry.notes is not None:
            entry_dict["notes"] = entry.notes
        data.append(entry_dict)

    content = yaml.dump(data, default_flow_style=False, sort_keys=False, allow_unicode=True)

    # Atomic write via temp + rename
    tmp = log.with_suffix(".tmp")
    try:
        tmp.write_text(content, encoding="utf-8")
        os.replace(str(tmp), str(log))
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def is_transaction_applied(wiki_root: Path, transaction_id: str) -> bool:
    """Check whether *transaction_id* has already been applied."""
    entries = load_transaction_log(wiki_root)
    return any(e.transaction_id == transaction_id for e in entries)


def get_applied_transactions(wiki_root: Path) -> list[TransactionEntry]:
    """Return all applied transaction entries."""
    return load_transaction_log(wiki_root)
