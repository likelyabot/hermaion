"""Regression tests for structural model validation rules (Phase 1 remediation)."""

from __future__ import annotations

import uuid as _uuid
from typing import Any

import pytest

from mnemosyne.models import (
    TRANSACTION_ID_PATTERN,
    KnowledgePage,
    ProjectPage,
    SourceRecord,
    SourceRegistry,
    _validate_origin_id,
    _validate_related_path,
    _validate_source_id,
)

# ── Helpers ──────────────────────────────────────────────────────────────


def _origin_id() -> str:
    """Return a valid origin-<UUIDv4> string."""
    return f"origin-{_uuid.uuid4()!s}"


# ── Origin ID validation ─────────────────────────────────────────────


class TestValidateOriginId:
    """_validate_origin_id requires origin-<valid lowercase UUIDv4>."""

    def test_valid_origin_id(self) -> None:
        uid = str(_uuid.uuid4())
        _validate_origin_id(f"origin-{uid}")  # no exception

    def test_missing_prefix(self) -> None:
        uid = str(_uuid.uuid4())
        with pytest.raises(ValueError, match="Invalid origin_id"):
            _validate_origin_id(uid)

    def test_not_uuid(self) -> None:
        with pytest.raises(ValueError, match="Invalid origin_id"):
            _validate_origin_id("origin-not-a-uuid")

    def test_uppercase_uuid(self) -> None:
        uid = str(_uuid.uuid4()).upper()
        with pytest.raises(ValueError, match="Invalid origin_id"):
            _validate_origin_id(f"origin-{uid}")

    def test_mixed_case_uuid(self) -> None:
        uid = str(_uuid.uuid4())
        mixed = uid[:8].upper() + uid[8:]
        with pytest.raises(ValueError, match="Invalid origin_id"):
            _validate_origin_id(f"origin-{mixed}")

    def test_v1_uuid_rejected(self) -> None:
        """v1 UUIDs are rejected — only v4 allowed."""
        uid = str(_uuid.uuid1())
        with pytest.raises(ValueError, match="non-v4 UUID"):
            _validate_origin_id(f"origin-{uid}")

    def test_malformed_hex(self) -> None:
        with pytest.raises(ValueError, match="Invalid origin_id"):
            _validate_origin_id("origin-00000000-0000-0000-0000-00000000000g")

    def test_short_uuid(self) -> None:
        with pytest.raises(ValueError, match="Invalid origin_id"):
            _validate_origin_id("origin-00000000-0000-0000-0000-0000000")


# ── Source ID validation ──────────────────────────────────────────────


class TestValidateSourceId:
    """_validate_source_id requires src-YYYYMMDD-<8 lowercase hex>."""

    def test_valid_source_id(self) -> None:
        _validate_source_id("src-20260701-a1b2c3d4")  # no exception

    def test_valid_all_digits(self) -> None:
        _validate_source_id("src-20260101-00000000")

    def test_valid_all_f(self) -> None:
        _validate_source_id("src-20261231-ffffffff")

    def test_missing_prefix(self) -> None:
        with pytest.raises(ValueError, match="Invalid source_id"):
            _validate_source_id("20260701-a1b2c3d4")

    def test_uppercase_hex(self) -> None:
        with pytest.raises(ValueError, match="Invalid source_id"):
            _validate_source_id("src-20260701-A1B2C3D4")

    def test_short_hex(self) -> None:
        with pytest.raises(ValueError, match="Invalid source_id"):
            _validate_source_id("src-20260701-a1b2c3d")

    def test_long_hex(self) -> None:
        with pytest.raises(ValueError, match="Invalid source_id"):
            _validate_source_id("src-20260701-a1b2c3d4e")

    def test_missing_date(self) -> None:
        with pytest.raises(ValueError, match="Invalid source_id"):
            _validate_source_id("src-a1b2c3d4")

    def test_non_hex_chars(self) -> None:
        with pytest.raises(ValueError, match="Invalid source_id"):
            _validate_source_id("src-20260701-a1b2c3gg")

    def test_no_dash_separator(self) -> None:
        with pytest.raises(ValueError, match="Invalid source_id"):
            _validate_source_id("src-20260701a1b2c3d4")


# ── Transaction ID validation ─────────────────────────────────────────


class TestValidateTransactionId:
    """TRANSACTION_ID_PATTERN requires txn-YYYYMMDD-HHMMSS-<8 lowercase hex>."""

    def test_valid(self) -> None:
        assert TRANSACTION_ID_PATTERN.match("txn-20260701-120000-a1b2c3d4") is not None

    def test_invalid_uppercase(self) -> None:
        assert TRANSACTION_ID_PATTERN.match("txn-20260701-120000-A1B2C3D4") is None


# ── Related path validation ───────────────────────────────────────────


class TestValidateRelatedPath:
    """_validate_related_path rejects unsafe paths."""

    def test_valid_relative_paths(self) -> None:
        _validate_related_path("knowledge/services/example.md")
        _validate_related_path("raw/ops/2026-07-01-test.md")
        _validate_related_path("projects/active/demo.md")

    def test_path_traversal(self) -> None:
        with pytest.raises(ValueError, match="traversal"):
            _validate_related_path("../knowledge/test.md")
        with pytest.raises(ValueError, match="traversal"):
            _validate_related_path("knowledge/../../etc/passwd")
        with pytest.raises(ValueError, match="traversal"):
            _validate_related_path("knowledge/../../..")

    def test_absolute_path(self) -> None:
        with pytest.raises(ValueError, match="absolute"):
            _validate_related_path("/etc/passwd")
        with pytest.raises(ValueError, match="absolute"):
            _validate_related_path("/home/user/test.md")


# ── KnowledgePage source ID validation ────────────────────────────────


class TestKnowledgePageSourceIds:
    """KnowledgePage validates source IDs in the sources field."""

    def _page(self, **kw: Any) -> KnowledgePage:
        defaults: dict[str, Any] = {
            "title": "Test",
            "type": "entity",
            "date_created": "2026-01-01",
            "date_updated": "2026-01-01",
            "domain": "infrastructure",
        }
        defaults.update(kw)
        return KnowledgePage(**defaults)

    def test_valid_sources(self) -> None:
        page = self._page(sources=["src-20260701-a1b2c3d4"])
        assert page.sources == ["src-20260701-a1b2c3d4"]

    def test_none_sources(self) -> None:
        page = self._page()
        assert page.sources is None

    def test_invalid_source_id(self) -> None:
        with pytest.raises(Exception, match="Invalid source_id"):
            self._page(sources=["invalid-id"])

    def test_uppercase_source_id(self) -> None:
        with pytest.raises(Exception, match="Invalid source_id"):
            self._page(sources=["src-20260701-A1B2C3D4"])


# ── KnowledgePage related path validation ─────────────────────────────


class TestKnowledgePageRelatedPaths:
    """KnowledgePage validates related paths."""

    def _page(self, **kw: Any) -> KnowledgePage:
        defaults: dict[str, Any] = {
            "title": "Test",
            "type": "entity",
            "date_created": "2026-01-01",
            "date_updated": "2026-01-01",
            "domain": "infrastructure",
        }
        defaults.update(kw)
        return KnowledgePage(**defaults)

    def test_valid_related(self) -> None:
        page = self._page(related=["knowledge/services/example.md"])
        assert page.related == ["knowledge/services/example.md"]

    def test_traversal_related(self) -> None:
        with pytest.raises(Exception, match="traversal"):
            self._page(related=["../knowledge/test.md"])

    def test_absolute_related(self) -> None:
        with pytest.raises(Exception, match="absolute"):
            self._page(related=["/etc/passwd"])


# ── Live-verified source requirement ──────────────────────────────────


class TestLiveVerifiedSources:
    """live-verified pages must have last_verified and at least one source."""

    def _page(self, **kw: Any) -> KnowledgePage:
        defaults: dict[str, Any] = {
            "title": "Test",
            "type": "entity",
            "date_created": "2026-01-01",
            "date_updated": "2026-01-01",
            "domain": "infrastructure",
        }
        defaults.update(kw)
        return KnowledgePage(**defaults)

    def test_live_verified_with_sources(self) -> None:
        page = self._page(
            verification="live-verified",
            last_verified="2026-07-01",
            sources=["src-20260701-a1b2c3d4"],
        )
        assert page.verification == "live-verified"

    def test_live_verified_no_sources(self) -> None:
        with pytest.raises(Exception, match="live-verified"):
            self._page(
                verification="live-verified",
                last_verified="2026-07-01",
                sources=[],
            )

    def test_live_verified_none_sources(self) -> None:
        with pytest.raises(Exception, match="live-verified"):
            self._page(
                verification="live-verified",
                last_verified="2026-07-01",
            )

    def test_live_verified_no_date(self) -> None:
        with pytest.raises(Exception, match="live-verified"):
            self._page(
                verification="live-verified",
                sources=["src-20260701-a1b2c3d4"],
            )


# ── SourceRecord origin ID validation ─────────────────────────────────

DUMMY_SHA = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


class TestSourceRecordOriginId:
    """SourceRecord validates origin_id."""

    def test_valid_origin_id(self) -> None:
        record = SourceRecord(
            source_id="src-20260701-a1b2c3d4",
            origin_id=_origin_id(),
            path="raw/ops/test.md",
            sha256=DUMMY_SHA,
        )
        assert record.origin_id.startswith("origin-")

    def test_invalid_origin_id(self) -> None:
        with pytest.raises(Exception, match="Invalid origin_id"):
            SourceRecord(
                source_id="src-20260701-a1b2c3d4",
                origin_id="invalid-origin",
                path="raw/ops/test.md",
                sha256=DUMMY_SHA,
            )


# ── SourceRecord superseded lifecycle ─────────────────────────────────


class TestSourceRecordSuperseded:
    """Superseded sources require superseded_by field."""

    def test_superseded_without_superseded_by(self) -> None:
        with pytest.raises(Exception, match="superseded_by"):
            SourceRecord(
                source_id="src-20260701-a1b2c3d4",
                origin_id=_origin_id(),
                path="raw/ops/test.md",
                sha256=DUMMY_SHA,
                state="superseded",
            )

    def test_superseded_with_superseded_by(self) -> None:
        record = SourceRecord(
            source_id="src-20260701-a1b2c3d4",
            origin_id=_origin_id(),
            path="raw/ops/test.md",
            sha256=DUMMY_SHA,
            state="superseded",
            superseded_by="src-20260702-b2c3d4e5",
        )
        assert record.state == "superseded"

    def test_self_reference_superseded_by(self) -> None:
        """SourceRecord model-level validation catches self-reference."""
        with pytest.raises(Exception, match="referencing itself"):
            SourceRecord(
                source_id="src-20260701-a1b2c3d4",
                origin_id=_origin_id(),
                path="raw/ops/test.md",
                sha256=DUMMY_SHA,
                state="superseded",
                superseded_by="src-20260701-a1b2c3d4",
            )


# ── SourceRegistry origin ID validation ───────────────────────────────


class TestSourceRegistryOrigins:
    """SourceRegistry validates origin IDs in the origins dict."""

    def _make_registry(self, origins: dict) -> SourceRegistry:
        return SourceRegistry(
            schema_version="0.1",
            origins=origins,
            sources=[],
        )

    def test_valid_origin_keys(self) -> None:
        uid = str(_uuid.uuid4())
        self._make_registry(
            {
                f"origin-{uid}": {"source_type": "test", "system": "demo"},
            }
        )

    def test_invalid_origin_key(self) -> None:
        with pytest.raises(Exception, match="Invalid origin_id"):
            self._make_registry(
                {
                    "invalid-key": {"source_type": "test", "system": "demo"},
                }
            )

    def test_uppercase_origin_key(self) -> None:
        uid = str(_uuid.uuid4()).upper()
        with pytest.raises(Exception, match="Invalid origin_id"):
            self._make_registry(
                {
                    f"origin-{uid}": {"source_type": "test", "system": "demo"},
                }
            )


# ── SourceRegistry superseded_by reference validation ─────────────────


class TestSourceRegistrySupersededRefs:
    """SourceRegistry validates superseded_by references."""

    def test_valid_superseded_ref(self) -> None:
        oid = _origin_id()
        SourceRegistry(
            schema_version="0.1",
            origins={oid: {"source_type": "test", "system": "demo"}},
            sources=[
                {
                    "source_id": "src-20260701-a1b2c3d4",
                    "origin_id": oid,
                    "path": "raw/ops/old.md",
                    "sha256": DUMMY_SHA,
                    "state": "superseded",
                    "superseded_by": "src-20260702-b2c3d4e5",
                },
                {
                    "source_id": "src-20260702-b2c3d4e5",
                    "origin_id": oid,
                    "path": "raw/ops/new.md",
                    "sha256": DUMMY_SHA,
                },
            ],
        )

    def test_superseded_by_self_ref(self) -> None:
        oid = _origin_id()
        with pytest.raises(Exception, match="referencing itself"):
            SourceRegistry(
                schema_version="0.1",
                origins={oid: {"source_type": "test", "system": "demo"}},
                sources=[
                    {
                        "source_id": "src-20260701-a1b2c3d4",
                        "origin_id": oid,
                        "path": "raw/ops/test.md",
                        "sha256": DUMMY_SHA,
                        "state": "superseded",
                        "superseded_by": "src-20260701-a1b2c3d4",
                    },
                ],
            )

    def test_superseded_by_nonexistent(self) -> None:
        oid = _origin_id()
        with pytest.raises(Exception, match="does not exist in the registry"):
            SourceRegistry(
                schema_version="0.1",
                origins={oid: {"source_type": "test", "system": "demo"}},
                sources=[
                    {
                        "source_id": "src-20260701-a1b2c3d4",
                        "origin_id": oid,
                        "path": "raw/ops/test.md",
                        "sha256": DUMMY_SHA,
                        "state": "superseded",
                        "superseded_by": "src-99999999-ffffffff",
                    },
                ],
            )


# ── ProjectPage related path validation ───────────────────────────────


class TestProjectPageRelatedPaths:
    """ProjectPage validates related paths."""

    def _page(self, **kw: Any) -> ProjectPage:
        defaults: dict[str, Any] = {
            "title": "Test",
            "date_created": "2026-01-01",
            "date_updated": "2026-01-01",
        }
        defaults.update(kw)
        return ProjectPage(**defaults)

    def test_valid_related(self) -> None:
        page = self._page(related=["knowledge/services/example.md"])
        assert page.related == ["knowledge/services/example.md"]

    def test_traversal_related(self) -> None:
        with pytest.raises(Exception, match="traversal"):
            self._page(related=["../knowledge/test.md"])
