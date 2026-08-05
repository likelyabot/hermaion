"""Mnemosyne exception hierarchy."""

from __future__ import annotations

from pathlib import Path


class MnemosyneError(Exception):
    """Base exception for all Mnemosyne errors."""


class RootDiscoveryError(MnemosyneError):
    """Could not discover or validate a Mnemosyne wiki root."""

    def __init__(self, message: str, *, missing_markers: list[Path] | None = None) -> None:
        super().__init__(message)
        self.missing_markers = missing_markers or []


class ConfigError(MnemosyneError):
    """Configuration loading or validation failed."""


class ValidationError(MnemosyneError):
    """Page, registry, or other data validation failed."""

    def __init__(self, message: str, *, code: str | None = None, path: Path | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.path = path


class InitError(MnemosyneError):
    """Instance initialization failed."""


class LintError(MnemosyneError):
    """Lint encountered execution errors (not validation findings)."""
