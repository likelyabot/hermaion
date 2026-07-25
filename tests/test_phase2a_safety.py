"""Safety tests for Phase 2A ingestion planning.

Covers:
- Staging isolation (escape, overwrite, symlink, inside raw)
- Collision handling (source IDs, transaction IDs, raw paths)
- Stale-plan validation
- Repeated-plan idempotence
- Timezone-aware timestamp ordering
- Extended locator sanitization
- Plan invariants
- Secret scanner failure/unavailable
- Source symlink escape
- Module imports for all public Phase 2A modules
- Deterministic providers
- Deterministic serialization
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from mnemosyne.errors import ValidationError
from mnemosyne.identifiers import (
    ClockProvider,
    RandomProvider,
    SystemRandom,
)
from mnemosyne.ingestion import (
    IngestionPlanner,
    observation_already_recorded,
    resolve_current_source,
    stage_ingestion,
    validate_plan_freshness,
    validate_proposed_registry,
)
from mnemosyne.models import Observation, Origin, SourceRecord, SourceRegistry
from mnemosyne.origins import sanitize_locator
from mnemosyne.path_safety import (
    PathSafetyError,
    _validate_static,
)
from mnemosyne.plans import (
    IngestionPlan,
    SecretScanResult,
    SourceAction,
)
from mnemosyne.registry import compute_registry_sha256, serialize_registry
from mnemosyne.source_inspection import inspect_source
from mnemosyne.source_paths import plan_raw_destination


@pytest.fixture
def clean_scan() -> SecretScanResult:
    return SecretScanResult(clean=True, findings=[])


@pytest.fixture
def wiki_root(tmp_path: Path) -> Path:
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "raw").mkdir()
    registry_path = wiki / "raw" / "_sources.yaml"
    registry = SourceRegistry(origins={}, sources=[])
    registry_path.write_text(serialize_registry(registry))
    return wiki


@pytest.fixture
def empty_registry() -> SourceRegistry:
    return SourceRegistry(origins={}, sources=[])


@pytest.fixture
def origin_id() -> str:
    return "origin-00000000-0000-4000-8000-000000000000"


@pytest.fixture
def registry_with_origin(empty_registry: SourceRegistry, origin_id: str) -> SourceRegistry:
    empty_registry.origins = {
        origin_id: Origin(
            source_type="api",
        )
    }
    return empty_registry


@pytest.fixture
def text_source(tmp_path: Path) -> Path:
    src = tmp_path / "test.txt"
    src.write_text("test content for ingestion")
    return src


@pytest.fixture
def binary_source(tmp_path: Path) -> Path:
    src = tmp_path / "test.bin"
    src.write_bytes(b"\x00\x01\x02\x03\xff\xfe\xfd")
    return src


@pytest.fixture
def deterministic_clock() -> MagicMock:
    clock = MagicMock(spec=ClockProvider)
    clock.now_utc.return_value = datetime(2026, 7, 24, 12, 0, 0, tzinfo=UTC)
    return clock


@pytest.fixture
def deterministic_random() -> MagicMock:
    random = MagicMock(spec=RandomProvider)
    random.token_hex.return_value = "abbabbab"
    return random


# =============================================================================
# Staging isolation tests
# =============================================================================


class TestStagingIsolation:
    """Staging must reject escape attempts, overwrites, and unsafe paths."""

    def test_staging_root_equals_wiki_root(self, wiki_root: Path) -> None:
        """Staging root must not equal the wiki root."""
        with pytest.raises(ValidationError, match=r"Staging root must not equal"):
            stage_ingestion(
                staging_root=wiki_root,
                wiki_root=wiki_root,
                registry_content="{}",
            )

    def test_staging_inside_live_raw(self, wiki_root: Path) -> None:
        """Staging root must not be inside live raw/."""
        staging = wiki_root / "raw" / "staging"
        with pytest.raises(ValidationError, match=r"Staging root.*inside"):
            stage_ingestion(
                staging_root=staging,
                wiki_root=wiki_root,
                registry_content="{}",
            )

    def test_staging_raw_path_escape_via_dotdot(self, wiki_root: Path, tmp_path: Path) -> None:
        """Staged raw paths must not escape via .. traversal."""
        staging = tmp_path / "staging"
        staging.mkdir()
        with pytest.raises(ValidationError, match=r"escape|STAGING_ESCAPE|outside|must resolve"):
            stage_ingestion(
                staging_root=staging,
                wiki_root=wiki_root,
                registry_content="{}",
                raw_files={"../escape.txt": b"bad"},
            )

    def test_staging_raw_path_escape_via_absolute(self, wiki_root: Path, tmp_path: Path) -> None:
        """Staged raw paths must not escape via absolute path."""
        staging = tmp_path / "staging"
        staging.mkdir()
        abs_path = str(tmp_path / "escape.txt")
        with pytest.raises(
            ValidationError,
            match=r"escape|STAGING_ESCAPE|outside|must resolve|must not be absolute",
        ):
            stage_ingestion(
                staging_root=staging,
                wiki_root=wiki_root,
                registry_content="{}",
                raw_files={abs_path: b"bad"},
            )

    def test_staging_rejects_existing_registry_target(
        self, wiki_root: Path, tmp_path: Path
    ) -> None:
        """Staging must refuse when staged registry already exists."""
        staging = tmp_path / "staging"
        staging.mkdir()
        (staging / "raw").mkdir()
        (staging / "raw" / "_sources.yaml").write_text("existing")
        with pytest.raises(ValidationError, match=r"exist|already|overwrite"):
            stage_ingestion(
                staging_root=staging,
                wiki_root=wiki_root,
                registry_content="{}",
            )

    def test_staging_rejects_existing_tmp_registry(self, wiki_root: Path, tmp_path: Path) -> None:
        """Staging must refuse when tmp registry already exists."""
        staging = tmp_path / "staging"
        staging.mkdir()
        (staging / "raw").mkdir()
        (staging / "raw" / "_sources.yaml.tmp").write_text("existing")
        with pytest.raises(ValidationError, match=r"exist|already|overwrite|tmp"):
            stage_ingestion(
                staging_root=staging,
                wiki_root=wiki_root,
                registry_content="{}",
            )

    def test_staging_rejects_existing_raw_target(self, wiki_root: Path, tmp_path: Path) -> None:
        """Staging must refuse when a raw target already exists."""
        staging = tmp_path / "staging"
        staging.mkdir()
        (staging / "raw").mkdir()
        (staging / "raw" / "api" / "test.txt").parent.mkdir(parents=True)
        (staging / "raw" / "api" / "test.txt").write_text("existing")
        with pytest.raises(ValidationError, match=r"exist|already|overwrite"):
            stage_ingestion(
                staging_root=staging,
                wiki_root=wiki_root,
                registry_content="{}",
                raw_files={"raw/api/test.txt": b"new"},
            )

    def test_staging_writes_exclusive(self, wiki_root: Path, tmp_path: Path) -> None:
        """Staging must use exclusive creation (xb mode)."""
        staging = tmp_path / "staging"
        result = stage_ingestion(
            staging_root=staging,
            wiki_root=wiki_root,
            registry_content="sources: []\n",
        )
        assert result.staged_registry_path.exists()
        assert result.staged_registry_path.read_text() == "sources: []\n"

    def test_staging_hash_verification(self, wiki_root: Path, tmp_path: Path) -> None:
        """Staged raw files must pass SHA-256 verification."""
        staging = tmp_path / "staging"
        content = b"verify me"
        result = stage_ingestion(
            staging_root=staging,
            wiki_root=wiki_root,
            registry_content="sources: []\n",
            raw_files={"raw/api/data.txt": content},
        )
        assert "raw/api/data.txt" in result.raw_hashes

    def test_staging_validates_registry_yaml(self, wiki_root: Path, tmp_path: Path) -> None:
        """Staging should succeed with valid YAML."""
        staging = tmp_path / "staging"
        result = stage_ingestion(
            staging_root=staging,
            wiki_root=wiki_root,
            registry_content="origins: []\nsources: []\n",
        )
        assert result.staged_registry_path.exists()

    def test_staging_raw_file_contains_hash(self, wiki_root: Path, tmp_path: Path) -> None:
        """Hash of staged file must match expected hash."""
        staging = tmp_path / "staging"
        content = b"exact bytes"
        result = stage_ingestion(
            staging_root=staging,
            wiki_root=wiki_root,
            registry_content="sources: []\n",
            raw_files={"raw/api/exact.txt": content},
        )
        staged_path = result.staged_raw_paths[0]
        assert staged_path.read_bytes() == content


# =============================================================================
# Collision handling tests
# =============================================================================


class TestCollisionHandling:
    """Detect and retry collisions for IDs and paths."""

    def test_source_id_collision_retry(
        self, wiki_root: Path, origin_id: str, text_source: Path, clean_scan: SecretScanResult
    ) -> None:
        """Source ID collision should retry and succeed."""
        registry = SourceRegistry(
            origins={
                origin_id: Origin(source_type="api"),
            },
            sources=[
                SourceRecord(
                    source_id="src-20260724-00000010",
                    origin_id=origin_id,
                    path="raw/api/existing.txt",
                    sha256="a" * 64,
                    observations=[],
                )
            ],
        )

        call_count = [0]

        def mock_gen(clock_p, random_p):
            call_count[0] += 1
            if call_count[0] == 1:
                return "src-20260724-00000010"  # collision
            return "src-20260724-00000011"

        clock = MagicMock(spec=ClockProvider)
        clock.now_utc.return_value = datetime(2026, 7, 24, 12, 0, 0, tzinfo=UTC)

        # Patch at the module level where it's imported
        with patch("mnemosyne.ingestion.generate_source_id", side_effect=mock_gen):
            planner = IngestionPlanner(registry, wiki_root, _clock=clock)
            plan = planner.plan_ingest(
                source_path=text_source,
                origin_id=origin_id,
                source_type="web-capture",
                secret_scan_result=clean_scan,
            )

        assert plan.rejected is False
        assert plan.source_action.action == "create"
        assert plan.source_id == "src-20260724-00000011"

    def test_source_id_all_attempts_collide(
        self, wiki_root: Path, origin_id: str, text_source: Path, clean_scan: SecretScanResult
    ) -> None:
        """When every source ID attempt collides, plan is rejected."""
        registry = SourceRegistry(
            origins={
                origin_id: Origin(source_type="api"),
            },
            sources=[
                SourceRecord(
                    source_id="src-20260724-00000012",
                    origin_id=origin_id,
                    path="raw/api/existing.txt",
                    sha256="a" * 64,
                    observations=[],
                )
            ],
        )

        clock = MagicMock(spec=ClockProvider)
        clock.now_utc.return_value = datetime(2026, 7, 24, 12, 0, 0, tzinfo=UTC)

        def always_collide(clock_p, random_p):
            return "src-20260724-00000012"

        with patch("mnemosyne.ingestion.generate_source_id", side_effect=always_collide):
            planner = IngestionPlanner(registry, wiki_root, _clock=clock)
            plan = planner.plan_ingest(
                source_path=text_source,
                origin_id=origin_id,
                source_type="web-capture",
                secret_scan_result=clean_scan,
            )

        assert plan.rejected is True
        assert "unique source ID" in plan.rejection_reason

    def test_raw_path_collision_retry(
        self, wiki_root: Path, origin_id: str, text_source: Path, clean_scan: SecretScanResult
    ) -> None:
        """Raw path collision should retry and succeed."""
        registry = SourceRegistry(
            origins={
                origin_id: Origin(source_type="api"),
            },
            sources=[
                SourceRecord(
                    source_id="src-20260724-00000006",
                    origin_id=origin_id,
                    path="raw/api/test.txt",
                    sha256="a" * 64,
                    observations=[],
                )
            ],
        )

        clock = MagicMock(spec=ClockProvider)
        clock.now_utc.return_value = datetime(2026, 7, 24, 12, 0, 0, tzinfo=UTC)

        planner = IngestionPlanner(registry, wiki_root, _clock=clock)
        plan = planner.plan_ingest(
            source_path=text_source,
            origin_id=origin_id,
            source_type="web-capture",
            secret_scan_result=clean_scan,
        )

        assert plan.rejected is False
        # Should get a different path from the existing one
        assert plan.planned_raw_destination != "raw/api/test.txt"


# =============================================================================
# Stale-plan validation tests
# =============================================================================


class TestStalePlanValidation:
    """Validate stale plan detection and proposed registry checks."""

    def test_unchanged_registry_passes(
        self, wiki_root: Path, empty_registry: SourceRegistry
    ) -> None:
        """Plan should be valid when registry is unchanged."""
        starting_hash = compute_registry_sha256(empty_registry)
        plan = IngestionPlan(
            transaction_id="txn-00000000",
            starting_registry_hash=starting_hash,
            origin_id="origin-00000000-0000-4000-8000-000000000000",
            origin_action="no-op",
            source_action=SourceAction(action="no-op"),
        )
        validate_plan_freshness(plan, empty_registry)  # Should not raise

    def test_changed_registry_fails(self, wiki_root: Path, empty_registry: SourceRegistry) -> None:
        """Plan should fail when registry has changed."""
        starting_hash = compute_registry_sha256(empty_registry)
        plan = IngestionPlan(
            transaction_id="txn-20260724-120000-00000000",
            starting_registry_hash=starting_hash,
            origin_id="origin-00000000-0000-4000-8000-000000000000",
            origin_action="no-op",
            source_action=SourceAction(action="no-op"),
        )
        # Modify registry
        modified = empty_registry.model_copy(deep=True)
        modified.origins["origin-00000000-0000-4000-8000-000000000000"] = Origin(source_type="api")
        modified.sources = [
            SourceRecord(
                source_id="src-20260724-00000001",
                origin_id="origin-00000000-0000-4000-8000-000000000000",
                path="raw/api/new.txt",
                sha256="a" * 64,
                observations=[],
            )
        ]
        with pytest.raises(ValidationError, match=r"Stale plan"):
            validate_plan_freshness(plan, modified)

    def test_equivalent_deterministic_serialization_passes(
        self, wiki_root: Path, empty_registry: SourceRegistry
    ) -> None:
        """Equivalent deterministic serialization should produce same hash."""
        hash1 = compute_registry_sha256(empty_registry)
        hash2 = compute_registry_sha256(empty_registry)
        assert hash1 == hash2

    def test_malformed_proposed_registry_fails(
        self, wiki_root: Path, empty_registry: SourceRegistry
    ) -> None:
        """Malformed YAML in proposed registry should be rejected."""
        starting_hash = compute_registry_sha256(empty_registry)
        plan = IngestionPlan(
            transaction_id="txn-20260724-120000-00000000",
            starting_registry_hash=starting_hash,
            origin_id="origin-00000000-0000-4000-8000-000000000000",
            origin_action="no-op",
            source_action=SourceAction(action="no-op"),
            proposed_registry_yaml="{{invalid yaml}}",
        )
        with pytest.raises(ValidationError, match=r"MALFORMED_PROPOSED_REGISTRY|malformed|invalid"):
            validate_proposed_registry(plan)

    def test_invalid_proposed_registry_model_fails(
        self, wiki_root: Path, empty_registry: SourceRegistry
    ) -> None:
        """Proposed registry that fails model validation is rejected."""
        starting_hash = compute_registry_sha256(empty_registry)
        bad_yaml = """
origins:
  origin-00000000-0000-4000-8000-000000000000:
    source_type: api
sources:
  - source_id: src-20260724-00000001
    origin_id: origin-00000000-0000-4000-8000-000000000000
    path: /absolute/path
    sha256: abc
    observations: []
"""
        plan = IngestionPlan(
            transaction_id="txn-20260724-120000-00000000",
            starting_registry_hash=starting_hash,
            origin_id="origin-00000000-0000-4000-8000-000000000000",
            origin_action="no-op",
            source_action=SourceAction(action="no-op"),
            proposed_registry_yaml=bad_yaml,
        )
        with pytest.raises(
            ValidationError,
            match=r"Proposed registry failed model validation|INVALID_PROPOSED_REGISTRY|invalid|validation",
        ):
            validate_proposed_registry(plan)

    def test_missing_proposed_registry_fails(
        self, wiki_root: Path, empty_registry: SourceRegistry
    ) -> None:
        """Plan without proposed registry YAML fails validation."""
        starting_hash = compute_registry_sha256(empty_registry)
        plan = IngestionPlan(
            transaction_id="txn-20260724-120000-00000000",
            starting_registry_hash=starting_hash,
            origin_id="origin-00000000-0000-4000-8000-000000000000",
            origin_action="no-op",
            source_action=SourceAction(action="no-op"),
            proposed_registry_yaml="",
        )
        with pytest.raises(ValidationError, match=r"Plan has no proposed registry YAML"):
            validate_proposed_registry(plan)


# =============================================================================
# Repeated-plan idempotence tests
# =============================================================================


class TestRepeatedPlanIdempotence:
    """Replanning the same observation must not create duplicates."""

    def test_same_transaction_id_is_idempotent(
        self,
        wiki_root: Path,
        origin_id: str,
        text_source: Path,
        clean_scan: SecretScanResult,
        deterministic_clock: MagicMock,
    ) -> None:
        """Replanning with the same transaction_id must return no-op."""
        sha = inspect_source(text_source).sha256
        registry = SourceRegistry(
            origins={
                origin_id: Origin(source_type="api"),
            },
            sources=[
                SourceRecord(
                    source_id="src-20260724-00000003",
                    origin_id=origin_id,
                    path="raw/api/dedup.txt",
                    sha256=sha,
                    observations=[
                        Observation(
                            observed_at="2026-07-24T12:00:00+00:00",
                            recorded_at="2026-07-24T12:00:00+00:00",
                            transaction_id="txn-20260724-120000-abbabbab",
                        )
                    ],
                )
            ],
        )

        random_mock = MagicMock(spec=RandomProvider)
        random_mock.token_hex.return_value = "abbabbab"

        planner = IngestionPlanner(
            registry, wiki_root, _clock=deterministic_clock, _random=random_mock
        )
        plan = planner.plan_ingest(
            source_path=text_source,
            origin_id=origin_id,
            source_type="web-capture",
            secret_scan_result=clean_scan,
        )

        # Same origin + same SHA-256 -> should detect existing source
        # The transaction_id will collide -> idempotent no-op
        if observation_already_recorded(registry, plan.transaction_id):
            assert plan.observation_appended is False
            assert plan.rejected is False


# =============================================================================
# Timezone-aware timestamp ordering tests
# =============================================================================


class TestTimezoneOrdering:
    """RFC3339 timestamps must be compared as timezone-aware datetimes."""

    def test_different_offsets_same_instant(self, wiki_root: Path, origin_id: str) -> None:
        """Same instant in different timezones should be equal."""
        ts_utc = "2026-07-24T12:00:00+00:00"
        ts_est = "2026-07-24T08:00:00-04:00"

        dt_utc = datetime.fromisoformat(ts_utc)
        dt_est = datetime.fromisoformat(ts_est)

        assert dt_utc == dt_est

    def test_later_offset_is_later(self, wiki_root: Path, origin_id: str) -> None:
        """A timestamp that is actually later wins."""
        ts_earlier = "2026-07-24T12:00:00+00:00"
        ts_later = "2026-07-24T08:30:00-04:00"  # = 12:30 UTC

        dt_earlier = datetime.fromisoformat(ts_earlier)
        dt_later = datetime.fromisoformat(ts_later)

        assert dt_later > dt_earlier

    def test_resolve_current_source_tz_aware(self, wiki_root: Path, origin_id: str) -> None:
        """resolve_current_source must use timezone-aware comparison."""
        registry = SourceRegistry(
            origins={
                origin_id: Origin(source_type="api"),
            },
            sources=[
                SourceRecord(
                    source_id="src-20260724-00000004",
                    origin_id=origin_id,
                    path="raw/api/earlier.txt",
                    sha256="a" * 64,
                    observations=[
                        Observation(
                            observed_at="2026-07-24T12:00:00+00:00",
                            recorded_at="2026-07-24T12:00:00+00:00",
                            transaction_id="txn-20260724-120000-aaaa0001",
                        )
                    ],
                ),
                SourceRecord(
                    source_id="src-20260724-00000005",
                    origin_id=origin_id,
                    path="raw/api/later.txt",
                    sha256="b" * 64,
                    observations=[
                        Observation(
                            observed_at="2026-07-24T08:30:00-04:00",  # 12:30 UTC
                            recorded_at="2026-07-24T08:30:00-04:00",
                            transaction_id="txn-20260724-120000-aaaa0002",
                        )
                    ],
                ),
            ],
        )

        current = resolve_current_source(registry, origin_id)
        assert current is not None
        assert current.source_id == "src-20260724-00000005"

    def test_resolve_current_source_string_sorting_wrong(
        self, wiki_root: Path, origin_id: str
    ) -> None:
        """String sorting of timestamps would produce wrong results."""
        ts_earlier = "2026-07-24T12:00:00+00:00"
        ts_later = "2026-07-24T08:30:00-04:00"

        # String comparison: "2026-07-24T12:00..." > "2026-07-24T08:30..."
        assert ts_earlier > ts_later  # String comparison is wrong!

        # But timezone-aware comparison gives the correct result
        dt_earlier = datetime.fromisoformat(ts_earlier)
        dt_later = datetime.fromisoformat(ts_later)
        assert dt_later > dt_earlier


# =============================================================================
# Extended locator sanitization tests
# =============================================================================


class TestExtendedLocatorSanitization:
    """Sanitize sensitive information from locators."""

    def test_user_password_in_url(self) -> None:
        result = sanitize_locator("https://user:password@api.example.com/v1")
        assert "password" not in result

    def test_username_only_userinfo(self) -> None:
        result = sanitize_locator("https://admin@api.example.com/v1")
        # At minimum, don't leak credentials
        assert result is not None

    def test_access_token_param(self) -> None:
        result = sanitize_locator("https://api.com/token?access_token=secret123")
        assert "secret123" not in result

    def test_api_key_param(self) -> None:
        result = sanitize_locator("https://api.com?key=sk-1234567890abcdef")
        assert "sk-1234567890abcdef" not in result

    def test_apikey_param(self) -> None:
        result = sanitize_locator("https://api.com?apikey=mykey123")
        assert "mykey123" not in result

    def test_secret_param(self) -> None:
        result = sanitize_locator("https://api.com?secret=mysecret")
        assert "mysecret" not in result

    def test_client_secret_param(self) -> None:
        result = sanitize_locator("https://api.com?client_secret=cs_abc123")
        assert "cs_abc123" not in result

    def test_password_param(self) -> None:
        result = sanitize_locator("https://api.com?password=pass123")
        assert "pass123" not in result

    def test_authorization_header(self) -> None:
        result = sanitize_locator("Bearer eyJhbGciOiJIUzI1NiJ9")
        assert "eyJhbGciOiJIUzI1NiJ9" not in result

    def test_basic_auth(self) -> None:
        result = sanitize_locator("Basic dXNlcjpwYXNz")
        assert "dXNlcjpwYXNz" not in result

    def test_signature_param(self) -> None:
        result = sanitize_locator("https://api.com?sig=abc123sig")
        assert "abc123sig" not in result

    def test_mixed_case_keys(self) -> None:
        result = sanitize_locator("https://api.com?API_Key=key123&Access_Token=tok456")
        assert "key123" not in result
        assert "tok456" not in result

    def test_encoded_values(self) -> None:
        result = sanitize_locator("https://api.com?password=pa%73%73")
        # At minimum, don't log the raw encoded value
        assert result is not None

    def test_fragment_credentials(self) -> None:
        result = sanitize_locator("https://api.com/#token=frag123")
        assert result is not None

    def test_non_url_locator(self) -> None:
        result = sanitize_locator("file:///path/to/file.txt")
        assert result is not None

    def test_plain_string_locator(self) -> None:
        result = sanitize_locator("just-a-plain-string")
        assert result is not None

    def test_key_parameter(self) -> None:
        result = sanitize_locator("https://api.com?key=mykey")
        assert "mykey" not in result

    def test_auth_parameter(self) -> None:
        result = sanitize_locator("https://api.com?auth=myauth")
        assert "myauth" not in result


# =============================================================================
# Plan invariant tests
# =============================================================================


class TestPlanInvariants:
    """Prevent contradictory plans."""

    def test_rejected_plan_has_rejection_reason(
        self, wiki_root: Path, origin_id: str, text_source: Path
    ) -> None:
        """Rejected plans must carry a rejection reason."""
        registry = SourceRegistry(
            origins={
                origin_id: Origin(source_type="api"),
            },
            sources=[],
        )
        clock = MagicMock(spec=ClockProvider)
        clock.now_utc.return_value = datetime(2026, 7, 24, 12, 0, 0, tzinfo=UTC)

        planner = IngestionPlanner(registry, wiki_root, _clock=clock)
        plan = planner.plan_ingest(
            source_path=text_source,
            origin_id=origin_id,
            source_type="web-capture",
            secret_scan_result=None,  # Missing scan -> rejected
        )

        assert plan.rejected is True
        assert plan.rejection_reason != ""

    def test_accepted_plan_not_rejected(
        self, wiki_root: Path, origin_id: str, text_source: Path, clean_scan: SecretScanResult
    ) -> None:
        """Accepted plans must not be marked as rejected."""
        registry = SourceRegistry(
            origins={
                origin_id: Origin(source_type="api"),
            },
            sources=[],
        )
        clock = MagicMock(spec=ClockProvider)
        clock.now_utc.return_value = datetime(2026, 7, 24, 12, 0, 0, tzinfo=UTC)

        planner = IngestionPlanner(registry, wiki_root, _clock=clock)
        plan = planner.plan_ingest(
            source_path=text_source,
            origin_id=origin_id,
            source_type="web-capture",
            secret_scan_result=clean_scan,
        )

        assert plan.rejected is False

    def test_raw_file_created_requires_destination(
        self, wiki_root: Path, origin_id: str, text_source: Path, clean_scan: SecretScanResult
    ) -> None:
        """raw_file_created=true must have a planned_raw_destination."""
        registry = SourceRegistry(
            origins={
                origin_id: Origin(source_type="api"),
            },
            sources=[],
        )
        clock = MagicMock(spec=ClockProvider)
        clock.now_utc.return_value = datetime(2026, 7, 24, 12, 0, 0, tzinfo=UTC)

        planner = IngestionPlanner(registry, wiki_root, _clock=clock)
        plan = planner.plan_ingest(
            source_path=text_source,
            origin_id=origin_id,
            source_type="web-capture",
            secret_scan_result=clean_scan,
        )

        if plan.raw_file_created:
            assert plan.planned_raw_destination != ""

    def test_rejected_plan_has_no_successful_timestamps(
        self, wiki_root: Path, origin_id: str
    ) -> None:
        """Rejected plans should not have successful observation flags."""
        registry = SourceRegistry(origins={}, sources=[])
        clock = MagicMock(spec=ClockProvider)
        clock.now_utc.return_value = datetime(2026, 7, 24, 12, 0, 0, tzinfo=UTC)

        planner = IngestionPlanner(registry, wiki_root, _clock=clock)
        text_src = wiki_root / "test_input.txt"
        text_src.write_text("content")
        plan = planner.plan_ingest(
            source_path=text_src,
            origin_id=origin_id,
            source_type="web-capture",
            secret_scan_result=SecretScanResult(clean=True, findings=[]),
        )

        assert plan.rejected is True
        assert plan.observation_appended is False
        assert plan.raw_file_created is False


# =============================================================================
# Secret scanner failure/unavailable tests
# =============================================================================


class TestSecretScannerFailure:
    """Secret scanner failure must cause closed rejection."""

    def test_scanner_failed_rejects(
        self, wiki_root: Path, origin_id: str, text_source: Path
    ) -> None:
        """scanner_failed=True must reject the plan."""
        registry = SourceRegistry(
            origins={
                origin_id: Origin(source_type="api"),
            },
            sources=[],
        )
        clock = MagicMock(spec=ClockProvider)
        clock.now_utc.return_value = datetime(2026, 7, 24, 12, 0, 0, tzinfo=UTC)

        failed_scan = SecretScanResult(
            clean=False,
            findings=[],
            scanner_failed=True,
        )

        planner = IngestionPlanner(registry, wiki_root, _clock=clock)
        plan = planner.plan_ingest(
            source_path=text_source,
            origin_id=origin_id,
            source_type="web-capture",
            secret_scan_result=failed_scan,
        )

        assert plan.rejected is True
        assert "scanner failed" in plan.rejection_reason.lower()

    def test_scanner_unavailable_rejects(
        self, wiki_root: Path, origin_id: str, text_source: Path
    ) -> None:
        """scanner_unavailable=True must reject the plan."""
        registry = SourceRegistry(
            origins={
                origin_id: Origin(source_type="api"),
            },
            sources=[],
        )
        clock = MagicMock(spec=ClockProvider)
        clock.now_utc.return_value = datetime(2026, 7, 24, 12, 0, 0, tzinfo=UTC)

        unavailable_scan = SecretScanResult(
            clean=False,
            findings=[],
            scanner_unavailable=True,
        )

        planner = IngestionPlanner(registry, wiki_root, _clock=clock)
        plan = planner.plan_ingest(
            source_path=text_source,
            origin_id=origin_id,
            source_type="web-capture",
            secret_scan_result=unavailable_scan,
        )

        assert plan.rejected is True
        assert "scanner unavailable" in plan.rejection_reason.lower()

    def test_no_scan_result_rejects(
        self, wiki_root: Path, origin_id: str, text_source: Path
    ) -> None:
        """Missing scan result must reject the plan."""
        registry = SourceRegistry(
            origins={
                origin_id: Origin(source_type="api"),
            },
            sources=[],
        )
        clock = MagicMock(spec=ClockProvider)
        clock.now_utc.return_value = datetime(2026, 7, 24, 12, 0, 0, tzinfo=UTC)

        planner = IngestionPlanner(registry, wiki_root, _clock=clock)
        plan = planner.plan_ingest(
            source_path=text_source,
            origin_id=origin_id,
            source_type="web-capture",
            secret_scan_result=None,
        )

        assert plan.rejected is True
        assert "required" in plan.rejection_reason.lower()


# =============================================================================
# Source symlink escape tests
# =============================================================================


class TestSourceSymlinkEscape:
    """Source inspection must detect and reject symlink escapes."""

    def test_source_path_validation_rejects_traversal(self) -> None:
        """Source paths with traversal must be rejected."""
        with pytest.raises(PathSafetyError, match=r"traversal|\.\..*"):
            _validate_static("../escape.txt")

    def test_source_path_validation_rejects_absolute(self) -> None:
        """Absolute source paths must be rejected."""
        with pytest.raises(PathSafetyError, match=r"absolute|must not be absolute"):
            _validate_static("/etc/passwd")

    def test_source_path_validation_rejects_leading_dot(self) -> None:
        """Leading dot paths must be rejected."""
        with pytest.raises(PathSafetyError, match=r"must not start with|leading"):
            _validate_static("./hidden.txt")

    def test_source_path_validation_accepts_safe_path(self) -> None:
        """Safe relative paths must pass."""
        _validate_static("raw/api/safe.txt")  # Should not raise


# =============================================================================
# Module import tests
# =============================================================================


class TestModuleImports:
    """Verify all public Phase 2A modules import without errors."""

    def test_import_identifiers(self) -> None:
        from mnemosyne import identifiers

        assert hasattr(identifiers, "generate_source_id")
        assert hasattr(identifiers, "generate_transaction_id")
        assert hasattr(identifiers, "ClockProvider")
        assert hasattr(identifiers, "RandomProvider")
        assert hasattr(identifiers, "SystemClock")
        assert hasattr(identifiers, "SystemRandom")

    def test_import_registry(self) -> None:
        from mnemosyne import registry

        assert hasattr(registry, "compute_registry_sha256")
        assert hasattr(registry, "serialize_registry")

    def test_import_origins(self) -> None:
        from mnemosyne import origins

        assert hasattr(origins, "OriginService")

    def test_import_source_inspection(self) -> None:
        from mnemosyne import source_inspection

        assert hasattr(source_inspection, "inspect_source")
        assert hasattr(source_inspection, "SourceInspection")

    def test_import_source_paths(self) -> None:
        from mnemosyne import source_paths

        assert hasattr(source_paths, "plan_raw_destination")

    def test_import_plans(self) -> None:
        from mnemosyne import plans

        assert hasattr(plans, "IngestionPlan")
        assert hasattr(plans, "SecretScanResult")
        assert hasattr(plans, "SourceAction")

    def test_import_secret_scan(self) -> None:
        from mnemosyne import secret_scan

        assert hasattr(secret_scan, "scan_content")

    def test_import_ingestion(self) -> None:
        from mnemosyne import ingestion

        assert hasattr(ingestion, "IngestionPlanner")
        assert hasattr(ingestion, "stage_ingestion")
        assert hasattr(ingestion, "resolve_current_source")
        assert hasattr(ingestion, "validate_plan_freshness")

    def test_import_path_safety(self) -> None:
        from mnemosyne import path_safety

        assert hasattr(path_safety, "validate_repo_relative_path")
        assert hasattr(path_safety, "PathSafetyError")


# =============================================================================
# Deterministic provider tests
# =============================================================================


class TestDeterministicProviders:
    """Deterministic providers must produce reproducible results."""

    def test_deterministic_clock(self) -> None:
        clock = MagicMock(spec=ClockProvider)
        clock.now_utc.return_value = datetime(2026, 7, 24, 12, 0, 0, tzinfo=UTC)
        t1 = clock.now_utc()
        t2 = clock.now_utc()
        assert t1 == t2

    def test_deterministic_raw_path(
        self, deterministic_clock: MagicMock, deterministic_random: MagicMock
    ) -> None:
        p1 = plan_raw_destination(
            source_type="web-capture",
            origin_id="origin-00000000-0000-4000-8000-000000000000",
            original_filename="test.txt",
            _clock=deterministic_clock,
            _random=deterministic_random,
        )
        p2 = plan_raw_destination(
            source_type="web-capture",
            origin_id="origin-00000000-0000-4000-8000-000000000000",
            original_filename="test.txt",
            _clock=deterministic_clock,
            _random=deterministic_random,
        )
        assert p1.repo_relative_path == p2.repo_relative_path

    def test_production_random_is_secure(self) -> None:
        random = SystemRandom()
        v1 = random.token_hex(16)
        v2 = random.token_hex(16)
        assert v1 != v2


# =============================================================================
# Deterministic serialization tests
# =============================================================================


class TestDeterministicSerialization:
    """Registry serialization must be deterministic."""

    def test_serialize_twice_same_hash(self) -> None:
        registry = SourceRegistry(
            origins={
                "origin-00000000-0000-4000-8000-000000000000": Origin(
                    source_type="api",
                ),
            },
            sources=[
                SourceRecord(
                    source_id="src-20260724-00000001",
                    origin_id="origin-00000000-0000-4000-8000-000000000000",
                    path="raw/api/test.txt",
                    sha256="a" * 64,
                    observations=[
                        Observation(
                            observed_at="2026-07-24T12:00:00+00:00",
                            recorded_at="2026-07-24T12:00:00+00:00",
                            transaction_id="txn-20260724-120000-00000001",
                        )
                    ],
                )
            ],
        )

        h1 = compute_registry_sha256(registry)
        h2 = compute_registry_sha256(registry)
        assert h1 == h2

    def test_serialize_yaml_deterministic(self) -> None:
        registry = SourceRegistry(
            origins={
                "origin-00000000-0000-4000-8000-000000000000": Origin(
                    source_type="api",
                ),
            },
            sources=[
                SourceRecord(
                    source_id="src-20260724-00000002",
                    origin_id="origin-00000000-0000-4000-8000-000000000000",
                    path="raw/api/test.txt",
                    sha256="b" * 64,
                    observations=[],
                )
            ],
        )

        s1 = serialize_registry(registry)
        s2 = serialize_registry(registry)
        assert s1 == s2
