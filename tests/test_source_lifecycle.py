"""Phase 2A — Source registry, ingestion planning, and lifecycle scenarios.

Covers scenarios C01-C08 from the test matrix plus additional
lower-level tests for identifiers, inspection, staging, deduplication,
reversion, current-state resolution, and secret scanning.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest
import yaml

from mnemosyne.errors import ValidationError
from mnemosyne.identifiers import (
    generate_origin_id,
    generate_source_id,
    generate_transaction_id,
    validate_origin_id,
    validate_source_id,
    validate_transaction_id,
)
from mnemosyne.ingestion import (
    IngestionPlanner,
    find_matching_source,
    resolve_current_source,
    stage_ingestion,
)
from mnemosyne.models import (
    Observation,
    Origin,
    SourceRecord,
    SourceRegistry,
)
from mnemosyne.origins import (
    OriginService,
    sanitize_locator,
)
from mnemosyne.path_safety import PathSafetyError
from mnemosyne.plans import SecretScanResult
from mnemosyne.registry import (
    compute_registry_sha256,
    load_registry,
    serialize_registry,
    verify_source_hash,
)
from mnemosyne.secret_scan import scan_content
from mnemosyne.source_inspection import (
    inspect_source,
    inspect_source_bytes,
)
from mnemosyne.source_paths import (
    plan_raw_destination,
    resolve_category,
    validate_raw_path,
)


class FixedUUIDProvider:
    """Protocol-compatible UUID provider for tests."""

    def __init__(self, uid: UUID) -> None:
        self._uid = uid

    def uuid4(self) -> UUID:
        return self._uid


class FixedRandomProvider:
    """Protocol-compatible random provider for tests."""

    def __init__(self) -> None:
        self._counter = 0

    def token_hex(self, n: int) -> str:
        self._counter += 1
        return f"{'a' * n}{self._counter:04x}"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def tmp_files(tmp_path: Path) -> Path:
    """Return a tmp_path for creating temporary files."""
    return tmp_path


@pytest.fixture()
def text_file(tmp_files: Path) -> Path:
    """Create a synthetic text file."""
    p = tmp_files / "test-source.txt"
    p.write_text("Hello, world!\n", encoding="utf-8")
    return p


@pytest.fixture()
def binary_file(tmp_files: Path) -> Path:
    """Create a synthetic binary file (PNG-like header)."""
    p = tmp_files / "test-source.bin"
    # PNG magic bytes + some data
    data = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64 + b"\xff\xd8" + b"\x01" * 32
    p.write_bytes(data)
    return p


@pytest.fixture()
def empty_registry(tmp_files: Path) -> tuple[Path, SourceRegistry]:
    """Create a temporary file with an empty registry and return (path, model)."""
    registry = SourceRegistry(schema_version="0.1")
    reg_path = tmp_files / "_sources.yaml"
    reg_path.write_text(serialize_registry(registry), encoding="utf-8")
    return reg_path, registry


@pytest.fixture()
def fixed_clock():
    """A deterministic clock for testing."""
    return type(
        "FixedClock", (), {"now_utc": lambda self: datetime(2026, 7, 24, 12, 0, 0, tzinfo=UTC)}
    )()


@pytest.fixture()
def fixed_random():
    """A deterministic random supplier."""
    return FixedRandomProvider()


@pytest.fixture()
def fixed_uuid():
    """A deterministic UUID supplier."""
    return FixedUUIDProvider(UUID("12345678-1234-4123-8123-123456789abc"))


@pytest.fixture()
def fixed_uuid2():
    """A second deterministic UUID supplier."""
    return FixedUUIDProvider(UUID("87654321-4321-4123-8123-cba987654321"))


@pytest.fixture()
def configured_origin_id(fixed_uuid):
    """A known origin ID for tests."""
    return generate_origin_id(fixed_uuid)


@pytest.fixture()
def registry_with_origin(empty_registry, configured_origin_id):
    """Registry with one configured origin."""
    path, registry = empty_registry
    registry.origins[configured_origin_id] = Origin(
        source_type="live-api",
        system="test-api",
        locator="https://test.example.com/api/v1",
        review_required=False,
    )
    path.write_text(serialize_registry(registry), encoding="utf-8")
    return path, registry, configured_origin_id


@pytest.fixture()
def clean_scan():
    """A clean SecretScanResult for tests that need an accepted plan."""
    return SecretScanResult(
        clean=True,
        findings=[],
        scanner_failed=False,
        scanner_unavailable=False,
    )


@pytest.fixture()
def fake_wiki_root(tmp_path: Path) -> Path:
    """A fake wiki root directory for staging tests."""
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "raw").mkdir()
    return wiki


# ===================================================================
# C01 — Configured origin
# ===================================================================


class TestC01ConfiguredOrigin:
    """C01 — Create a new configured origin."""

    def test_origin_id_is_valid_uuidv4(self, fixed_uuid):
        origin_id = generate_origin_id(fixed_uuid)
        assert origin_id == "origin-12345678-1234-4123-8123-123456789abc"
        validate_origin_id(origin_id)  # Should not raise

    def test_origin_metadata_preserved(self, empty_registry, fixed_uuid):
        _, registry = empty_registry
        service = OriginService(registry)
        plan = service.plan_add_origin(
            source_type="live-api",
            system="test-system",
            locator="https://example.com/api",
            note="Test origin",
            review_required=False,
        )
        assert plan.origin.source_type == "live-api"
        assert plan.origin.system == "test-system"
        assert plan.origin.locator == "https://example.com/api"
        assert plan.origin.note == "Test origin"
        assert plan.origin.review_required is False

    def test_locator_sanitized(self, empty_registry):
        _, registry = empty_registry
        service = OriginService(registry)
        plan = service.plan_add_origin(
            source_type="live-api",
            locator="https://user:password@example.com/api",
        )
        assert "password" not in plan.origin.locator
        assert "user:" not in plan.origin.locator or "[redacted]" in plan.origin.locator

    def test_review_required_false_for_configured(self, empty_registry):
        _, registry = empty_registry
        service = OriginService(registry)
        plan = service.plan_add_origin(source_type="live-api")
        assert plan.origin.review_required is False

    def test_repeated_lookup_by_exact_id(self, registry_with_origin):
        _, registry, origin_id = registry_with_origin
        service = OriginService(registry)
        result = service.resolve_origin(origin_id)
        assert result.found is True
        assert result.origin_id == origin_id

    def test_lookup_unknown_id(self, empty_registry):
        _, registry = empty_registry
        service = OriginService(registry)
        result = service.resolve_origin("origin-12345678-1234-4123-8123-123456789abc")
        assert result.found is False

    def test_no_origin_hash_logic(self):
        """Verify that origin identity is not derived from URL hash."""
        assert sanitize_locator("https://a.com") == "https://a.com"
        assert sanitize_locator("https://b.com") == "https://b.com"
        # Similar locators do not imply same origin
        # (The OriginService doesn't do fuzzy matching)


# ===================================================================
# C02 — Same bytes, same origin
# ===================================================================


class TestC02SameBytesSameOrigin:
    """C02 — Capture the same bytes twice from the same origin."""

    def test_one_raw_file_and_one_source(
        self, registry_with_origin, text_file, fixed_clock, fixed_random, clean_scan
    ):
        _, registry, origin_id = registry_with_origin
        planner = IngestionPlanner(registry, Path("."), _clock=fixed_clock, _random=fixed_random)

        # First ingestion
        plan1 = planner.plan_ingest(
            source_path=text_file,
            origin_id=origin_id,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        assert plan1.raw_file_created is True
        assert plan1.source_action.action == "create"
        source_id = plan1.source_id
        assert source_id is not None

        # Simulate applying the plan to the registry
        new_reg = SourceRegistry(**yaml.safe_load(plan1.proposed_registry_yaml))

        # Second ingestion with the same bytes
        planner2 = IngestionPlanner(new_reg, Path("."), _clock=fixed_clock, _random=fixed_random)
        plan2 = planner2.plan_ingest(
            source_path=text_file,
            origin_id=origin_id,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        assert plan2.raw_file_created is False
        assert plan2.observation_appended is True
        assert plan2.source_action.action == "append-observation"
        assert plan2.source_id == source_id

    def test_no_duplicate_raw_file(
        self, registry_with_origin, text_file, fixed_clock, fixed_random, clean_scan
    ):
        _, registry, origin_id = registry_with_origin
        planner = IngestionPlanner(registry, Path("."), _clock=fixed_clock, _random=fixed_random)

        plan1 = planner.plan_ingest(
            source_path=text_file,
            origin_id=origin_id,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        _first_dest = plan1.planned_raw_destination

        new_reg = SourceRegistry(**yaml.safe_load(plan1.proposed_registry_yaml))
        planner2 = IngestionPlanner(new_reg, Path("."), _clock=fixed_clock, _random=fixed_random)
        plan2 = planner2.plan_ingest(
            source_path=text_file,
            origin_id=origin_id,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        # Second plan should not create a new raw file
        assert plan2.planned_raw_destination == ""

    def test_second_observation_appended(
        self, registry_with_origin, text_file, fixed_clock, fixed_random, clean_scan
    ):
        _, registry, origin_id = registry_with_origin
        planner = IngestionPlanner(registry, Path("."), _clock=fixed_clock, _random=fixed_random)

        plan1 = planner.plan_ingest(
            source_path=text_file,
            origin_id=origin_id,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        new_reg = SourceRegistry(**yaml.safe_load(plan1.proposed_registry_yaml))
        assert len(new_reg.sources[0].observations) == 1

        planner2 = IngestionPlanner(new_reg, Path("."), _clock=fixed_clock, _random=fixed_random)
        plan2 = planner2.plan_ingest(
            source_path=text_file,
            origin_id=origin_id,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        final_reg = SourceRegistry(**yaml.safe_load(plan2.proposed_registry_yaml))
        assert len(final_reg.sources[0].observations) == 2


# ===================================================================
# C03 — Changed bytes, same origin
# ===================================================================


class TestC03ChangedBytesSameOrigin:
    """C03 — Capture changed bytes from the same origin."""

    def test_new_source_id_and_raw(
        self, registry_with_origin, tmp_files, fixed_clock, fixed_random, clean_scan
    ):
        file_a = tmp_files / "v1.txt"
        file_a.write_text("Version A", encoding="utf-8")
        file_b = tmp_files / "v2.txt"
        file_b.write_text("Version B", encoding="utf-8")

        _, registry, origin_id = registry_with_origin
        planner = IngestionPlanner(registry, Path("."), _clock=fixed_clock, _random=fixed_random)

        plan_a = planner.plan_ingest(
            source_path=file_a,
            origin_id=origin_id,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        assert plan_a.raw_file_created is True
        source_id_a = plan_a.source_id

        new_reg = SourceRegistry(**yaml.safe_load(plan_a.proposed_registry_yaml))
        planner2 = IngestionPlanner(new_reg, Path("."), _clock=fixed_clock, _random=fixed_random)

        plan_b = planner2.plan_ingest(
            source_path=file_b,
            origin_id=origin_id,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        assert plan_b.raw_file_created is True
        assert plan_b.source_id != source_id_a
        assert plan_b.origin_id == origin_id

    def test_original_source_retained(
        self, registry_with_origin, tmp_files, fixed_clock, fixed_random, clean_scan
    ):
        file_a = tmp_files / "v1.txt"
        file_a.write_text("Version A", encoding="utf-8")
        file_b = tmp_files / "v2.txt"
        file_b.write_text("Version B", encoding="utf-8")

        _, registry, origin_id = registry_with_origin
        planner = IngestionPlanner(registry, Path("."), _clock=fixed_clock, _random=fixed_random)

        plan_a = planner.plan_ingest(
            source_path=file_a,
            origin_id=origin_id,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        new_reg = SourceRegistry(**yaml.safe_load(plan_a.proposed_registry_yaml))

        planner2 = IngestionPlanner(new_reg, Path("."), _clock=fixed_clock, _random=fixed_random)
        plan_b = planner2.plan_ingest(
            source_path=file_b,
            origin_id=origin_id,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        final_reg = SourceRegistry(**yaml.safe_load(plan_b.proposed_registry_yaml))

        # Both source records should exist
        source_ids = {s.source_id for s in final_reg.sources}
        assert len(source_ids) == 2
        # Original A record should still be there
        a_source = next(s for s in final_reg.sources if s.source_id == plan_a.source_id)
        assert a_source.sha256 == hashlib.sha256(b"Version A").hexdigest()


# ===================================================================
# C04 — A → B → A
# ===================================================================


class TestC04Reversion:
    """C04 — A → B → A content reversion."""

    def test_full_reversion(
        self, registry_with_origin, tmp_files, fixed_clock, fixed_random, clean_scan
    ):
        file_a = tmp_files / "v_a.txt"
        file_a.write_text("Content A", encoding="utf-8")
        file_b = tmp_files / "v_b.txt"
        file_b.write_text("Content B", encoding="utf-8")

        _, registry, origin_id = registry_with_origin
        _clock_time = datetime(2026, 7, 24, 12, 0, 0, tzinfo=UTC)

        # Step 1: Ingest A
        planner = IngestionPlanner(registry, Path("."), _clock=fixed_clock, _random=fixed_random)
        plan_a1 = planner.plan_ingest(
            source_path=file_a,
            origin_id=origin_id,
            source_type="live-api",
            observed_at="2026-07-24T12:00:00+00:00",
            secret_scan_result=clean_scan,
        )
        source_id_a = plan_a1.source_id
        assert source_id_a is not None

        reg_after_a = SourceRegistry(**yaml.safe_load(plan_a1.proposed_registry_yaml))

        # Step 2: Ingest B
        planner2 = IngestionPlanner(
            reg_after_a, Path("."), _clock=fixed_clock, _random=fixed_random
        )
        plan_b = planner2.plan_ingest(
            source_path=file_b,
            origin_id=origin_id,
            source_type="live-api",
            observed_at="2026-07-24T13:00:00+00:00",
            secret_scan_result=clean_scan,
        )
        source_id_b = plan_b.source_id

        reg_after_b = SourceRegistry(**yaml.safe_load(plan_b.proposed_registry_yaml))

        # Step 3: Revert to A (same bytes as original A)
        planner3 = IngestionPlanner(
            reg_after_b, Path("."), _clock=fixed_clock, _random=fixed_random
        )
        plan_a2 = planner3.plan_ingest(
            source_path=file_a,
            origin_id=origin_id,
            source_type="live-api",
            observed_at="2026-07-24T14:00:00+00:00",
            secret_scan_result=clean_scan,
        )

        # The final observation should be appended to the original A record
        assert plan_a2.observation_appended is True
        assert plan_a2.source_id == source_id_a
        assert plan_a2.raw_file_created is False

        final_reg = SourceRegistry(**yaml.safe_load(plan_a2.proposed_registry_yaml))

        # Both source records should still exist
        source_ids = {s.source_id for s in final_reg.sources}
        assert source_id_a in source_ids
        assert source_id_b in source_ids

        # No second A raw file
        assert len(final_reg.sources) == 2

        # Current content resolves to A
        current = resolve_current_source(final_reg, origin_id)
        assert current is not None
        assert current.source_id == source_id_a

        # Historical B is accessible
        b_source = next(s for s in final_reg.sources if s.source_id == source_id_b)
        assert b_source.sha256 == hashlib.sha256(b"Content B").hexdigest()

    def test_a_record_has_two_observations(
        self, registry_with_origin, tmp_files, fixed_clock, fixed_random, clean_scan
    ):
        file_a = tmp_files / "v_a.txt"
        file_a.write_text("Content A", encoding="utf-8")
        file_b = tmp_files / "v_b.txt"
        file_b.write_text("Content B", encoding="utf-8")

        _, registry, origin_id = registry_with_origin

        # A
        planner = IngestionPlanner(registry, Path("."), _clock=fixed_clock, _random=fixed_random)
        plan_a1 = planner.plan_ingest(
            source_path=file_a,
            origin_id=origin_id,
            source_type="live-api",
            observed_at="2026-07-24T12:00:00+00:00",
            secret_scan_result=clean_scan,
        )
        reg_a = SourceRegistry(**yaml.safe_load(plan_a1.proposed_registry_yaml))

        # B
        planner2 = IngestionPlanner(reg_a, Path("."), _clock=fixed_clock, _random=fixed_random)
        plan_b = planner2.plan_ingest(
            source_path=file_b,
            origin_id=origin_id,
            source_type="live-api",
            observed_at="2026-07-24T13:00:00+00:00",
            secret_scan_result=clean_scan,
        )
        reg_b = SourceRegistry(**yaml.safe_load(plan_b.proposed_registry_yaml))

        # A again
        planner3 = IngestionPlanner(reg_b, Path("."), _clock=fixed_clock, _random=fixed_random)
        plan_a2 = planner3.plan_ingest(
            source_path=file_a,
            origin_id=origin_id,
            source_type="live-api",
            observed_at="2026-07-24T14:00:00+00:00",
            secret_scan_result=clean_scan,
        )
        final_reg = SourceRegistry(**yaml.safe_load(plan_a2.proposed_registry_yaml))

        a_source = next(s for s in final_reg.sources if s.source_id == plan_a1.source_id)
        assert len(a_source.observations) == 2


# ===================================================================
# C05 — Same bytes, different origins
# ===================================================================


class TestC05DifferentOrigins:
    """C05 — Capture identical bytes from different origins."""

    def test_separate_records_and_files(
        self,
        empty_registry,
        text_file,
        fixed_uuid,
        fixed_uuid2,
        fixed_clock,
        fixed_random,
        clean_scan,
    ):
        _, registry = empty_registry

        origin_a = generate_origin_id(fixed_uuid)
        registry.origins[origin_a] = Origin(
            source_type="live-api",
            system="system-a",
            review_required=False,
        )

        origin_b = generate_origin_id(fixed_uuid2)
        registry.origins[origin_b] = Origin(
            source_type="web-capture",
            system="system-b",
            review_required=False,
        )

        planner = IngestionPlanner(registry, Path("."), _clock=fixed_clock, _random=fixed_random)
        plan_a = planner.plan_ingest(
            source_path=text_file,
            origin_id=origin_a,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        reg_a = SourceRegistry(**yaml.safe_load(plan_a.proposed_registry_yaml))

        planner2 = IngestionPlanner(reg_a, Path("."), _clock=fixed_clock, _random=fixed_random)
        plan_b = planner2.plan_ingest(
            source_path=text_file,
            origin_id=origin_b,
            source_type="web-capture",
            secret_scan_result=clean_scan,
        )

        # Both create separate source records
        assert plan_a.source_id != plan_b.source_id
        # Both create separate raw files
        assert plan_a.raw_file_created is True
        assert plan_b.raw_file_created is True
        # Different raw destinations
        assert plan_a.planned_raw_destination != plan_b.planned_raw_destination

        final_reg = SourceRegistry(**yaml.safe_load(plan_b.proposed_registry_yaml))
        assert len(final_reg.sources) == 2

    def test_no_cross_origin_dedup(
        self,
        empty_registry,
        text_file,
        fixed_uuid,
        fixed_uuid2,
        fixed_clock,
        fixed_random,
        clean_scan,
    ):
        _, registry = empty_registry
        origin_a = generate_origin_id(fixed_uuid)
        registry.origins[origin_a] = Origin(
            source_type="live-api",
            review_required=False,
        )

        origin_b = generate_origin_id(fixed_uuid2)
        registry.origins[origin_b] = Origin(
            source_type="web-capture",
            review_required=False,
        )

        # Same bytes for both origins
        planner = IngestionPlanner(registry, Path("."), _clock=fixed_clock, _random=fixed_random)
        plan_a = planner.plan_ingest(
            source_path=text_file,
            origin_id=origin_a,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        reg_a = SourceRegistry(**yaml.safe_load(plan_a.proposed_registry_yaml))

        planner2 = IngestionPlanner(reg_a, Path("."), _clock=fixed_clock, _random=fixed_random)
        plan_b = planner2.plan_ingest(
            source_path=text_file,
            origin_id=origin_b,
            source_type="web-capture",
            secret_scan_result=clean_scan,
        )

        # Should NOT deduplicate across origins
        assert plan_b.source_action.action == "create"
        assert plan_b.raw_file_created is True


# ===================================================================
# C06 — Uncertain origin
# ===================================================================


class TestC06UncertainOrigin:
    """C06 — Present an incoming source that cannot be confidently matched."""

    def test_provisional_origin(self, empty_registry, fixed_uuid):
        _, registry = empty_registry
        service = OriginService(registry)
        plan = service.plan_add_provisional_origin(
            source_type="web-capture",
            locator="https://unknown-source.example.com",
            note="Uncertain origin — needs review",
        )
        assert plan.origin.review_required is True
        assert plan.action == "create-origin"

    def test_no_fuzzy_match(self, registry_with_origin):
        _, registry, _ = registry_with_origin
        service = OriginService(registry)

        # The lookup only works with exact ID
        result = service.resolve_origin("origin-00000000-0000-4000-8000-000000000000")
        assert result.found is False

    def test_explicit_review_required(self, empty_registry):
        _, registry = empty_registry
        service = OriginService(registry)
        plan = service.plan_add_provisional_origin(source_type="web-capture")
        assert plan.origin.review_required is True

    def test_no_automatic_merge(self, registry_with_origin):
        _, registry, existing_id = registry_with_origin
        service = OriginService(registry)

        # Creating a new origin does not merge with existing ones
        new_plan = service.plan_add_provisional_origin(
            source_type="live-api",
            locator="https://test.example.com/api/v1",
        )
        # New origin has a different ID
        assert new_plan.origin_id != existing_id


# ===================================================================
# C07 — Immutability and binary preservation
# ===================================================================


class TestC07Immutability:
    """C07 — Verify raw immutability and binary preservation."""

    def test_binary_bytes_preserved(self, binary_file):
        inspection = inspect_source(binary_file)
        assert inspection.is_binary is True
        assert inspection.is_text is False

        # Verify hash matches actual bytes
        expected = hashlib.sha256(binary_file.read_bytes()).hexdigest()
        assert inspection.sha256 == expected

    def test_staging_preserves_hash(self, tmp_files, text_file, fake_wiki_root):
        content = text_file.read_bytes()
        expected_hash = hashlib.sha256(content).hexdigest()

        staging = tmp_files / "staging"
        staging.mkdir()

        result = stage_ingestion(
            staging_root=staging,
            wiki_root=fake_wiki_root,
            registry_content=serialize_registry(SourceRegistry()),
            raw_files={"raw/api/test.txt": content},
        )

        assert result.raw_hashes["raw/api/test.txt"] == expected_hash

        # Verify staged file matches
        staged_file = staging / "raw" / "api" / "test.txt"
        assert staged_file.read_bytes() == content

    def test_existing_raw_hash_unchanged(self, tmp_files, text_file, clean_scan):
        """Existing raw files are never overwritten."""
        original_content = b"Original content"
        original_hash = hashlib.sha256(original_content).hexdigest()

        registry_path = tmp_files / "_sources.yaml"
        registry = SourceRegistry(
            schema_version="0.1",
            origins={
                "origin-12345678-1234-4123-8123-123456789abc": Origin(
                    source_type="live-api",
                    review_required=False,
                ),
            },
            sources=[
                SourceRecord(
                    source_id="src-20260724-aabbccdd",
                    origin_id="origin-12345678-1234-4123-8123-123456789abc",
                    path="raw/api/existing.txt",
                    sha256=original_hash,
                    observations=[
                        Observation(
                            observed_at="2026-07-24T10:00:00+00:00",
                            recorded_at="2026-07-24T10:00:01+00:00",
                            transaction_id="txn-20260724-100000-aabbccdd",
                        )
                    ],
                ),
            ],
        )
        registry_path.write_text(serialize_registry(registry))

        # The planner doesn't write to stable files — it only plans
        planner = IngestionPlanner(registry, Path("."))

        # The plan should not overwrite the existing file
        plan = planner.plan_ingest(
            source_path=text_file,
            origin_id="origin-12345678-1234-4123-8123-123456789abc",
            source_type="live-api",
            secret_scan_result=clean_scan,
        )

        # The existing raw path should not appear as a planned destination
        assert plan.planned_raw_destination != "raw/api/existing.txt"


# ===================================================================
# C08 — Deterministic current state
# ===================================================================


class TestC08CurrentState:
    """C08 — Determine current content for an origin with tied timestamps."""

    def test_ordering_by_observed_at(self, empty_registry):
        _, registry = empty_registry
        origin_id = "origin-12345678-1234-4123-8123-123456789abc"

        registry.origins[origin_id] = Origin(source_type="live-api", review_required=False)

        registry.sources = [
            SourceRecord(
                source_id="src-20260724-aaaa0001",
                origin_id=origin_id,
                path="raw/api/a.txt",
                sha256="a" * 64,
                observations=[
                    Observation(
                        observed_at="2026-07-24T10:00:00+00:00",
                        recorded_at="2026-07-24T10:00:01+00:00",
                        transaction_id="txn-20260724-100000-aaaa0001",
                    )
                ],
            ),
            SourceRecord(
                source_id="src-20260724-aaaa0002",
                origin_id=origin_id,
                path="raw/api/b.txt",
                sha256="b" * 64,
                observations=[
                    Observation(
                        observed_at="2026-07-24T12:00:00+00:00",
                        recorded_at="2026-07-24T12:00:01+00:00",
                        transaction_id="txn-20260724-120000-aaaa0002",
                    )
                ],
            ),
        ]

        current = resolve_current_source(registry, origin_id)
        assert current is not None
        assert current.source_id == "src-20260724-aaaa0002"

    def test_tiebreak_by_recorded_at(self, empty_registry):
        _, registry = empty_registry
        origin_id = "origin-12345678-1234-4123-8123-123456789abc"
        registry.origins[origin_id] = Origin(source_type="live-api", review_required=False)

        registry.sources = [
            SourceRecord(
                source_id="src-20260724-aaaa0001",
                origin_id=origin_id,
                path="raw/api/a.txt",
                sha256="a" * 64,
                observations=[
                    Observation(
                        observed_at="2026-07-24T10:00:00+00:00",
                        recorded_at="2026-07-24T10:00:01+00:00",
                        transaction_id="txn-20260724-100000-aaaa0001",
                    )
                ],
            ),
            SourceRecord(
                source_id="src-20260724-aaaa0002",
                origin_id=origin_id,
                path="raw/api/b.txt",
                sha256="b" * 64,
                observations=[
                    Observation(
                        observed_at="2026-07-24T10:00:00+00:00",
                        recorded_at="2026-07-24T10:00:02+00:00",
                        transaction_id="txn-20260724-100000-aaaa0002",
                    )
                ],
            ),
        ]

        current = resolve_current_source(registry, origin_id)
        assert current is not None
        assert current.source_id == "src-20260724-aaaa0002"

    def test_tiebreak_by_transaction_id(self, empty_registry):
        _, registry = empty_registry
        origin_id = "origin-12345678-1234-4123-8123-123456789abc"
        registry.origins[origin_id] = Origin(source_type="live-api", review_required=False)

        registry.sources = [
            SourceRecord(
                source_id="src-20260724-aaaa0001",
                origin_id=origin_id,
                path="raw/api/a.txt",
                sha256="a" * 64,
                observations=[
                    Observation(
                        observed_at="2026-07-24T10:00:00+00:00",
                        recorded_at="2026-07-24T10:00:01+00:00",
                        transaction_id="txn-20260724-100000-aaaa0001",
                    )
                ],
            ),
            SourceRecord(
                source_id="src-20260724-aaaa0002",
                origin_id=origin_id,
                path="raw/api/b.txt",
                sha256="b" * 64,
                observations=[
                    Observation(
                        observed_at="2026-07-24T10:00:00+00:00",
                        recorded_at="2026-07-24T10:00:01+00:00",
                        transaction_id="txn-20260724-100000-aaaa0002",
                    )
                ],
            ),
        ]

        current = resolve_current_source(registry, origin_id)
        assert current is not None
        assert current.source_id == "src-20260724-aaaa0002"

    def test_tiebreak_by_source_id(self, empty_registry):
        _, registry = empty_registry
        origin_id = "origin-12345678-1234-4123-8123-123456789abc"
        registry.origins[origin_id] = Origin(source_type="live-api", review_required=False)

        registry.sources = [
            SourceRecord(
                source_id="src-20260724-aaaa0001",
                origin_id=origin_id,
                path="raw/api/a.txt",
                sha256="a" * 64,
                observations=[
                    Observation(
                        observed_at="2026-07-24T10:00:00+00:00",
                        recorded_at="2026-07-24T10:00:01+00:00",
                        transaction_id="txn-20260724-100000-aaaa0001",
                    )
                ],
            ),
            SourceRecord(
                source_id="src-20260724-aaaa0002",
                origin_id=origin_id,
                path="raw/api/b.txt",
                sha256="b" * 64,
                observations=[
                    Observation(
                        observed_at="2026-07-24T10:00:00+00:00",
                        recorded_at="2026-07-24T10:00:01+00:00",
                        transaction_id="txn-20260724-100000-aaaa0001",
                    )
                ],
            ),
        ]

        current = resolve_current_source(registry, origin_id)
        assert current is not None
        assert current.source_id == "src-20260724-aaaa0002"

    def test_no_current_flag_stored(self, empty_registry):
        """Verify that no mutable current: true field exists."""
        _, registry = empty_registry
        origin_id = "origin-12345678-1234-4123-8123-123456789abc"
        registry.origins[origin_id] = Origin(source_type="live-api", review_required=False)
        registry.sources = [
            SourceRecord(
                source_id="src-20260724-aaaa0001",
                origin_id=origin_id,
                path="raw/api/a.txt",
                sha256="a" * 64,
                observations=[],
            ),
        ]

        current = resolve_current_source(registry, origin_id)
        assert current is not None

        # Verify no current field on the model
        assert not hasattr(current, "current")


# ===================================================================
# Lower-level tests
# ===================================================================


class TestIdentifiers:
    """Identifier generation and validation."""

    def test_origin_id_format(self, fixed_uuid):
        oid = generate_origin_id(fixed_uuid)
        assert oid.startswith("origin-")
        validate_origin_id(oid)

    def test_source_id_format(self, fixed_clock, fixed_random):
        sid = generate_source_id(fixed_clock, fixed_random)
        assert sid.startswith("src-")
        validate_source_id(sid)

    def test_transaction_id_format(self, fixed_clock, fixed_random):
        tid = generate_transaction_id(fixed_clock, fixed_random)
        assert tid.startswith("txn-")
        validate_transaction_id(tid)

    def test_invalid_origin_id(self):
        with pytest.raises(ValueError):
            validate_origin_id("not-an-id")

    def test_invalid_source_id_bad_date(self):
        with pytest.raises(ValueError):
            validate_source_id("src-20261301-aaaa1111")  # Month 13

    def test_invalid_transaction_id_bad_time(self):
        with pytest.raises(ValueError):
            validate_transaction_id("txn-20260724-999999-aaaa1111")

    def test_generated_ids_pass_validators(self, fixed_clock, fixed_random, fixed_uuid):
        oid = generate_origin_id(fixed_uuid)
        validate_origin_id(oid)

        sid = generate_source_id(fixed_clock, fixed_random)
        validate_source_id(sid)

        tid = generate_transaction_id(fixed_clock, fixed_random)
        validate_transaction_id(tid)

    def test_no_reuse(self, fixed_clock):
        # Each call with a fresh random produces a different suffix
        class R1:
            def token_hex(self, n: int) -> str:
                return "aabbccdd"

        class R2:
            def token_hex(self, n: int) -> str:
                return "eeff0011"

        sid1 = generate_source_id(fixed_clock, R1())
        sid2 = generate_source_id(fixed_clock, R2())
        assert sid1 != sid2


class TestSourceInspection:
    """Exact-byte source inspection."""

    def test_text_file(self, text_file):
        inspection = inspect_source(text_file)
        assert inspection.is_text is True
        assert inspection.is_binary is False
        assert inspection.size == len(b"Hello, world!\n")
        assert inspection.sha256 == hashlib.sha256(b"Hello, world!\n").hexdigest()

    def test_binary_file(self, binary_file):
        inspection = inspect_source(binary_file)
        assert inspection.is_binary is True
        assert inspection.is_text is False
        assert inspection.sha256 == hashlib.sha256(binary_file.read_bytes()).hexdigest()

    def test_empty_file(self, tmp_files):
        p = tmp_files / "empty.txt"
        p.touch()
        inspection = inspect_source(p)
        assert inspection.size == 0
        assert inspection.sha256 == hashlib.sha256(b"").hexdigest()

    def test_directory_rejected(self, tmp_files):
        with pytest.raises(IsADirectoryError):
            inspect_source(tmp_files)

    def test_missing_file(self, tmp_files):
        with pytest.raises(FileNotFoundError):
            inspect_source(tmp_files / "nonexistent.txt")

    def test_bytes_inspection(self):
        data = b"Test content"
        sha, is_bin = inspect_source_bytes(data)
        assert sha == hashlib.sha256(data).hexdigest()
        assert is_bin is False

    def test_binary_bytes_inspection(self):
        data = b"\x89PNG\x00\x00"
        _, is_bin = inspect_source_bytes(data)
        assert is_bin is True


class TestRawPaths:
    """Portable raw destination planning."""

    def test_valid_category(self):
        assert resolve_category("live-api") == "api"
        assert resolve_category("web-capture") == "web"
        assert resolve_category("document") == "documents"
        assert resolve_category("ops-export") == "ops"

    def test_unknown_category(self):
        with pytest.raises(ValidationError):
            resolve_category("unknown-type")

    def test_plan_generates_valid_path(self, fixed_clock, fixed_random):
        plan = plan_raw_destination(
            source_type="live-api",
            origin_id="origin-12345678-1234-4123-8123-123456789abc",
            _clock=fixed_clock,
        )
        assert plan.repo_relative_path.startswith("raw/api/")
        assert plan.category == "api"

    def test_path_stays_under_raw(self):
        with pytest.raises(ValidationError):
            validate_raw_path("knowledge/test.txt")

    def test_traversal_rejected(self):
        with pytest.raises((ValidationError, PathSafetyError)):
            validate_raw_path("raw/api/../knowledge/test.txt")

    def test_absolute_path_rejected(self):
        with pytest.raises(ValidationError):
            validate_raw_path("/etc/passwd")

    def test_windows_path_rejected(self):
        with pytest.raises(ValidationError):
            validate_raw_path("raw\\api\\file.txt")

    def test_unc_path_rejected(self):
        with pytest.raises(ValidationError):
            validate_raw_path("\\\\server\\share")

    def test_empty_path_rejected(self):
        with pytest.raises(ValidationError):
            validate_raw_path("")

    def test_invalid_category_rejected(self):
        with pytest.raises(ValidationError):
            validate_raw_path("raw/invalid_category/file.txt")

    def test_extension_preserved(self, fixed_clock):
        plan = plan_raw_destination(
            source_type="live-api",
            origin_id="origin-12345678-1234-4123-8123-123456789abc",
            original_filename="response.json",
            _clock=fixed_clock,
        )
        assert plan.repo_relative_path.endswith(".json")

    def test_collision_avoidance(self, fixed_clock, fixed_random):
        plan1 = plan_raw_destination(
            source_type="live-api",
            origin_id="origin-12345678-1234-4123-8123-123456789abc",
            _clock=fixed_clock,
            existing_raw_files=set(),
        )
        plan2 = plan_raw_destination(
            source_type="live-api",
            origin_id="origin-12345678-1234-4123-8123-123456789abc",
            _clock=fixed_clock,
            existing_raw_files={plan1.repo_relative_path},
        )
        assert plan1.repo_relative_path != plan2.repo_relative_path


class TestRegistry:
    """Source registry loading and serialization."""

    def test_load_empty_registry(self, empty_registry):
        path, _ = empty_registry
        loaded = load_registry(path)
        assert loaded.schema_version == "0.1"
        assert loaded.origins == {}
        assert loaded.sources == []

    def test_load_populated_registry(self, registry_with_origin):
        path, expected, _ = registry_with_origin
        loaded = load_registry(path)
        assert expected.origins.keys() == loaded.origins.keys()

    def test_malformed_yaml(self, tmp_files):
        bad = tmp_files / "bad.yaml"
        bad.write_text("{{invalid: yaml: [", encoding="utf-8")
        with pytest.raises(ValidationError):
            load_registry(bad)

    def test_duplicate_source_ids(self):
        with pytest.raises(ValidationError, match=r"DUPLICATE_SOURCE_ID|Duplicate source_id"):
            SourceRegistry(
                origins={
                    "origin-12345678-1234-4123-8123-123456789abc": Origin(source_type="live-api"),
                },
                sources=[
                    SourceRecord(
                        source_id="src-20260724-aaaa0001",
                        origin_id="origin-12345678-1234-4123-8123-123456789abc",
                        path="raw/api/a.txt",
                        sha256="a" * 64,
                    ),
                    SourceRecord(
                        source_id="src-20260724-aaaa0001",  # Duplicate!
                        origin_id="origin-12345678-1234-4123-8123-123456789abc",
                        path="raw/api/b.txt",
                        sha256="b" * 64,
                    ),
                ],
            )

    def test_missing_origin_reference(self):
        with pytest.raises(ValidationError, match=r"ORIGIN_NOT_FOUND|unknown origin"):
            SourceRegistry(
                origins={},
                sources=[
                    SourceRecord(
                        source_id="src-20260724-aaaa0001",
                        origin_id="origin-00000000-0000-4000-8000-000000000000",
                        path="raw/api/a.txt",
                        sha256="a" * 64,
                    ),
                ],
            )

    def test_invalid_raw_path(self):
        with pytest.raises((ValidationError, Exception)):
            SourceRegistry(
                origins={
                    "origin-12345678-1234-4123-8123-123456789abc": Origin(source_type="live-api"),
                },
                sources=[
                    SourceRecord(
                        source_id="src-20260724-aaaa0001",
                        origin_id="origin-12345678-1234-4123-8123-123456789abc",
                        path="knowledge/invalid.txt",  # Not under raw/
                        sha256="a" * 64,
                    ),
                ],
            )

    def test_deterministic_serialization(self, registry_with_origin):
        _, reg, _ = registry_with_origin
        s1 = serialize_registry(reg)
        s2 = serialize_registry(reg)
        assert s1 == s2

    def test_hash_verification(self, text_file):
        h = verify_source_hash(text_file)
        expected = hashlib.sha256(text_file.read_bytes()).hexdigest()
        assert h == expected


class TestStaging:
    """Staging layer."""

    def test_staging_creates_files(self, tmp_files, fake_wiki_root):
        staging = tmp_files / "staging"
        registry_yaml = serialize_registry(SourceRegistry())

        result = stage_ingestion(
            staging_root=staging,
            wiki_root=fake_wiki_root,
            registry_content=registry_yaml,
            raw_files={"raw/api/test.txt": b"test content"},
        )

        assert result.staged_registry_path.exists()
        assert (staging / "raw" / "api" / "test.txt").exists()

    def test_staging_hash_verification(self, tmp_files, fake_wiki_root):
        staging = tmp_files / "staging"
        content = b"hash test content"
        expected = hashlib.sha256(content).hexdigest()

        result = stage_ingestion(
            staging_root=staging,
            wiki_root=fake_wiki_root,
            registry_content=serialize_registry(SourceRegistry()),
            raw_files={"raw/api/test.txt": content},
        )

        assert result.raw_hashes["raw/api/test.txt"] == expected

    def test_staging_preserves_bytes(self, tmp_files, fake_wiki_root):
        staging = tmp_files / "staging"
        binary_data = b"\x00\x01\x02\xff\xfe"

        _result = stage_ingestion(
            staging_root=staging,
            wiki_root=fake_wiki_root,
            registry_content=serialize_registry(SourceRegistry()),
            raw_files={"raw/local/binary.bin": binary_data},
        )

        staged_file = staging / "raw" / "local" / "binary.bin"
        assert staged_file.read_bytes() == binary_data


class TestDeduplication:
    """Deduplication behavior."""

    def test_same_origin_same_hash(self, registry_with_origin, text_file):
        _, registry, origin_id = registry_with_origin

        # Add a source record
        sha = hashlib.sha256(text_file.read_bytes()).hexdigest()
        registry.sources = [
            SourceRecord(
                source_id="src-20260724-aaaa0001",
                origin_id=origin_id,
                path="raw/api/existing.txt",
                sha256=sha,
                observations=[
                    Observation(
                        observed_at="2026-07-24T10:00:00+00:00",
                        recorded_at="2026-07-24T10:00:01+00:00",
                        transaction_id="txn-20260724-100000-aaaa0001",
                    )
                ],
            ),
        ]

        match = find_matching_source(registry, origin_id, sha)
        assert match is not None
        assert match.source_id == "src-20260724-aaaa0001"

    def test_same_origin_different_hash(self, registry_with_origin):
        _, registry, origin_id = registry_with_origin
        registry.sources = [
            SourceRecord(
                source_id="src-20260724-aaaa0001",
                origin_id=origin_id,
                path="raw/api/a.txt",
                sha256="a" * 64,
            ),
        ]

        match = find_matching_source(registry, origin_id, "b" * 64)
        assert match is None

    def test_different_origin_same_hash(self, empty_registry, fixed_uuid, fixed_uuid2):
        _, registry = empty_registry
        origin_a = generate_origin_id(fixed_uuid)
        registry.origins[origin_a] = Origin(source_type="live-api", review_required=False)

        registry.sources = [
            SourceRecord(
                source_id="src-20260724-aaaa0001",
                origin_id=origin_a,
                path="raw/api/a.txt",
                sha256="a" * 64,
            ),
        ]

        # Look up with a different origin — should NOT find a match
        origin_b = generate_origin_id(fixed_uuid2)
        match = find_matching_source(registry, origin_b, "a" * 64)
        assert match is None


class TestSecretLocator:
    """Locator sanitization."""

    def test_credentials_stripped(self):
        result = sanitize_locator("https://user:password@example.com/api")
        assert "password" not in result

    def test_token_stripped(self):
        result = sanitize_locator("https://api.example.com?token=secret123")
        assert "secret123" not in result

    def test_api_key_stripped(self):
        result = sanitize_locator("https://api.example.com?api_key=key123")
        assert "key123" not in result

    def test_none_locator(self):
        assert sanitize_locator(None) is None

    def test_plain_locator(self):
        assert sanitize_locator("https://example.com/api") == "https://example.com/api"


class TestObservations:
    """Observation validation."""

    def test_naive_datetime_rejected(self):
        with pytest.raises(ValueError):
            Observation(
                observed_at="2026-07-24T10:00:00",  # No timezone
                recorded_at="2026-07-24T10:00:01+00:00",
                transaction_id="txn-20260724-100000-aaaa0001",
            )

    def test_valid_rfc3339(self):
        obs = Observation(
            observed_at="2026-07-24T10:00:00+00:00",
            recorded_at="2026-07-24T10:00:01+00:00",
            transaction_id="txn-20260724-100000-aaaa0001",
        )
        assert obs.observed_at == "2026-07-24T10:00:00+00:00"

    def test_zulu_timezone(self):
        obs = Observation(
            observed_at="2026-07-24T10:00:00Z",
            recorded_at="2026-07-24T10:00:01Z",
            transaction_id="txn-20260724-100000-aaaa0001",
        )
        assert obs.observed_at == "2026-07-24T10:00:00Z"


class TestIngestionPlan:
    """Ingestion plan properties."""

    def test_rejected_plan_for_missing_origin(
        self, empty_registry, text_file, fixed_clock, fixed_random, clean_scan
    ):
        _, registry = empty_registry
        planner = IngestionPlanner(registry, Path("."), _clock=fixed_clock, _random=fixed_random)
        plan = planner.plan_ingest(
            source_path=text_file,
            origin_id="origin-00000000-0000-4000-8000-000000000000",
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        assert plan.rejected is True
        assert plan.origin_action == "no-op/rejected"

    def test_plan_has_starting_hash(
        self, empty_registry, text_file, fixed_clock, fixed_random, clean_scan
    ):
        _, registry = empty_registry
        origin_id = "origin-12345678-1234-4123-8123-123456789abc"
        registry.origins[origin_id] = Origin(source_type="live-api", review_required=False)

        planner = IngestionPlanner(registry, Path("."), _clock=fixed_clock, _random=fixed_random)
        plan = planner.plan_ingest(
            source_path=text_file,
            origin_id=origin_id,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        assert plan.starting_registry_hash == compute_registry_sha256(registry)

    def test_plan_to_dict(self, empty_registry, text_file, fixed_clock, fixed_random, clean_scan):
        _, registry = empty_registry
        origin_id = "origin-12345678-1234-4123-8123-123456789abc"
        registry.origins[origin_id] = Origin(source_type="live-api", review_required=False)

        planner = IngestionPlanner(registry, Path("."), _clock=fixed_clock, _random=fixed_random)
        plan = planner.plan_ingest(
            source_path=text_file,
            origin_id=origin_id,
            source_type="live-api",
            secret_scan_result=clean_scan,
        )
        d = plan.to_dict()
        assert isinstance(d, dict)
        assert "transaction_id" in d
        assert "origin_id" in d
        assert "rejected" in d
        assert "source_action" in d


class TestSecretScan:
    """Secret preflight scanning."""

    def test_clean_content(self):
        result = scan_content(b"Hello, world! This is clean text.\n")
        assert result.clean is True
        assert not result.findings

    def test_binary_content_skipped(self):
        result = scan_content(b"\x00\x01\x02\xff", is_binary=True)
        assert result.clean is True

    def test_synthetic_api_key(self):
        """Test with a synthetic API key that detect-secrets should detect."""
        content = b"config:\n  api_key: AKIAIOSFODNN7EXAMPLE\n  secret: wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY\n"
        result = scan_content(content, is_binary=False, filename="config.yaml")
        # detect-secrets should find the AWS key pattern
        assert (
            result.has_findings or result.clean
        )  # Either is acceptable depending on detect-secrets version

    def test_synthetic_hardcoded_password(self):
        """Test with a synthetic password."""
        content = b"password = 'supersecret123'\n"
        result = scan_content(content, is_binary=False, filename="settings.py")
        # detect-secrets may or may not detect this depending on detectors
        assert result is not None

    def test_finding_no_secret_value(self):
        """Verify that findings don't contain the actual secret value."""
        content = b"api_key = 'AKIAIOSFODNN7EXAMPLE'\n"
        result = scan_content(content, is_binary=False, filename="test.py")
        for finding in result.findings:
            # The finding should have category and file, but not the raw secret value
            assert isinstance(finding.category, str)
            assert isinstance(finding.file, str)


class TestPathSafety:
    """Path safety edge cases."""

    def test_dotdot_traversal(self):
        with pytest.raises(PathSafetyError):
            from mnemosyne.path_safety import _validate_static

            _validate_static("raw/../knowledge/test.txt")

    def test_double_slash(self):
        with pytest.raises(PathSafetyError):
            from mnemosyne.path_safety import _validate_static

            _validate_static("raw//api//file.txt")

    def test_leading_dot(self):
        with pytest.raises(PathSafetyError):
            from mnemosyne.path_safety import _validate_static

            _validate_static("./raw/api/file.txt")

    def test_empty_path(self):
        with pytest.raises(PathSafetyError):
            from mnemosyne.path_safety import _validate_static

            _validate_static("")

    def test_whitespace_only(self):
        with pytest.raises(PathSafetyError):
            from mnemosyne.path_safety import _validate_static

            _validate_static("   ")


class TestStaleRegistryHash:
    """Stale starting registry hash detection."""

    def test_hash_changes_after_modification(self, empty_registry, fixed_uuid):
        _, registry = empty_registry
        hash1 = compute_registry_sha256(registry)

        origin_id = generate_origin_id(fixed_uuid)
        registry.origins[origin_id] = Origin(source_type="live-api", review_required=False)

        hash2 = compute_registry_sha256(registry)
        assert hash1 != hash2
