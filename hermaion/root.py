"""Hermaion root discovery and marker validation."""

from __future__ import annotations

import os
import subprocess
import warnings
from pathlib import Path

from hermaion.errors import RootDiscoveryError

# Required markers that identify a valid Hermaion instance.
REQUIRED_MARKERS: list[str] = [
    "config.yaml",
    "platform/VERSION",
    "platform/templates/",
    "knowledge/",
    "projects/",
    "raw/_sources.yaml",
]


def _check_markers(root: Path) -> list[Path]:
    """Return the list of missing markers for *root*."""
    missing: list[Path] = []
    for marker in REQUIRED_MARKERS:
        candidate = root / marker
        if marker.endswith("/"):
            # Directory marker
            if not candidate.is_dir():
                missing.append(candidate)
        else:
            if not candidate.exists():
                missing.append(candidate)
    return missing


def _git_toplevel(cwd: Path | None = None) -> Path | None:
    """Return the Git toplevel for *cwd*, or ``None``."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=cwd,
        )
        if result.returncode == 0:
            return Path(result.stdout.strip())
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass
    return None


def discover_root(explicit_root: Path | None = None) -> Path:
    """Discover a valid Hermaion wiki root.

    Resolution precedence:
    1. Explicit ``--root`` argument.
    2. ``HERMAION_ROOT`` environment variable.
    3. ``MNEMOSYNE_ROOT`` environment variable (deprecated, emits warning).
    4. Git ``--show-toplevel``.
    5. Fail with a clear error.

    A candidate is valid only when all required markers are present.
    An explicit candidate that fails validation does **not** fall back.
    """
    candidates: list[tuple[Path, bool]] = []

    # 1. Explicit root
    if explicit_root is not None:
        candidates.append((explicit_root.resolve(), True))

    # 2. HERMAION_ROOT
    env_root = os.environ.get("HERMAION_ROOT")
    if env_root:
        resolved = Path(env_root).resolve()
        if not candidates or candidates[0][0] != resolved:
            candidates.append((resolved, True))
    else:
        # 3. MNEMOSYNE_ROOT (deprecated)
        legacy_root = os.environ.get("MNEMOSYNE_ROOT")
        if legacy_root:
            warnings.warn(
                "MNEMOSYNE_ROOT is deprecated; use HERMAION_ROOT instead.",
                DeprecationWarning,
                stacklevel=2,
            )
            resolved = Path(legacy_root).resolve()
            if not candidates or candidates[0][0] != resolved:
                candidates.append((resolved, True))

    # 4. Git toplevel
    git_root = _git_toplevel()
    if git_root is not None:
        if not candidates or candidates[-1][0] != git_root:
            candidates.append((git_root, False))

    if not candidates:
        raise RootDiscoveryError(
            "Cannot discover Hermaion root: no explicit root, "
            "HERMAION_ROOT not set, and no Git repository found in ancestors."
        )

    # Try candidates in order
    last_error: RootDiscoveryError | None = None
    for candidate, is_explicit in candidates:
        missing = _check_markers(candidate)
        if not missing:
            return candidate

        error = RootDiscoveryError(
            f"Candidate root {candidate} is not a valid Hermaion wiki "
            f"(missing: {', '.join(str(p.name) for p in missing)})",
            missing_markers=missing,
        )

        if is_explicit:
            raise error
        last_error = error

    raise last_error  # type: ignore[misc]


def validate_root(root: Path) -> list[Path]:
    """Validate that *root* contains all required markers.

    Returns the list of missing markers (empty if valid).
    """
    return _check_markers(root.resolve())
