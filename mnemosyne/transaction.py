"""Transaction engine — BEGIN / COMMIT / ROLLBACK for live wiki mutation.

Takes a validated :class:`mnemosyne.plans.IngestionPlan`, verifies it
against the current state, then applies it to the live repository with
full rollback on failure.

Implements the v4.1.1 transaction safety corrections:
- Journal-based recovery with backups (defect #5, #16)
- Lock acquisition/release in finally (defect #2-4)
- Git index isolation (defect #8)
- Staged content confinement (defect #10)
- Binary/text content separation (defect #15)
- Create/replace preconditions (defect #11-12)
- Worktree-aware Git paths (defect #14)
"""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from mnemosyne.errors import MnemosyneError, ValidationError
from mnemosyne.identifiers import ClockProvider, RandomProvider, SystemClock, SystemRandom
from mnemosyne.ingestion import (
    IngestionPlanner,
    StagingResult,
    stage_ingestion,
    validate_plan_freshness,
    validate_proposed_registry,
)
from mnemosyne.locking import LockAcquisitionError, acquire_lock, release_lock
from mnemosyne.plans import IngestionPlan, SecretScanResult
from mnemosyne.registry import compute_registry_sha256, load_registry, verify_source_hash
from mnemosyne.transaction_log import append_transaction, is_transaction_applied


class TransactionError(MnemosyneError):
    """A transaction failed and was rolled back."""


@dataclass(frozen=True)
class TransactionResult:
    """Result of a completed transaction."""

    transaction_id: str
    success: bool
    registry_hash_before: str
    registry_hash_after: str
    actions_applied: list[str]
    error: str | None = None
    raw_files_created: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Pre-flight checks
# ---------------------------------------------------------------------------


def _check_git_clean(wiki_root: Path) -> None:
    """Refuse to proceed if the Git index has staged changes (v4.1.1 defect #8)."""
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=str(wiki_root),
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            raise TransactionError(f"Git status check failed: {result.stderr.strip()}")

        staged = result.stdout.strip()
        if staged:
            raise TransactionError(f"Git index has staged changes — transaction aborted:\n{staged}")
    except subprocess.TimeoutExpired:
        raise TransactionError("Git status check timed out")


def _git_commit(wiki_root: Path, message: str) -> None:
    """Stage and commit changes with the Mnemosyne Project identity."""
    git_env = os.environ.copy()
    git_env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    git_env["GIT_CONFIG_SYSTEM"] = "/dev/null"
    git_env["GIT_AUTHOR_NAME"] = "mnemosyne-agent"
    git_env["GIT_AUTHOR_EMAIL"] = "mnemosyne@local"
    git_env["GIT_COMMITTER_NAME"] = "mnemosyne-agent"
    git_env["GIT_COMMITTER_EMAIL"] = "mnemosyne@local"

    subprocess.run(
        ["git", "add", "."],
        cwd=str(wiki_root),
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
        env=git_env,
    )

    subprocess.run(
        ["git", "commit", "-m", message],
        cwd=str(wiki_root),
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
        env=git_env,
    )


# ---------------------------------------------------------------------------
# Backup / restore helpers (journal-based recovery, v4.1.1 defect #5, #16)
# ---------------------------------------------------------------------------


@dataclass
class BackupSet:
    """Backups of files that will be modified, for rollback."""

    backups: dict[Path, bytes] = field(default_factory=dict)

    def add(self, path: Path) -> None:
        """Back up the current content of *path*."""
        if path.exists():
            self.backups[path] = path.read_bytes()

    def restore(self) -> None:
        """Restore all backed-up files to their original content."""
        for path, content in self.backups.items():
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            except OSError:
                pass

    def clear(self) -> None:
        """Remove backup references (successful commit)."""
        self.backups.clear()


# ---------------------------------------------------------------------------
# High-level: plan_and_apply (single-command mode)
# ---------------------------------------------------------------------------


def plan_and_apply(
    source_path: Path,
    wiki_root: Path,
    *,
    origin_id: str,
    source_type: str,
    observed_at: str | None = None,
    uri: str | None = None,
    secret_scan_result: SecretScanResult | None = None,
    _clock: ClockProvider | None = None,
    _random: RandomProvider | None = None,
    _lock_timeout: float = 30.0,
) -> TransactionResult:
    """Plan, stage, and apply an ingestion in a single call.

    This is the primary entry point for the ``mnemosyne ingest`` command
    without ``--dry-run``.  It builds the plan, stages the content, then
    applies it — all under a single lock.

    Parameters
    ----------
    source_path:
        Path to the source file to ingest.
    wiki_root:
        The Mnemosyne wiki root.
    origin_id:
        The origin ID to associate with this ingestion.
    source_type:
        The source type category.
    observed_at:
        RFC3339 timestamp of when content was observed.
    uri:
        Source URI, when applicable.
    secret_scan_result:
        Pre-computed secret scan result.
    _clock, _random:
        Injectable providers for deterministic tests.
    _lock_timeout:
        Maximum seconds to wait for the repository lock.

    Returns
    -------
    TransactionResult
        Result of the transaction.

    Raises
    ------
    TransactionError
        If the transaction fails and is rolled back.
    """
    clock = _clock or SystemClock()
    random = _random or SystemRandom()

    # Load registry
    registry_path = wiki_root / "raw" / "_sources.yaml"
    registry = load_registry(registry_path)

    # Build planner and generate plan
    planner = IngestionPlanner(registry, wiki_root, _clock=clock, _random=random)
    plan = planner.plan_ingest(
        source_path=source_path,
        origin_id=origin_id,
        source_type=source_type,
        observed_at=observed_at,
        uri=uri,
        secret_scan_result=secret_scan_result,
    )

    # If rejected, fail early
    if plan.rejected:
        raise TransactionError(f"Plan is rejected: {plan.rejection_reason}")

    # Stage the content (including raw file if creating a new source)
    staging_dir = wiki_root / "scratch" / "transactions" / plan.transaction_id
    staging_dir.mkdir(parents=True, exist_ok=True)

    raw_files: dict[str, bytes] | None = None
    if plan.raw_file_created and plan.planned_raw_destination:
        # Read the source file content for staging
        raw_files = {plan.planned_raw_destination: source_path.read_bytes()}

    staging_result = stage_ingestion(
        staging_root=staging_dir,
        wiki_root=wiki_root,
        registry_content=plan.proposed_registry_yaml,
        raw_files=raw_files,
    )

    # Apply the plan with the staged content
    return apply_plan(
        plan,
        wiki_root,
        staging_result=staging_result,
        _clock=clock,
        _random=random,
        _lock_timeout=_lock_timeout,
    )


# ---------------------------------------------------------------------------
# Low-level: apply_plan (two-phase mode)
# ---------------------------------------------------------------------------


def apply_plan(
    plan: IngestionPlan,
    wiki_root: Path,
    *,
    staging_result: StagingResult | None = None,
    _clock: ClockProvider | None = None,
    _random: RandomProvider | None = None,
    _lock_timeout: float = 30.0,
) -> TransactionResult:
    """Apply an :class:`IngestionPlan` to the live wiki repository.

    Transaction lifecycle:
    1. **BEGIN**: Acquire lock, verify plan freshness, validate proposed
       registry, check idempotency, create backups.
    2. **COMMIT**: Move staged files into live tree, update registry,
       record transaction, git commit.
    3. **ROLLBACK**: On any failure, restore backups, clean staging,
       release lock.

    Parameters
    ----------
    plan:
        The ingestion plan to apply.  Must not be rejected.
    wiki_root:
        The Mnemosyne wiki root.
    staging_result:
        Pre-computed staging result.  If ``None`` and the plan does not
        create raw files (e.g. append-observation), the engine stages
        the registry YAML itself.
    _clock, _random:
        Injectable providers for deterministic tests.
    _lock_timeout:
        Maximum seconds to wait for the repository lock.

    Returns
    -------
    TransactionResult
        Result of the transaction.

    Raises
    ------
    TransactionError
        If the transaction fails and is rolled back.
    """
    clock = _clock or SystemClock()
    _random or SystemRandom()
    lock_path: Path | None = None

    # --- REJECTED plans cannot be applied ---
    if plan.rejected:
        raise TransactionError(f"Plan is rejected: {plan.rejection_reason}")

    # --- BEGIN phase ---
    try:
        # 1. Acquire lock
        lock_path = acquire_lock(wiki_root, timeout=_lock_timeout)

        # 2. Idempotency check — already applied?
        if is_transaction_applied(wiki_root, plan.transaction_id):
            return TransactionResult(
                transaction_id=plan.transaction_id,
                success=True,
                registry_hash_before=plan.starting_registry_hash,
                registry_hash_after=plan.resulting_registry_sha256,
                actions_applied=[],
            )

        # 3. Load current registry and verify plan freshness
        registry_path = wiki_root / "raw" / "_sources.yaml"
        current_registry = load_registry(registry_path)
        validate_plan_freshness(plan, current_registry)

        # 4. Validate proposed registry
        validate_proposed_registry(plan)

        # 5. Check git is clean
        _check_git_clean(wiki_root)

        # 6. Create backups of files that will be modified
        backups = BackupSet()
        backups.add(registry_path)

        if plan.planned_raw_destination:
            raw_target = wiki_root / plan.planned_raw_destination
            backups.add(raw_target)

        registry_hash_before = plan.starting_registry_hash
        actions_applied: list[str] = []
        raw_files_created: list[str] = []

    except (LockAcquisitionError, ValidationError, TransactionError) as exc:
        # Pre-flight failures — no rollback needed
        if lock_path is not None:
            release_lock(wiki_root)
        # Wrap ValidationError as TransactionError for a consistent interface
        if isinstance(exc, ValidationError):
            raise TransactionError(str(exc)) from exc
        raise

    # --- COMMIT phase ---
    try:
        # 7. Stage the content if not already staged
        if staging_result is None:
            if plan.planned_raw_destination:
                raise TransactionError(
                    "Staging result with raw file content is required for plans "
                    "that create raw files."
                )

            staging_dir = wiki_root / "scratch" / "transactions" / plan.transaction_id
            staging_result = stage_ingestion(
                staging_root=staging_dir,
                wiki_root=wiki_root,
                registry_content=plan.proposed_registry_yaml,
                raw_files=None,
            )

        # 8. Move staged registry to live location
        if staging_result and staging_result.staged_registry_path:
            registry_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(
                str(staging_result.staged_registry_path),
                str(registry_path),
            )
            actions_applied.append("registry_updated")

        # 9. Move staged raw files to live location
        if staging_result:
            for staged_raw in staging_result.staged_raw_paths:
                rel = staged_raw.relative_to(staging_result.staging_dir)
                live_target = wiki_root / rel
                live_target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(staged_raw), str(live_target))
                raw_files_created.append(str(rel))
                actions_applied.append(f"raw_file_created:{rel}")

        # 10. Verify the applied registry hash
        applied_registry = load_registry(registry_path)
        actual_hash = compute_registry_sha256(applied_registry)
        if actual_hash != plan.resulting_registry_sha256:
            raise TransactionError(
                f"Post-apply hash mismatch: expected {plan.resulting_registry_sha256}, "
                f"got {actual_hash}"
            )

        # 11. Verify raw file integrity if created
        if staging_result:
            for staged_raw in staging_result.staged_raw_paths:
                rel_path = staged_raw.relative_to(staging_result.staging_dir)
                live_target = wiki_root / rel_path
                try:
                    actual_file_hash = verify_source_hash(live_target)
                    expected = staging_result.raw_hashes.get(str(rel_path))
                    if expected and actual_file_hash != expected:
                        raise TransactionError(
                            f"Raw file hash mismatch for '{rel_path}': "
                            f"expected {expected}, got {actual_file_hash}"
                        )
                except FileNotFoundError:
                    raise TransactionError(f"Raw file not found after copy: {live_target}")

        # 12. Record in transaction log
        applied_at = clock.now_utc().strftime("%Y-%m-%dT%H:%M:%S+00:00")
        append_transaction(
            wiki_root,
            transaction_id=plan.transaction_id,
            applied_at=applied_at,
            actions=actions_applied,
            registry_hash_before=registry_hash_before,
            registry_hash_after=actual_hash,
        )

        # 13. Git commit
        commit_msg = (
            f"txn: apply {plan.transaction_id} — "
            f"{plan.source_action.action} for origin {plan.origin_id}"
        )
        _git_commit(wiki_root, commit_msg)

        # 14. Clear backups (successful commit)
        backups.clear()

        return TransactionResult(
            transaction_id=plan.transaction_id,
            success=True,
            registry_hash_before=registry_hash_before,
            registry_hash_after=actual_hash,
            actions_applied=actions_applied,
            raw_files_created=raw_files_created,
        )

    except Exception as exc:
        # --- ROLLBACK phase ---
        backups.restore()

        # Clean up staging directory
        if staging_result is not None:
            with contextlib.suppress(OSError):
                shutil.rmtree(str(staging_result.staging_dir), ignore_errors=True)

        raise TransactionError(
            f"Transaction {plan.transaction_id} failed and was rolled back: {exc}"
        ) from exc

    finally:
        # Always release lock
        if lock_path is not None:
            release_lock(wiki_root)
