"""Hermaion exception hierarchy."""

from __future__ import annotations

from pathlib import Path


class HermaionError(Exception):
    """Base exception for all Hermaion errors."""


class RootDiscoveryError(HermaionError):
    """Could not discover or validate a Hermaion wiki root."""

    def __init__(self, message: str, *, missing_markers: list[Path] | None = None) -> None:
        super().__init__(message)
        self.missing_markers = missing_markers or []


class ConfigError(HermaionError):
    """Configuration loading or validation failed."""


class ValidationError(HermaionError):
    """Page, registry, or other data validation failed."""

    def __init__(self, message: str, *, code: str | None = None, path: Path | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.path = path


class InitError(HermaionError):
    """Instance initialization failed."""


class LintError(HermaionError):
    """Lint encountered execution errors (not validation findings)."""


# Backward compat alias (deprecated)
MnemosyneError = HermaionError
