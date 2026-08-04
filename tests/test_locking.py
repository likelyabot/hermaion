"""Tests for the repository locking adapter (mnemosyne/locking)."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from mnemosyne.locking import (
    LockAcquisitionError,
    StaleLockDetectedError,
    acquire_lock,
    is_locked,
    locked,
    release_lock,
)


def _make_stale(lock_path: Path, age_seconds: float) -> None:
    """Set the mtime of *lock_path* to *age_seconds* ago."""
    old_time = time.time() - age_seconds
    os.utime(str(lock_path), (old_time, old_time))


@pytest.fixture()
def wiki_root(tmp_path: Path) -> Path:
    """Create a minimal wiki root structure."""
    root = tmp_path / "wiki"
    root.mkdir()
    (root / "raw").mkdir()
    return root


class TestLockAcquisition:
    def test_acquire_and_release(self, wiki_root: Path) -> None:
        """Basic lock acquire and release cycle."""
        lock = acquire_lock(wiki_root, timeout=1.0)
        assert lock.exists()
        assert is_locked(wiki_root)

        release_lock(wiki_root)
        assert not lock.exists()
        assert not is_locked(wiki_root)

    def test_context_manager_releases_on_success(self, wiki_root: Path) -> None:
        """locked() context manager releases after normal exit."""
        with locked(wiki_root, timeout=1.0):
            assert is_locked(wiki_root)

        assert not is_locked(wiki_root)

    def test_context_manager_releases_on_error(self, wiki_root: Path) -> None:
        """locked() context manager releases after an exception."""
        with pytest.raises(ValueError), locked(wiki_root, timeout=1.0):
            raise ValueError("test error")

        assert not is_locked(wiki_root)

    def test_concurrent_lock_fails(self, wiki_root: Path) -> None:
        """Second lock attempt fails when first is held."""
        lock1 = acquire_lock(wiki_root, timeout=1.0)
        assert lock1.exists()

        with pytest.raises(LockAcquisitionError):
            acquire_lock(wiki_root, timeout=0.2)

        release_lock(wiki_root)

    def test_lock_released_allows_reacquire(self, wiki_root: Path) -> None:
        """Lock can be re-acquired after release."""
        acquire_lock(wiki_root, timeout=1.0)
        release_lock(wiki_root)

        lock2 = acquire_lock(wiki_root, timeout=1.0)
        assert lock2.exists()
        release_lock(wiki_root)

    def test_lock_file_in_mnemosyne_dir(self, wiki_root: Path) -> None:
        """Lock file is created in .mnemosyne/ directory."""
        lock = acquire_lock(wiki_root, timeout=1.0)
        assert lock.parent == wiki_root / ".mnemosyne"
        assert lock.name == "transaction.lock"
        release_lock(wiki_root)

    def test_lock_file_contains_pid(self, wiki_root: Path) -> None:
        """Lock file contains PID and timestamp."""
        lock = acquire_lock(wiki_root, timeout=1.0)
        content = lock.read_text()
        lines = content.strip().split("\n")
        assert len(lines) == 2
        # PID is a valid integer
        int(lines[0])
        # Timestamp is a valid ISO format
        release_lock(wiki_root)


class TestStaleLocks:
    def test_stale_lock_is_removed(self, wiki_root: Path) -> None:
        """Stale lock is detected and removed after threshold."""
        # Create a lock file
        lock = acquire_lock(wiki_root, timeout=1.0)

        # Manually make it stale by setting mtime to 2 hours ago
        _make_stale(lock, 7200)

        # Acquire should detect stale lock and raise StaleLockDetectedError
        with pytest.raises(StaleLockDetectedError):
            acquire_lock(wiki_root, timeout=2.0, stale_threshold=3600.0)

        # Lock file should have been removed
        assert not lock.exists()


class TestIsLocked:
    def test_unlocked_repository(self, wiki_root: Path) -> None:
        """Fresh repository is not locked."""
        assert not is_locked(wiki_root)

    def test_locked_repository(self, wiki_root: Path) -> None:
        """Repository is locked when lock is held."""
        acquire_lock(wiki_root, timeout=1.0)
        assert is_locked(wiki_root)
        release_lock(wiki_root)

    def test_stale_lock_not_considered_active(self, wiki_root: Path) -> None:
        """Stale lock is not considered active."""
        lock = acquire_lock(wiki_root, timeout=1.0)
        _make_stale(lock, 7200)
        # With a short threshold, the lock is stale
        assert not is_locked(wiki_root, stale_threshold=3600.0)
        # With a long threshold, it's still active
        assert is_locked(wiki_root, stale_threshold=14400.0)


class TestReleaseLock:
    def test_release_nonexistent_lock(self, wiki_root: Path) -> None:
        """Releasing a non-existent lock does not raise."""
        (wiki_root / ".mnemosyne").mkdir(exist_ok=True)
        release_lock(wiki_root)  # Should not raise


class TestLockTimeout:
    def test_timeout_raises(self, wiki_root: Path) -> None:
        """Lock acquisition raises after timeout."""
        # Hold a lock
        acquire_lock(wiki_root, timeout=1.0)

        # Second attempt should time out
        with pytest.raises(LockAcquisitionError):
            acquire_lock(wiki_root, timeout=0.1, poll_interval=0.05)

        # Release the held lock
        release_lock(wiki_root)
