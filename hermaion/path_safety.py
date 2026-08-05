"""Repository-relative path validation and symlink-escape detection.

Shared by knowledge ``related`` paths, project ``related`` paths, and
source-registry ``path`` values.  Centralises the rules so every
consumer gets the same security guarantees.
"""

from __future__ import annotations

import re
from pathlib import Path

# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

# Windows absolute: C:\... or D:/...
_WINDOWS_ABSOLUTE_RE = re.compile(r"^[A-Za-z]:[\\/]", re.ASCII)

# UNC: \\server\share
_UNC_RE = re.compile(r"^\\\\[^\\]+\\[^\\]+", re.ASCII)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


class PathSafetyError(ValueError):
    """Raised when a repository-relative path fails safety validation."""


def validate_repo_relative_path(
    candidate: str,
    *,
    root: Path,
    required_prefix: str | None = None,
    allow_symlinks: bool = False,
    label: str = "path",
) -> Path:
    """Validate that *candidate* is a safe repository-relative path.

    Parameters
    ----------
    candidate:
        The path string to validate (e.g. ``"knowledge/services/page.md"``).
    root:
        The resolved Mnemosyne root directory.
    required_prefix:
        If given, the resolved path must start with this prefix relative to
        *root* (e.g. ``"raw"`` for source files).  Checked as a directory
        component, not a string prefix.
    allow_symlinks:
        If ``False`` (default), **any** symlink in the path chain causes a
        rejection.  Set ``True`` only for ``related`` paths where the
        resolved target must still stay inside *root*.
    label:
        Human-readable label used in error messages.

    Returns
    -------
    The resolved ``Path`` of the target (absolute).

    Raises
    ------
    PathSafetyError
        If any safety rule is violated.
    """
    # --- Static string checks ------------------------------------------------
    _validate_static(candidate, label=label)

    # --- Construct path relative to root -------------------------------------
    rel_path = Path(candidate)
    abs_path = root / rel_path

    # --- Symlink checks on every component -----------------------------------
    if allow_symlinks:
        _check_intermediate_symlinks(abs_path, root, label=label)
    else:
        _check_all_symlinks(abs_path, label=label)

    # --- Resolve and containment check ---------------------------------------
    root_resolved = root.resolve()
    resolved = abs_path.resolve(strict=False)
    if not resolved.is_relative_to(root_resolved):
        raise PathSafetyError(
            f"{label} resolves outside repository root: '{candidate}' -> '{resolved}'"
        )

    # --- Prefix constraint (e.g. raw/) --------------------------------------
    if required_prefix is not None:
        if not resolved.is_relative_to(root_resolved / required_prefix):
            raise PathSafetyError(
                f"{label} must resolve inside '{required_prefix}/', "
                f"got '{candidate}' resolving to '{resolved}'"
            )

    return resolved


def _validate_static(candidate: str, *, label: str = "path") -> None:
    """Static string-level safety checks (no filesystem access)."""
    # Empty path
    if not candidate or not candidate.strip():
        raise PathSafetyError(f"{label} must not be empty")

    # Backslashes (non-portable / Windows-style)
    if "\\" in candidate:
        raise PathSafetyError(
            f"{label} must not contain backslashes (Windows-style path): '{candidate}'"
        )

    # Absolute POSIX paths
    if candidate.startswith("/"):
        raise PathSafetyError(f"{label} must not be absolute: '{candidate}'")

    # Windows drive paths (C:\...)
    if _WINDOWS_ABSOLUTE_RE.match(candidate):
        raise PathSafetyError(f"{label} must not be a Windows absolute path: '{candidate}'")

    # UNC paths (\\server\share)
    if _UNC_RE.match(candidate):
        raise PathSafetyError(f"{label} must not be a UNC path: '{candidate}'")

    # Split into components (forward slash)
    parts = candidate.split("/")

    # Leading ./
    if parts[0] == ".":
        raise PathSafetyError(f"{label} must not start with './': '{candidate}'")

    # . or .. segments
    for part in parts:
        if part == "..":
            raise PathSafetyError(f"{label} must not contain '..' traversal: '{candidate}'")
        if part == ".":
            raise PathSafetyError(f"{label} must not contain '.' segments: '{candidate}'")

    # Empty segments (double slashes)
    for part in parts:
        if part == "":
            raise PathSafetyError(f"{label} contains empty segments (double slash): '{candidate}'")


def _check_all_symlinks(abs_path: Path, *, label: str = "path") -> None:
    """Reject **any** symlink in the full path chain."""
    # Check every ancestor directory component up to the file itself
    check_path = abs_path
    while True:
        try:
            if check_path.is_symlink():
                raise PathSafetyError(
                    f"{label} contains a symlink: '{check_path}' -> '{check_path.resolve()}'"
                )
        except OSError:
            # Path doesn't exist yet — that's OK, we just can't check it.
            pass
        parent = check_path.parent
        if parent == check_path:
            # Reached filesystem root
            break
        check_path = parent


def _check_intermediate_symlinks(abs_path: Path, root: Path, *, label: str = "path") -> None:
    """Check that no symlink in the path chain escapes the repository root.

    Unlike ``_check_all_symlinks``, this allows symlinks *inside* the repo
    but rejects any that resolve outside *root*.
    """
    root_resolved = root.resolve()
    # Walk every component from root to the target
    rel = abs_path.relative_to(root)
    current = root
    for part in rel.parts:
        current = current / part
        try:
            if current.is_symlink():
                target = current.resolve()
                if not target.is_relative_to(root_resolved):
                    raise PathSafetyError(
                        f"{label} contains a symlink that escapes the repository: "
                        f"'{current}' -> '{target}'"
                    )
        except OSError:
            # Doesn't exist — can't be a symlink
            pass
