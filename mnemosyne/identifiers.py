"""Identifier generation and validation for Mnemosyne source registry.

Generates deterministic, injectable identifiers:
  origin-<UUIDv4>
  src-YYYYMMDD-<8 lowercase hex>
  txn-YYYYMMDD-HHMMSS-<8 lowercase hex>

All random suffixes use ``secrets`` (CSPRNG).  Test code injects
suppliers for determinism.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

# ---------------------------------------------------------------------------
# Date/time providers (injectable)
# ---------------------------------------------------------------------------


class ClockProvider(Protocol):
    """Protocol for injecting the current UTC time."""

    def now_utc(self) -> datetime: ...


class SystemClock:
    """Default clock that returns the real system time in UTC."""

    def now_utc(self) -> datetime:
        return datetime.now(UTC)


# ---------------------------------------------------------------------------
# Random providers (injectable)
# ---------------------------------------------------------------------------


class RandomProvider(Protocol):
    """Protocol for injecting token randomness."""

    def token_hex(self, n: int) -> str: ...


class SystemRandom:
    """Default random that uses the ``secrets`` module (CSPRNG)."""

    def token_hex(self, n: int) -> str:
        return secrets.token_hex(n)


# ---------------------------------------------------------------------------
# UUID providers (injectable)
# ---------------------------------------------------------------------------


class UUIDProvider(Protocol):
    """Protocol for injecting UUID generation."""

    def uuid4(self) -> UUID: ...


class SystemUUID:
    """Default UUID provider using stdlib uuid4."""

    def uuid4(self) -> UUID:
        return uuid4()


# ---------------------------------------------------------------------------
# Public generators
# ---------------------------------------------------------------------------


def generate_origin_id(_uuid_provider: UUIDProvider | None = None) -> str:
    """Generate an opaque ``origin-<UUIDv4>`` identifier.

    Parameters
    ----------
    _uuid_provider:
        Injected UUID supplier.  Defaults to :class:`SystemUUID`.
    """
    provider = _uuid_provider or SystemUUID()
    uid = provider.uuid4()
    return f"origin-{uid}"


def generate_source_id(
    _clock: ClockProvider | None = None,
    _random: RandomProvider | None = None,
) -> str:
    """Generate a ``src-YYYYMMDD-<8 lowercase hex>`` identifier.

    Parameters
    ----------
    _clock:
        Injected clock.  Defaults to :class:`SystemClock`.
    _random:
        Injected random supplier.  Defaults to :class:`SystemRandom`.
    """
    clock = _clock or SystemClock()
    random = _random or SystemRandom()
    now = clock.now_utc()
    date_part = now.strftime("%Y%m%d")
    suffix = random.token_hex(4)  # 4 bytes = 8 hex chars
    return f"src-{date_part}-{suffix}"


def generate_transaction_id(
    _clock: ClockProvider | None = None,
    _random: RandomProvider | None = None,
) -> str:
    """Generate a ``txn-YYYYMMDD-HHMMSS-<8 lowercase hex>`` identifier.

    Parameters
    ----------
    _clock:
        Injected clock.  Defaults to :class:`SystemClock`.
    _random:
        Injected random supplier.  Defaults to :class:`SystemRandom`.
    """
    clock = _clock or SystemClock()
    random = _random or SystemRandom()
    now = clock.now_utc()
    date_part = now.strftime("%Y%m%d")
    time_part = now.strftime("%H%M%S")
    suffix = random.token_hex(4)  # 4 bytes = 8 hex chars
    return f"txn-{date_part}-{time_part}-{suffix}"


# ---------------------------------------------------------------------------
# Validation helpers (reuse the existing model validators)
# ---------------------------------------------------------------------------


def validate_origin_id(value: str) -> None:
    """Raise ``ValueError`` if *value* is not a valid origin ID."""
    from mnemosyne.models import _validate_origin_id as _v

    _v(value)


def validate_source_id(value: str) -> None:
    """Raise ``ValueError`` if *value* is not a valid source ID."""
    from mnemosyne.models import _validate_source_id as _v

    _v(value)


def validate_transaction_id(value: str) -> None:
    """Raise ``ValueError`` if *value* is not a valid transaction ID."""
    from mnemosyne.models import _validate_transaction_id as _v

    _v(value)
