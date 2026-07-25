"""Exact-byte source inspection.

Reads source files in binary mode, calculates SHA-256, determines
file size, and classifies content as text-like or binary without
altering bytes.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from mnemosyne.errors import ValidationError
from mnemosyne.path_safety import PathSafetyError, validate_repo_relative_path

# ---------------------------------------------------------------------------
# Binary classification heuristics
# ---------------------------------------------------------------------------

# Characters considered "binary" in a text file
_BINARY_NULL_BYTE = b"\x00"

# Sample size for binary detection
_SAMPLE_SIZE = 8192


def _is_binary(data: bytes) -> bool:
    """Heuristic: file is binary if it contains null bytes in the sample."""
    return _BINARY_NULL_BYTE in data


@dataclass(frozen=True)
class SourceInspection:
    """Structured output from inspecting a source file.

    Attributes
    ----------
    path : Path
        The resolved absolute path of the inspected file.
    sha256 : str
        SHA-256 hex digest of the exact file bytes.
    size : int
        File size in bytes.
    is_binary : bool
        ``True`` if content appears to be binary.
    is_text : bool
        ``True`` if content appears to be text (not binary).
    """

    path: Path
    sha256: str
    size: int
    is_binary: bool
    is_text: bool

    @property
    def media_type_hint(self) -> str:
        """Return a rough media-type hint based on binary detection."""
        if self.is_binary:
            return "application/octet-stream"
        return "text/plain"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def inspect_source(
    file_path: Path,
    *,
    wiki_root: Path | None = None,
) -> SourceInspection:
    """Inspect a source file and return structured metadata.

    Parameters
    ----------
    file_path:
        Path to the file to inspect (absolute or relative).
    wiki_root:
        If provided, the path is validated as repository-relative and
        symlink-safe.  Final symlinks and intermediate symlink escapes
        are rejected.

    Raises
    ------
    FileNotFoundError
        If *file_path* does not exist.
    IsADirectoryError
        If *file_path* is a directory.
    ValidationError
        If the file is not readable or path validation fails.
    PathSafetyError
        If *wiki_root* is provided and the path escapes the repository,
        contains symlinks, or is outside the repository.
    """
    # Resolve the path
    resolved = file_path.resolve()

    # Validate against wiki_root if provided
    if wiki_root is not None:
        wiki_resolved = wiki_root.resolve()

        if not file_path.is_absolute():
            # Validate as repo-relative path
            validate_repo_relative_path(
                str(file_path),
                root=wiki_root,
                allow_symlinks=False,
                label="source file",
            )
        else:
            # For absolute paths, check containment and symlinks
            if not resolved.is_relative_to(wiki_resolved):
                raise PathSafetyError(
                    f"Source file resolves outside repository root: "
                    f"'{resolved}' is not under '{wiki_resolved}'"
                )

        # Reject final symlink
        if resolved.is_symlink():
            raise PathSafetyError(
                f"Source file is a symlink: '{resolved}' -> '{resolved.resolve()}'"
            )

    # Existence checks
    if not resolved.exists():
        raise FileNotFoundError(f"Source file not found: {resolved}")
    if resolved.is_dir():
        raise IsADirectoryError(f"Expected a file, got directory: {resolved}")

    # Read file in binary mode
    try:
        h = hashlib.sha256()
        size = 0
        is_binary = False
        with open(resolved, "rb") as f:
            first_chunk = f.read(_SAMPLE_SIZE)
            if not first_chunk:
                # Empty file
                pass
            else:
                is_binary = _is_binary(first_chunk)
                h.update(first_chunk)
                size += len(first_chunk)

            while True:
                chunk = f.read(65536)
                if not chunk:
                    break
                h.update(chunk)
                size += len(chunk)

        return SourceInspection(
            path=resolved,
            sha256=h.hexdigest(),
            size=size,
            is_binary=is_binary,
            is_text=not is_binary,
        )

    except PermissionError as exc:
        raise ValidationError(
            f"Cannot read source file (permission denied): {resolved}",
            code="UNREADABLE_SOURCE",
        ) from exc


def inspect_source_bytes(data: bytes) -> tuple[str, bool]:
    """Inspect raw bytes (used when source content is already in memory).

    Returns
    -------
    sha256 : str
        SHA-256 hex digest.
    is_binary : bool
        Whether the content appears binary.
    """
    h = hashlib.sha256(data)
    return h.hexdigest(), _is_binary(data)
