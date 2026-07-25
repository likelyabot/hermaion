"""Origin service — manage source origins with opaque identity.

Enforces the rules from the core specification §11.1-§11.2:
- Origin IDs use ``origin-<UUIDv4>``.
- IDs are stable once generated.
- No fuzzy matching, no auto-merge.
- Credentials are stripped from displayed locators.
- Provisional origins require explicit ``review_required: true``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse, urlunparse

from mnemosyne.errors import ValidationError
from mnemosyne.identifiers import (
    UUIDProvider,
    generate_origin_id,
    validate_origin_id,
)
from mnemosyne.models import Origin, SourceRegistry

# ---------------------------------------------------------------------------
# Credential stripping
# ---------------------------------------------------------------------------

# Query parameter names that commonly contain credentials
_SECRET_PARAM_NAMES = frozenset(
    [
        "access_token",
        "api_key",
        "apikey",
        "auth",
        "authorization",
        "client_secret",
        "key",
        "password",
        "secret",
        "sig",
        "signature",
        "token",
    ]
)

# Patterns for auth header strings
_AUTH_HEADER_RE = re.compile(
    r"(Bearer|Basic)\s+[^\s]+",
    re.IGNORECASE,
)


def sanitize_locator(locator: str | None) -> str | None:
    """Remove credentials from a locator string.

    Uses structured URL parsing for URLs and regex for non-URL strings.
    Returns a sanitised copy that never contains passwords, tokens, or
    user:password segments.  Returns ``None`` when the input is ``None``.
    """
    if locator is None:
        return None

    result = locator

    # Try structured URL parsing first
    try:
        parsed = urlparse(result)
        if parsed.scheme in ("http", "https", "ftp", "ftps"):
            # Strip userinfo (user:password@)
            if parsed.username or parsed.password:
                parsed = parsed._replace(netloc=parsed.hostname or "")
                if parsed.port:
                    parsed = parsed._replace(netloc=f"{parsed.netloc}:{parsed.port}")

            # Sanitize query parameters
            if parsed.query:
                qs = parse_qs(parsed.query, keep_blank_values=True)
                sanitized_qs: dict[str, list[str]] = {}
                for key, values in qs.items():
                    if key.lower() in _SECRET_PARAM_NAMES:
                        sanitized_qs[key] = ["[redacted]"]
                    else:
                        sanitized_qs[key] = values
                if sanitized_qs:
                    import urllib.parse as _up

                    parsed = parsed._replace(query=_up.urlencode(sanitized_qs, doseq=True))

            result = urlunparse(parsed)
    except (ValueError, AttributeError):
        # Not a parseable URL — fall through to regex
        pass

    # Regex-based cleanup for non-URL or partially parsed strings
    # user:password@host — strip user:password before @
    result = re.sub(
        r"(https?://)([^:@/\s]+:[^:@/\s]+@)",
        r"\1[redacted]@",
        result,
    )

    # Query parameter secrets (catch anything not handled above)
    for param in _SECRET_PARAM_NAMES:
        result = re.sub(
            rf"([?&]){re.escape(param)}=[^&]+",
            rf"\1{param}=[redacted]",
            result,
            flags=re.IGNORECASE,
        )

    # Bearer/Basic auth tokens
    result = _AUTH_HEADER_RE.sub(r"\1 [redacted]", result)

    return result


# ---------------------------------------------------------------------------
# Origin plan (Phase 2A — no live mutation)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AddOriginPlan:
    """Immutable plan for adding an origin to a registry.

    This plan records enough information for Phase 2B to apply the
    change safely.
    """

    origin_id: str
    origin: Origin
    action: str  # "create-origin" | "no-op"


@dataclass(frozen=True)
class ResolveOriginResult:
    """Result of looking up an origin by exact ID."""

    origin_id: str
    origin: Origin | None
    found: bool


@dataclass(frozen=True)
class OriginListing:
    """Deterministic listing of all origins."""

    origins: list[tuple[str, Origin]] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Origin service
# ---------------------------------------------------------------------------


class OriginService:
    """Manage origins within a source registry.

    During Phase 2A, this service produces plans but does not modify
    the live registry.
    """

    def __init__(
        self,
        registry: SourceRegistry,
        _uuid_provider: UUIDProvider | None = None,
    ) -> None:
        self._registry = registry
        self._uuid_provider = _uuid_provider

    # -- Add configured origin --

    def plan_add_origin(
        self,
        *,
        source_type: str,
        system: str | None = None,
        account: str | None = None,
        locator: str | None = None,
        note: str | None = None,
        review_required: bool = False,
    ) -> AddOriginPlan:
        """Build a plan to add a new configured origin.

        Generates a new opaque ``origin-<UUIDv4>`` ID.  The plan is
        immutable and does not modify the live registry.
        """
        origin_id = generate_origin_id(self._uuid_provider)

        origin = Origin(
            source_type=source_type,
            system=system,
            account=account,
            locator=sanitize_locator(locator),
            review_required=review_required,
            note=note,
        )

        return AddOriginPlan(
            origin_id=origin_id,
            origin=origin,
            action="create-origin",
        )

    # -- Add provisional origin --

    def plan_add_provisional_origin(
        self,
        *,
        source_type: str,
        system: str | None = None,
        account: str | None = None,
        locator: str | None = None,
        note: str | None = None,
    ) -> AddOriginPlan:
        """Build a plan to add a provisional origin requiring review."""
        return self.plan_add_origin(
            source_type=source_type,
            system=system,
            account=account,
            locator=locator,
            note=note,
            review_required=True,
        )

    # -- Lookup --

    def resolve_origin(self, origin_id: str) -> ResolveOriginResult:
        """Look up an origin by exact ID."""
        validate_origin_id(origin_id)
        origin = self._registry.origins.get(origin_id)
        return ResolveOriginResult(
            origin_id=origin_id,
            origin=origin,
            found=origin is not None,
        )

    # -- List --

    def list_origins(self) -> OriginListing:
        """Return all origins sorted deterministically by origin ID."""
        sorted_items = sorted(self._registry.origins.items())
        return OriginListing(origins=sorted_items)

    # -- Validation --

    @staticmethod
    def validate_origin_metadata(
        *,
        source_type: str,
        system: str | None = None,
        account: str | None = None,
        locator: str | None = None,
        note: str | None = None,
        review_required: bool = False,
    ) -> Origin:
        """Validate origin metadata by constructing the Pydantic model."""
        try:
            return Origin(
                source_type=source_type,
                system=system,
                account=account,
                locator=sanitize_locator(locator),
                review_required=review_required,
                note=note,
            )
        except Exception as exc:
            raise ValidationError(f"Invalid origin metadata: {exc}", code="INVALID_ORIGIN") from exc
