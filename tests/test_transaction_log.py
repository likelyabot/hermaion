"""Tests for the transaction log (mnemosyne/transaction_log)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from mnemosyne.errors import ValidationError
from mnemosyne.transaction_log import (
    append_transaction,
    get_applied_transactions,
    is_transaction_applied,
    load_transaction_log,
)


@pytest.fixture()
def wiki_root(tmp_path: Path) -> Path:
    """Create a minimal wiki root structure."""
    root = tmp_path / "wiki"
    root.mkdir()
    (root / "raw").mkdir()
    return root


class TestLoadTransactionLog:
    def test_empty_when_no_log(self, wiki_root: Path) -> None:
        """Returns empty list when log file doesn't exist."""
        assert load_transaction_log(wiki_root) == []

    def test_empty_when_log_is_null_yaml(self, wiki_root: Path) -> None:
        """Returns empty list when log contains null YAML."""
        log = wiki_root / "raw" / ".transactions.yaml"
        log.write_text("", encoding="utf-8")
        assert load_transaction_log(wiki_root) == []

    def test_loads_valid_entries(self, wiki_root: Path) -> None:
        """Loads valid transaction entries."""
        log = wiki_root / "raw" / ".transactions.yaml"
        data = [
            {
                "transaction_id": "txn-20260701-120000-aabbccdd",
                "applied_at": "2026-07-01T12:00:00+00:00",
                "actions": ["registry_updated"],
                "registry_hash_before": "abc123",
                "registry_hash_after": "def456",
            }
        ]
        log.write_text(yaml.dump(data), encoding="utf-8")
        entries = load_transaction_log(wiki_root)
        assert len(entries) == 1
        assert entries[0].transaction_id == "txn-20260701-120000-aabbccdd"
        assert entries[0].actions == ["registry_updated"]

    def test_loads_with_notes(self, wiki_root: Path) -> None:
        """Notes field is loaded correctly."""
        log = wiki_root / "raw" / ".transactions.yaml"
        data = [
            {
                "transaction_id": "txn-20260701-120000-aabbccdd",
                "applied_at": "2026-07-01T12:00:00+00:00",
                "actions": ["registry_updated"],
                "registry_hash_before": "abc123",
                "registry_hash_after": "def456",
                "notes": "Manual review passed",
            }
        ]
        log.write_text(yaml.dump(data), encoding="utf-8")
        entries = load_transaction_log(wiki_root)
        assert entries[0].notes == "Manual review passed"

    def test_malformed_log_raises(self, wiki_root: Path) -> None:
        """Malformed YAML raises ValidationError."""
        log = wiki_root / "raw" / ".transactions.yaml"
        log.write_text("{{invalid yaml", encoding="utf-8")
        with pytest.raises(ValidationError):
            load_transaction_log(wiki_root)

    def test_non_list_log_raises(self, wiki_root: Path) -> None:
        """Log that is a dict instead of list raises."""
        log = wiki_root / "raw" / ".transactions.yaml"
        log.write_text("key: value", encoding="utf-8")
        with pytest.raises(ValidationError):
            load_transaction_log(wiki_root)

    def test_invalid_entry_raises(self, wiki_root: Path) -> None:
        """Invalid entry (non-dict) raises."""
        log = wiki_root / "raw" / ".transactions.yaml"
        log.write_text("- just a string", encoding="utf-8")
        with pytest.raises(ValidationError):
            load_transaction_log(wiki_root)


class TestAppendTransaction:
    def test_creates_log(self, wiki_root: Path) -> None:
        """Creates the log file when it doesn't exist."""
        append_transaction(
            wiki_root,
            transaction_id="txn-20260701-120000-aabbccdd",
            applied_at="2026-07-01T12:00:00+00:00",
            actions=["registry_updated"],
            registry_hash_before="abc123",
            registry_hash_after="def456",
        )
        log = wiki_root / "raw" / ".transactions.yaml"
        assert log.exists()

    def test_appends_to_existing(self, wiki_root: Path) -> None:
        """Appends to an existing log without overwriting."""
        append_transaction(
            wiki_root,
            transaction_id="txn-20260701-120000-aabbccdd",
            applied_at="2026-07-01T12:00:00+00:00",
            actions=["registry_updated"],
            registry_hash_before="abc123",
            registry_hash_after="def456",
        )
        append_transaction(
            wiki_root,
            transaction_id="txn-20260701-130000-11223344",
            applied_at="2026-07-01T13:00:00+00:00",
            actions=["registry_updated", "raw_file_created:raw/api/file.yaml"],
            registry_hash_before="def456",
            registry_hash_after="ghi789",
        )
        entries = load_transaction_log(wiki_root)
        assert len(entries) == 2
        assert entries[0].transaction_id == "txn-20260701-120000-aabbccdd"
        assert entries[1].transaction_id == "txn-20260701-130000-11223344"

    def test_preserves_existing_entries(self, wiki_root: Path) -> None:
        """Existing entries are preserved after append."""
        append_transaction(
            wiki_root,
            transaction_id="txn-20260701-120000-aabbccdd",
            applied_at="2026-07-01T12:00:00+00:00",
            actions=["registry_updated"],
            registry_hash_before="abc123",
            registry_hash_after="def456",
        )
        append_transaction(
            wiki_root,
            transaction_id="txn-20260701-130000-11223344",
            applied_at="2026-07-01T13:00:00+00:00",
            actions=["registry_updated"],
            registry_hash_before="def456",
            registry_hash_after="ghi789",
        )
        entries = load_transaction_log(wiki_root)
        assert len(entries) == 2


class TestIsTransactionApplied:
    def test_not_applied_when_empty(self, wiki_root: Path) -> None:
        """Transaction is not applied when log is empty."""
        assert not is_transaction_applied(wiki_root, "txn-20260701-120000-aabbccdd")

    def test_applied_after_append(self, wiki_root: Path) -> None:
        """Transaction is found after it's appended."""
        append_transaction(
            wiki_root,
            transaction_id="txn-20260701-120000-aabbccdd",
            applied_at="2026-07-01T12:00:00+00:00",
            actions=["registry_updated"],
            registry_hash_before="abc123",
            registry_hash_after="def456",
        )
        assert is_transaction_applied(wiki_root, "txn-20260701-120000-aabbccdd")

    def test_different_txn_not_found(self, wiki_root: Path) -> None:
        """Different transaction ID is not found."""
        append_transaction(
            wiki_root,
            transaction_id="txn-20260701-120000-aabbccdd",
            applied_at="2026-07-01T12:00:00+00:00",
            actions=["registry_updated"],
            registry_hash_before="abc123",
            registry_hash_after="def456",
        )
        assert not is_transaction_applied(wiki_root, "txn-20260701-130000-11223344")


class TestGetAppliedTransactions:
    def test_returns_all_entries(self, wiki_root: Path) -> None:
        """Returns all applied transactions."""
        append_transaction(
            wiki_root,
            transaction_id="txn-20260701-120000-aabbccdd",
            applied_at="2026-07-01T12:00:00+00:00",
            actions=["registry_updated"],
            registry_hash_before="abc123",
            registry_hash_after="def456",
        )
        append_transaction(
            wiki_root,
            transaction_id="txn-20260701-130000-11223344",
            applied_at="2026-07-01T13:00:00+00:00",
            actions=["registry_updated"],
            registry_hash_before="def456",
            registry_hash_after="ghi789",
        )
        entries = get_applied_transactions(wiki_root)
        assert len(entries) == 2

    def test_returns_empty_when_no_log(self, wiki_root: Path) -> None:
        """Returns empty list when no log exists."""
        assert get_applied_transactions(wiki_root) == []
