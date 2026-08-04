"""Tests for the transaction engine (mnemosyne/transaction)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from mnemosyne.identifiers import (
    ClockProvider,
    RandomProvider,
    SystemClock,
    SystemRandom,
)
from mnemosyne.models import Origin, SourceRecord, SourceRegistry
from mnemosyne.plans import (
    IngestionPlan,
    SecretScanResult,
    SourceAction,
)
from mnemosyne.registry import (
    compute_registry_sha256,
    load_registry,
    serialize_registry,
)
from mnemosyne.transaction import (
    TransactionError,
    TransactionResult,
    apply_plan,
    plan_and_apply,
)
from mnemosyne.transaction_log import is_transaction_applied

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def wiki_root_with_git(tmp_path: Path) -> Path:
    """Create a wiki root with Git initialized and empty registry."""
    root = tmp_path / "wiki"
    root.mkdir()
    (root / "raw").mkdir()
    (root / "scratch").mkdir()

    # Empty registry
    registry_content = 'schema_version: "0.1"\n\norigins: {}\n\nsources: []\n'
    (root / "raw" / "_sources.yaml").write_text(registry_content, encoding="utf-8")

    # Initialize git
    git_env = os.environ.copy()
    git_env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    git_env["GIT_CONFIG_SYSTEM"] = "/dev/null"
    git_env["GIT_AUTHOR_NAME"] = "test"
    git_env["GIT_AUTHOR_EMAIL"] = "test@test.com"
    git_env["GIT_COMMITTER_NAME"] = "test"
    git_env["GIT_COMMITTER_EMAIL"] = "test@test.com"

    # Add .gitignore to exclude .mnemosyne/ from tracking
    (root / ".gitignore").write_text(".mnemosyne/\nscratch/\nraw/inbox/\n", encoding="utf-8")

    subprocess.run(
        ["git", "init", "-b", "main"], cwd=root, capture_output=True, check=True, env=git_env
    )
    subprocess.run(["git", "add", "."], cwd=root, capture_output=True, check=True, env=git_env)
    subprocess.run(
        ["git", "commit", "-m", "init"], cwd=root, capture_output=True, check=True, env=git_env
    )

    return root


@pytest.fixture()
def wiki_root_with_origin(wiki_root_with_git: Path) -> Path:
    """Wiki root with one origin configured."""
    registry_path = wiki_root_with_git / "raw" / "_sources.yaml"

    registry = SourceRegistry(
        schema_version="0.1",
        origins={
            "origin-a1b2c3d4-e5f6-4789-a012-3456789abcde": Origin(
                source_type="live-api",
                system="test-system",
            )
        },
        sources=[],
    )
    yaml_content = serialize_registry(registry)
    registry_path.write_text(yaml_content, encoding="utf-8")

    git_env = os.environ.copy()
    git_env["GIT_AUTHOR_NAME"] = "test"
    git_env["GIT_AUTHOR_EMAIL"] = "test@test.com"
    git_env["GIT_COMMITTER_NAME"] = "test"
    git_env["GIT_COMMITTER_EMAIL"] = "test@test.com"
    subprocess.run(
        ["git", "add", "."], cwd=wiki_root_with_git, capture_output=True, check=True, env=git_env
    )
    subprocess.run(
        ["git", "commit", "-m", "add origin"],
        cwd=wiki_root_with_git,
        capture_output=True,
        check=True,
        env=git_env,
    )

    return wiki_root_with_git


@pytest.fixture()
def origin_id() -> str:
    return "origin-a1b2c3d4-e5f6-4789-a012-3456789abcde"


@pytest.fixture()
def source_file(tmp_path: Path) -> Path:
    """Create a test source file."""
    f = tmp_path / "test_source.yaml"
    f.write_text("key: value\n", encoding="utf-8")
    return f


@pytest.fixture()
def clean_scan() -> SecretScanResult:
    return SecretScanResult(clean=True, findings=[])


@pytest.fixture()
def fixed_clock() -> ClockProvider:
    return SystemClock()


@pytest.fixture()
def fixed_random() -> RandomProvider:
    return SystemRandom()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestApplyPlanRejected:
    def test_rejected_plan_raises(self, wiki_root_with_origin: Path) -> None:
        """A rejected plan cannot be applied."""
        plan = IngestionPlan(
            transaction_id="txn-20260701-120000-aabbccdd",
            starting_registry_hash="dummy",
            origin_id="origin-a1b2c3d4-e5f6-4789-a012-3456789abcde",
            origin_action="no-op/rejected",
            source_action=SourceAction(action="no-op/rejected"),
            rejected=True,
            rejection_reason="Secret scan failed",
        )
        with pytest.raises(TransactionError, match="Secret scan failed"):
            apply_plan(plan, wiki_root_with_origin)


class TestApplyPlanIdempotent:
    def test_already_applied_is_noop(self, wiki_root_with_origin: Path) -> None:
        """Re-applying the same transaction_id returns success without changes."""
        from mnemosyne.transaction_log import append_transaction

        # Record the transaction as already applied
        append_transaction(
            wiki_root_with_origin,
            transaction_id="txn-20260701-120000-aabbccdd",
            applied_at="2026-07-01T12:00:00+00:00",
            actions=["registry_updated"],
            registry_hash_before="abc123",
            registry_hash_after="def456",
        )

        plan = IngestionPlan(
            transaction_id="txn-20260701-120000-aabbccdd",
            starting_registry_hash="abc123",
            origin_id="origin-a1b2c3d4-e5f6-4789-a012-3456789abcde",
            origin_action="unchanged",
            source_action=SourceAction(action="append-observation", source_id="src-test"),
            resulting_registry_sha256="def456",
        )

        result = apply_plan(plan, wiki_root_with_origin)
        assert result.success is True
        assert result.actions_applied == []


class TestApplyPlanStaleRegistry:
    def test_stale_plan_rejected(self, wiki_root_with_origin: Path, origin_id: str) -> None:
        """Plan with a stale registry hash is rejected."""
        plan = IngestionPlan(
            transaction_id="txn-20260701-120000-aabbccdd",
            starting_registry_hash="stale-hash-that-does-not-match",
            origin_id=origin_id,
            origin_action="unchanged",
            source_action=SourceAction(action="append-observation"),
            proposed_registry_yaml="",
            resulting_registry_sha256="new-hash",
        )
        with pytest.raises(TransactionError, match="Stale plan"):
            apply_plan(plan, wiki_root_with_origin)


class TestApplyPlanCleanGit:
    def test_dirty_git_index_rejected(self, wiki_root_with_origin: Path, origin_id: str) -> None:
        """Transaction is rejected when Git index has staged changes."""
        # Stage a change to make Git dirty
        modified_content = 'schema_version: "0.1"\norigins: {}\nsources: []\n'
        (wiki_root_with_origin / "raw" / "_sources.yaml").write_text(
            modified_content, encoding="utf-8"
        )
        git_env = os.environ.copy()
        git_env["GIT_CONFIG_GLOBAL"] = "/dev/null"
        git_env["GIT_CONFIG_SYSTEM"] = "/dev/null"
        subprocess.run(
            ["git", "add", "."],
            cwd=wiki_root_with_origin,
            capture_output=True,
            check=True,
            env=git_env,
        )

        # Compute hash of what's now on disk (the modified content)
        modified_registry = load_registry(wiki_root_with_origin / "raw" / "_sources.yaml")
        plan = IngestionPlan(
            transaction_id="txn-20260701-120000-aabbccdd",
            starting_registry_hash=compute_registry_sha256(modified_registry),
            origin_id=origin_id,
            origin_action="unchanged",
            source_action=SourceAction(action="append-observation"),
            resulting_registry_sha256="new-hash",
            proposed_registry_yaml=modified_content,
        )

        with pytest.raises(TransactionError, match="staged changes"):
            apply_plan(plan, wiki_root_with_origin)


class TestApplyPlanAppendObservation:
    def test_append_observation_applies(self, wiki_root_with_origin: Path, origin_id: str) -> None:
        """Append-observation plan updates the registry and commits."""
        # Load current registry
        initial_registry = load_registry(wiki_root_with_origin / "raw" / "_sources.yaml")

        # Add a source to the registry
        source = SourceRecord(
            source_id="src-20260701-aaaa0001",
            origin_id=origin_id,
            path="raw/api/test.yaml",
            sha256="a" * 64,
            observations=[],
        )
        registry_with_source = SourceRegistry(
            schema_version=initial_registry.schema_version,
            origins=initial_registry.origins,
            sources=[source],
        )
        proposed_yaml = serialize_registry(registry_with_source)
        result_hash = compute_registry_sha256(registry_with_source)

        plan = IngestionPlan(
            transaction_id="txn-20260701-120000-aabbccdd",
            starting_registry_hash=compute_registry_sha256(initial_registry),
            origin_id=origin_id,
            origin_action="unchanged",
            source_action=SourceAction(
                action="append-observation", source_id="src-20260701-aaaa0001"
            ),
            source_id="src-20260701-aaaa0001",
            proposed_registry_yaml=proposed_yaml,
            resulting_registry_sha256=result_hash,
        )

        result = apply_plan(plan, wiki_root_with_origin)
        assert result.success is True
        assert result.registry_hash_after == result_hash
        assert "registry_updated" in result.actions_applied

        # Verify the registry was actually updated
        applied = load_registry(wiki_root_with_origin / "raw" / "_sources.yaml")
        assert len(applied.sources) == 1
        assert applied.sources[0].source_id == "src-20260701-aaaa0001"

        # Verify transaction was recorded
        assert is_transaction_applied(wiki_root_with_origin, "txn-20260701-120000-aabbccdd")

        # Verify Git commit was made
        git_result = subprocess.run(
            ["git", "log", "--oneline", "-1"],
            cwd=wiki_root_with_origin,
            capture_output=True,
            text=True,
        )
        assert "txn-20260701-120000-aabbccdd" in git_result.stdout


class TestApplyPlanRollback:
    def test_rollback_restores_registry(self, wiki_root_with_origin: Path, origin_id: str) -> None:
        """Failed transaction restores the original registry."""
        initial_registry = load_registry(wiki_root_with_origin / "raw" / "_sources.yaml")
        initial_hash = compute_registry_sha256(initial_registry)

        # Plan with invalid proposed YAML to trigger rollback
        plan = IngestionPlan(
            transaction_id="txn-20260701-120000-aabbccdd",
            starting_registry_hash=initial_hash,
            origin_id=origin_id,
            origin_action="unchanged",
            source_action=SourceAction(action="append-observation"),
            proposed_registry_yaml="not: [valid: yaml: {{",
            resulting_registry_sha256="fake-hash",
        )

        with pytest.raises(TransactionError):
            apply_plan(plan, wiki_root_with_origin)

        # Registry should be unchanged
        restored = load_registry(wiki_root_with_origin / "raw" / "_sources.yaml")
        assert compute_registry_sha256(restored) == initial_hash


class TestTransactionResult:
    def test_result_fields(self, wiki_root_with_origin: Path, origin_id: str) -> None:
        """TransactionResult has expected fields."""
        registry = load_registry(wiki_root_with_origin / "raw" / "_sources.yaml")
        start_hash = compute_registry_sha256(registry)

        result = TransactionResult(
            transaction_id="txn-20260701-120000-aabbccdd",
            success=True,
            registry_hash_before=start_hash,
            registry_hash_after="new-hash",
            actions_applied=["registry_updated"],
        )

        assert result.transaction_id == "txn-20260701-120000-aabbccdd"
        assert result.success is True
        assert result.registry_hash_before == start_hash
        assert result.registry_hash_after == "new-hash"
        assert result.actions_applied == ["registry_updated"]
        assert result.error is None
        assert result.raw_files_created == []


class TestPlanAndApply:
    def test_plan_and_apply_creates_source(
        self,
        wiki_root_with_origin: Path,
        source_file: Path,
        origin_id: str,
        clean_scan: SecretScanResult,
    ) -> None:
        """plan_and_apply ingests a new source file end-to-end."""
        result = plan_and_apply(
            source_path=source_file,
            wiki_root=wiki_root_with_origin,
            origin_id=origin_id,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )

        assert result.success is True
        assert result.raw_files_created

        # Verify registry has the new source
        registry = load_registry(wiki_root_with_origin / "raw" / "_sources.yaml")
        assert len(registry.sources) == 1
        assert registry.sources[0].origin_id == origin_id

        # Verify raw file exists
        raw_path = wiki_root_with_origin / registry.sources[0].path
        assert raw_path.exists()

        # Verify raw file content matches
        assert raw_path.read_bytes() == source_file.read_bytes()

        # Verify transaction recorded
        assert is_transaction_applied(wiki_root_with_origin, result.transaction_id)

    def test_plan_and_apply_deduplicates_same_content(
        self,
        wiki_root_with_origin: Path,
        source_file: Path,
        origin_id: str,
        clean_scan: SecretScanResult,
    ) -> None:
        """plan_and_apply appends observation for same origin + same SHA-256."""
        # First ingestion
        result1 = plan_and_apply(
            source_path=source_file,
            wiki_root=wiki_root_with_origin,
            origin_id=origin_id,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        assert result1.success is True

        # Second ingestion of same content → append observation
        result2 = plan_and_apply(
            source_path=source_file,
            wiki_root=wiki_root_with_origin,
            origin_id=origin_id,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        assert result2.success is True
        # Should not create a new raw file
        assert not result2.raw_files_created

        # Registry should have one source with two observations
        registry = load_registry(wiki_root_with_origin / "raw" / "_sources.yaml")
        assert len(registry.sources) == 1
        assert len(registry.sources[0].observations) == 2
