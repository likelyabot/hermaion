"""Portable raw destination planning for immutable source files.

Deterministic, collision-resistant raw-path generation that stays
within ``raw/`` subdirectories and rejects traversal, symlink escapes,
and platform-invalid names.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from mnemosyne.errors import ValidationError
from mnemosyne.identifiers import RandomProvider, SystemClock, SystemRandom
from mnemosyne.path_safety import _validate_static

# ---------------------------------------------------------------------------
# Allowed raw categories
# ---------------------------------------------------------------------------

ALLOWED_RAW_CATEGORIES: frozenset[str] = frozenset(["api", "documents", "local", "ops", "web"])

# Source type to category mapping (from the spec)
SOURCE_TYPE_TO_CATEGORY: dict[str, str] = {
    "live-api": "api",
    "api-response": "api",
    "api-snapshot": "api",
    "web-capture": "web",
    "web-page": "web",
    "web-response": "web",
    "document": "documents",
    "document-capture": "documents",
    "local-file": "local",
    "local-snapshot": "local",
    "local-config": "local",
    "ops-export": "ops",
    "ops-snapshot": "ops",
    "ops-log": "ops",
    "ops-record": "ops",
}

# Windows reserved names (case-insensitive)
_WINDOWS_RESERVED: frozenset[str] = frozenset(
    [
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "COM1",
        "COM2",
        "COM3",
        "COM4",
        "COM5",
        "COM6",
        "COM7",
        "COM8",
        "COM9",
        "LPT1",
        "LPT2",
        "LPT3",
        "LPT4",
        "LPT5",
        "LPT6",
        "LPT7",
        "LPT8",
        "LPT9",
    ]
)

# Characters invalid in filenames (cross-platform)
_INVALID_FILENAME_RE = re.compile(r'[<>:"/\\|?*]')


# ---------------------------------------------------------------------------
# Clock provider for deterministic paths (injectable)
# ---------------------------------------------------------------------------


class PathClockProvider(Protocol):
    """Protocol for injecting the current UTC time for path generation."""

    def now_utc(self) -> datetime: ...


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _validate_filename_component(component: str, *, label: str = "filename component") -> None:
    """Validate a single filename component for portability and safety."""
    if not component:
        raise ValidationError(f"{label} must not be empty", code="EMPTY_FILENAME")

    # Check for invalid characters
    if _INVALID_FILENAME_RE.search(component):
        raise ValidationError(
            f"{label} contains invalid characters: '{component}'",
            code="INVALID_FILENAME_CHARS",
        )

    # Check Windows reserved names
    if component.upper() in _WINDOWS_RESERVED:
        raise ValidationError(
            f"{label} is a Windows-reserved name: '{component}'",
            code="WINDOWS_RESERVED_NAME",
        )

    # Check length (NTFS max 255, be conservative)
    if len(component) > 200:
        raise ValidationError(
            f"{label} exceeds maximum length (200 chars): '{component[:50]}...'",
            code="FILENAME_TOO_LONG",
        )


# ---------------------------------------------------------------------------
# Category resolution
# ---------------------------------------------------------------------------


def resolve_category(source_type: str) -> str:
    """Map a source type to an allowed raw category.

    Raises ``ValidationError`` for unknown source types.
    """
    category = SOURCE_TYPE_TO_CATEGORY.get(source_type)
    if category is None:
        # Accept any type that maps to a known category directly
        if source_type in ALLOWED_RAW_CATEGORIES:
            category = source_type
        else:
            raise ValidationError(
                f"Unknown source type '{source_type}' — cannot determine raw category. "
                f"Known types: {sorted(SOURCE_TYPE_TO_CATEGORY.keys())}",
                code="UNKNOWN_SOURCE_TYPE",
            )
    return category


# ---------------------------------------------------------------------------
# Path planning
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RawPathPlan:
    """Immutable plan for a raw file destination."""

    repo_relative_path: str  # e.g. "raw/api/2026-07-24T120000-abc12345-models.json"
    category: str
    safe: bool = True


def plan_raw_destination(
    source_type: str,
    *,
    origin_id: str,
    original_filename: str | None = None,
    extension: str | None = None,
    _clock: PathClockProvider | None = None,
    _random: RandomProvider | None = None,
    existing_raw_files: set[str] | None = None,
    existing_registry_paths: set[str] | None = None,
    max_attempts: int = 100,
) -> RawPathPlan:
    """Plan a safe, deterministic raw destination path.

    Parameters
    ----------
    source_type:
        The source type (e.g. ``"live-api"``, ``"web-capture"``).
    origin_id:
        The origin ID for collision detection (not used in filename
        but available for logging).
    original_filename:
        The original filename, used to derive a safe extension.
    extension:
        Explicit file extension (with or without dot).  Overrides
        *original_filename*.
    _clock:
        Injected clock for deterministic testing.
    _random:
        Injected random provider for deterministic testing.
        Defaults to :class:`SystemRandom` (CSPRNG) for production.
    existing_raw_files:
        Set of existing repo-relative paths to avoid collisions.
    existing_registry_paths:
        Set of existing registry source paths to check for collisions.
    max_attempts:
        Maximum collision retry attempts.

    Returns
    -------
    RawPathPlan
        An immutable plan containing the proposed repository-relative
        path under ``raw/``.

    Raises
    ------
    ValidationError
        If the source type is unknown, the path would be invalid,
        or a unique path cannot be generated within *max_attempts*.
    """
    category = resolve_category(source_type)

    # Determine extension
    safe_ext = ""
    if extension:
        safe_ext = _safe_extension(extension)
    elif original_filename:
        # Extract extension from original filename
        dot_pos = original_filename.rfind(".")
        if dot_pos >= 0:
            safe_ext = _safe_extension(original_filename[dot_pos:])

    # Build timestamp component
    clock = _clock or SystemClock()
    now = clock.now_utc()
    timestamp = now.strftime("%Y-%m-%dT%H%M%S")

    # Inject random provider
    random = _random or SystemRandom()

    # Combine existing paths for collision detection
    all_existing = set(existing_raw_files or set())
    all_existing.update(existing_registry_paths or set())

    for attempt in range(max_attempts):
        suffix = random.token_hex(4)  # 8 hex chars

        if attempt == 0:
            proposed = f"raw/{category}/{timestamp}-{suffix}{safe_ext}"
        else:
            alt_suffix = random.token_hex(4)
            proposed = f"raw/{category}/{timestamp}-{suffix}-{alt_suffix}{safe_ext}"

        # Validate the proposed path
        _validate_raw_path(proposed)

        # Collision check
        if proposed not in all_existing:
            return RawPathPlan(
                repo_relative_path=proposed,
                category=category,
                safe=True,
            )

    raise ValidationError(
        f"Cannot generate unique raw path after {max_attempts} attempts for category '{category}'",
        code="RAW_PATH_COLLISION_EXHAUSTED",
    )


def _safe_extension(ext: str) -> str:
    """Return a safe file extension, preserving the dot if present."""
    ext = ext.strip()
    if not ext:
        return ""

    # Ensure it starts with a dot
    if not ext.startswith("."):
        ext = f".{ext}"

    # Validate characters (extensions are more permissive)
    if _INVALID_FILENAME_RE.search(ext):
        return ""

    return ext


def _validate_raw_path(path: str) -> None:
    """Validate a repository-relative raw path."""
    # Must start with raw/
    if not path.startswith("raw/"):
        raise ValidationError(
            f"Raw path must start with 'raw/', got '{path}'",
            code="RAW_PATH_INVALID_PREFIX",
        )

    # Static safety checks
    _validate_static(path, label="raw path")

    # Split into components
    parts = path.split("/")

    # Validate each component
    for i, part in enumerate(parts):
        if i == 0 and part == "raw":
            continue  # "raw" is fine
        _validate_filename_component(part, label=f"raw path component {i}")

    # Must have category and filename
    if len(parts) < 3:
        raise ValidationError(
            f"Raw path must contain at least category/filename, got '{path}'",
            code="RAW_PATH_TOO_SHORT",
        )

    # Category must be allowed
    category = parts[1]
    if category not in ALLOWED_RAW_CATEGORIES:
        raise ValidationError(
            f"Raw category '{category}' not allowed. Allowed: {sorted(ALLOWED_RAW_CATEGORIES)}",
            code="RAW_CATEGORY_NOT_ALLOWED",
        )


def validate_raw_path(candidate: str) -> None:
    """Validate that *candidate* is a safe repository-relative raw path.

    Raises ``ValidationError`` if the path is invalid.
    """
    _validate_raw_path(candidate)
