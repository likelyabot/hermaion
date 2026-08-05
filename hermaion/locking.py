"""Repository-level locking adapter for transaction safety.

Provides file-based locking that prevents concurrent transactions
from corrupting the wiki repository.  Implements the v4.1.1 locking
corrections (defects #1-5):

- Lock acquisition returns a handle that must be retained
- Handle is released explicitly in ``finally`` blocks
- Timeout prevents indefinite blocking
- Lock path is inside ``.hermaion/`` to avoid polluting the tree
- Dead lock detection: stale locks older than *stale_threshold* are
  treated as abandoned and overwritten
- Runtime directory resolution: .hermaion > .mnemosyne (deprecated),
  with hard conflict error when both exist
"""

from __future__ import annotations

import os
import time
import warnings
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path

from hermaion.errors import MnemosyneError


class LockAcquisitionError(MnemosyneError):
    """Raised when the repository lock cannot be acquired."""


class StaleLockDetectedError(LockAcquisitionError):
    """Raised when a stale lock file is detected and forcibly removed."""


class RuntimeDirectoryConflictError(LockAcquisitionError):
    """Raised when both .hermaion/ and .mnemosyne/ directories exist."""


# Default stale lock threshold: 1 hour
_DEFAULT_STALE_THRESHOLD = 3600.0

# Runtime directory names (primary then legacy)
_PRIMARY_RUNTIME_DIR = ".hermaion"
_LEGACY_RUNTIME_DIR = ".mnemosyne"


def _resolve_runtime_dir(wiki_root: Path) -> Path:
    """Resolve the runtime directory for *wiki_root*.

    Resolution precedence:
    1. ``.hermaion/`` — primary directory.
    2. ``.mnemosyne/`` — legacy directory (deprecated, emits warning).

    If **both** exist, raises ``RuntimeDirectoryConflictError``.
    """
    primary = wiki_root / _PRIMARY_RUNTIME_DIR
    legacy = wiki_root / _LEGACY_RUNTIME_DIR

    primary_exists = primary.exists()
    legacy_exists = legacy.exists()

    if primary_exists and legacy_exists:
        raise RuntimeDirectoryConflictError(
            f"Both runtime directories exist in {wiki_root}: "
            f".hermaion/ and .mnemosyne/. This is a hard conflict. "
            "Merge or remove .mnemosyne/ before continuing."
        )

    if primary_exists:
        return primary

    if legacy_exists:
        warnings.warn(
            "Using legacy runtime directory .mnemosyne/. "
            "Run 'hermaion doctor' to migrate to .hermaion/.",
            DeprecationWarning,
            stacklevel=3,
        )
        return legacy

    # Neither exists — create primary
    primary.mkdir(parents=True, exist_ok=True)
    return primary


def _lock_path(wiki_root: Path) -> Path:
    """Return the lock file path for *wiki_root*."""
    lock_dir = _resolve_runtime_dir(wiki_root)
    return lock_dir / "transaction.lock"


def acquire_lock(
    wiki_root: Path,
    *,
    timeout: float = 30.0,
    stale_threshold: float = _DEFAULT_STALE_THRESHOLD,
    poll_interval: float = 0.5,
) -> Path:
    """Acquire an exclusive repository lock.

    Parameters
    ----------
    wiki_root:
        The Hermaion wiki root directory.
    timeout:
        Maximum seconds to wait before giving up.
    stale_threshold:
        Seconds after which a lock is considered stale and forcibly
        removed.  Default 1 hour.
    poll_interval:
        Seconds between acquisition attempts.

    Returns
    -------
    Path
        The path to the lock file.  The caller is responsible for
        calling :func:`release_lock` when the transaction completes.

    Raises
    ------
    LockAcquisitionError
        If the lock cannot be acquired within *timeout* seconds.
    StaleLockDetectedError
        If a stale lock is detected and forcibly removed.
    RuntimeDirectoryConflictError
        If both .hermaion/ and .mnemosyne/ directories exist.
    """
    lock = _lock_path(wiki_root)
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        try:
            # Attempt exclusive creation - fails if lock exists
            fd = os.open(str(lock), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            with os.fdopen(fd, "w") as f:
                f.write(f"{os.getpid()}\n{datetime.now(UTC).isoformat()}\n")
            return lock

        except FileExistsError:
            # Lock exists - check if it's stale
            if _is_stale(lock, stale_threshold):
                _unlink_stale_lock(lock)
                raise StaleLockDetectedError(
                    f"Removed stale lock file: {lock} (repository may have been "
                    "interrupted during a previous transaction). "
                    "Retry the operation to re-acquire the lock.",
                )

            # Lock is active - wait and retry
            time.sleep(poll_interval)

    raise LockAcquisitionError(
        f"Could not acquire repository lock within {timeout:.0f}s: {lock}",
    )


def release_lock(wiki_root: Path) -> None:
    """Release the repository lock.

    Should be called in a ``finally`` block after the transaction
    completes (success or failure).

    Parameters
    ----------
    wiki_root:
        The Hermaion wiki root directory.
    """
    lock = _lock_path(wiki_root)
    with suppress(FileNotFoundError):
        os.unlink(str(lock))


@contextmanager
def locked(wiki_root: Path, **kwargs: float) -> Iterator[None]:
    """Context manager that acquires and releases the repository lock.

    Parameters
    ----------
    wiki_root:
        The Hermaion wiki root directory.
    **kwargs:
        Passed through to :func:`acquire_lock`.
    """
    acquire_lock(wiki_root, **kwargs)
    try:
        yield
    finally:
        release_lock(wiki_root)


def is_locked(wiki_root: Path, *, stale_threshold: float = _DEFAULT_STALE_THRESHOLD) -> bool:
    """Check whether the repository is currently locked.

    Returns ``False`` if the lock is stale (older than *stale_threshold*).
    """
    lock = _lock_path(wiki_root)
    if not lock.exists():
        return False
    return not _is_stale(lock, stale_threshold)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _is_stale(lock_path: Path, threshold: float) -> bool:
    """Return True if the lock file is older than *threshold* seconds."""
    try:
        age = time.time() - lock_path.stat().st_mtime
        return age > threshold
    except (FileNotFoundError, OSError):
        # Can't stat - treat as not stale (safer)
        return False


def _unlink_stale_lock(lock_path: Path) -> None:
    """Remove a stale lock file silently."""
    with suppress(FileNotFoundError):
        os.unlink(str(lock_path))
