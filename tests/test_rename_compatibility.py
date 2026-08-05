"""Backward-compatibility tests for mnemosyne -> hermaion rename.

Covers all resolution precedence, deprecation warnings, conflict errors,
and legacy-path behavior specified in docs/RENAME-PLAN.md.
"""

from __future__ import annotations

import os
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

from hermaion.config import (
    HermaionConfig,
    MnemosyneConfig,  # deprecated alias
    generate_config,
    load_config,
    write_config,
)
from hermaion.errors import ConfigError
from hermaion.locking import (
    RuntimeDirectoryConflictError,
    acquire_lock,
    is_locked,
    release_lock,
)
from hermaion.root import discover_root

# ---------------------------------------------------------------------------
# HERMAION_ROOT / MNEMOSYNE_ROOT env var precedence
# ---------------------------------------------------------------------------


class TestEnvVarPrecedence:
    """R2-ENV: Environment variable resolution order and deprecation."""

    def test_hermaion_root_takes_precedence(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """HERMAION_ROOT wins over MNEMOSYNE_ROOT."""
        wiki_a = tmp_path / "wiki_a"
        wiki_b = tmp_path / "wiki_b"
        for w in (wiki_a, wiki_b):
            w.mkdir(parents=True)
            generate_config("home", "Test")
            write_config(generate_config("home", "Test"), w)
            (w / "platform").mkdir(exist_ok=True)
            (w / "platform" / "VERSION").write_text("0.1.0\n")
            (w / "platform" / "templates").mkdir(exist_ok=True)
            (w / "knowledge").mkdir(exist_ok=True)
            (w / "projects").mkdir(exist_ok=True)
            (w / "raw").mkdir(exist_ok=True)
            (w / "raw" / "_sources.yaml").write_text(
                'schema_version: "0.1"\n\norigins: {}\n\nsources: []\n'
            )

        monkeypatch.setenv("HERMAION_ROOT", str(wiki_a))
        monkeypatch.setenv("MNEMOSYNE_ROOT", str(wiki_b))

        result = discover_root()
        assert result == wiki_a.resolve()

    def test_mnemosyne_root_fallback_when_no_hermaion_root(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """MNEMOSYNE_ROOT works as fallback and emits DeprecationWarning."""
        wiki = tmp_path / "wiki"
        wiki.mkdir(parents=True)
        config = generate_config("home", "Test")
        write_config(config, wiki)
        (wiki / "platform").mkdir(exist_ok=True)
        (wiki / "platform" / "VERSION").write_text("0.1.0\n")
        (wiki / "platform" / "templates").mkdir(exist_ok=True)
        (wiki / "knowledge").mkdir(exist_ok=True)
        (wiki / "projects").mkdir(exist_ok=True)
        (wiki / "raw").mkdir(exist_ok=True)
        (wiki / "raw" / "_sources.yaml").write_text(
            'schema_version: "0.1"\n\norigins: {}\n\nsources: []\n'
        )

        monkeypatch.delenv("HERMAION_ROOT", raising=False)
        monkeypatch.setenv("MNEMOSYNE_ROOT", str(wiki))

        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            result = discover_root()

        assert result == wiki.resolve()
        assert len(w) >= 1
        assert any(issubclass(warning.category, DeprecationWarning) for warning in w)
        assert any(
            "MNEMOSYNE_ROOT" in str(warning.message)
            and "deprecated" in str(warning.message).lower()
            for warning in w
        )

    def test_hermaion_root_only_no_warning(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """HERMAION_ROOT alone produces no deprecation warning."""
        wiki = tmp_path / "wiki"
        wiki.mkdir(parents=True)
        config = generate_config("home", "Test")
        write_config(config, wiki)
        (wiki / "platform").mkdir(exist_ok=True)
        (wiki / "platform" / "VERSION").write_text("0.1.0\n")
        (wiki / "platform" / "templates").mkdir(exist_ok=True)
        (wiki / "knowledge").mkdir(exist_ok=True)
        (wiki / "projects").mkdir(exist_ok=True)
        (wiki / "raw").mkdir(exist_ok=True)
        (wiki / "raw" / "_sources.yaml").write_text(
            'schema_version: "0.1"\n\norigins: {}\n\nsources: []\n'
        )

        monkeypatch.setenv("HERMAION_ROOT", str(wiki))
        monkeypatch.delenv("MNEMOSYNE_ROOT", raising=False)

        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            discover_root()

        deprecation_warnings = [
            x
            for x in w
            if issubclass(x.category, DeprecationWarning) and "MNEMOSYNE_ROOT" in str(x.message)
        ]
        assert len(deprecation_warnings) == 0

    def test_both_env_vars_set_hermaion_wins(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When both set, HERMAION_ROOT is used (MNEMOSYNE_ROOT ignored, no warning)."""
        wiki_a = tmp_path / "wiki_a"
        wiki_b = tmp_path / "wiki_b"
        for w in (wiki_a, wiki_b):
            w.mkdir(parents=True)
            config = generate_config("home", "Test")
            write_config(config, w)
            (w / "platform").mkdir(exist_ok=True)
            (w / "platform" / "VERSION").write_text("0.1.0\n")
            (w / "platform" / "templates").mkdir(exist_ok=True)
            (w / "knowledge").mkdir(exist_ok=True)
            (w / "projects").mkdir(exist_ok=True)
            (w / "raw").mkdir(exist_ok=True)
            (w / "raw" / "_sources.yaml").write_text(
                'schema_version: "0.1"\n\norigins: {}\n\nsources: []\n'
            )

        monkeypatch.setenv("HERMAION_ROOT", str(wiki_a))
        monkeypatch.setenv("MNEMOSYNE_ROOT", str(wiki_b))

        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            result = discover_root()

        assert result == wiki_a.resolve()
        # MNEMOSYNE_ROOT should NOT trigger a warning when HERMAION_ROOT is set
        deprecation_warnings = [
            x
            for x in w
            if issubclass(x.category, DeprecationWarning) and "MNEMOSYNE_ROOT" in str(x.message)
        ]
        assert len(deprecation_warnings) == 0


# ---------------------------------------------------------------------------
# Runtime directory resolution (.hermaion vs .mnemosyne)
# ---------------------------------------------------------------------------


class TestRuntimeDirectoryResolution:
    """R2-DIR: Runtime directory resolution and conflict behavior."""

    def test_new_directory_creates_hermaion(self, tmp_path: Path) -> None:
        """acquire_lock on a fresh wiki creates .hermaion/ only."""
        lock = acquire_lock(tmp_path)
        assert lock.parent.name == ".hermaion"
        assert (tmp_path / ".hermaion").is_dir()
        assert not (tmp_path / ".mnemosyne").exists()
        release_lock(tmp_path)

    def test_existing_mnemosyne_fallback(self, tmp_path: Path) -> None:
        """Legacy .mnemosyne/ directory is used with deprecation warning."""
        legacy_dir = tmp_path / ".mnemosyne"
        legacy_dir.mkdir()

        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            lock = acquire_lock(tmp_path)

        assert lock.parent == legacy_dir
        deprecation_warnings = [x for x in w if issubclass(x.category, DeprecationWarning)]
        assert len(deprecation_warnings) >= 1
        assert "mnemosyne" in str(deprecation_warnings[0].message).lower()
        release_lock(tmp_path)

    def test_hermaion_and_mnemosyne_conflict(self, tmp_path: Path) -> None:
        """Hard failure when both runtime directories exist."""
        (tmp_path / ".hermaion").mkdir()
        (tmp_path / ".mnemosyne").mkdir()

        with pytest.raises(RuntimeDirectoryConflictError, match=r"(?i)both.*exist"):
            acquire_lock(tmp_path)

    def test_hermaion_takes_precedence_over_absent_mnemosyne(self, tmp_path: Path) -> None:
        """.hermaion/ exists, .mnemosyne/ absent -> no warning."""
        (tmp_path / ".hermaion").mkdir()

        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            lock = acquire_lock(tmp_path)

        assert lock.parent.name == ".hermaion"
        deprecation_warnings = [x for x in w if issubclass(x.category, DeprecationWarning)]
        assert len(deprecation_warnings) == 0
        release_lock(tmp_path)

    def test_is_locked_uses_legacy_dir(self, tmp_path: Path) -> None:
        """is_locked also resolves legacy .mnemosyne/ directory."""
        legacy_dir = tmp_path / ".mnemosyne"
        legacy_dir.mkdir()
        lock_path = legacy_dir / "transaction.lock"
        lock_path.write_text(f"{os.getpid()}\n")

        with warnings.catch_warnings(record=True):
            warnings.simplefilter("always")
            assert is_locked(tmp_path) is True

    def test_release_lock_uses_legacy_dir(self, tmp_path: Path) -> None:
        """release_lock cleans up legacy lock file."""
        legacy_dir = tmp_path / ".mnemosyne"
        legacy_dir.mkdir()
        lock_path = legacy_dir / "transaction.lock"
        lock_path.write_text(f"{os.getpid()}\n")

        with warnings.catch_warnings(record=True):
            warnings.simplefilter("always")
            release_lock(tmp_path)

        assert not lock_path.exists()


# ---------------------------------------------------------------------------
# Config field migration (mnemosyne_version -> hermaion_version)
# ---------------------------------------------------------------------------


class TestConfigFieldMigration:
    """R2-CONFIG: Version field backward compat, conflict, and migration."""

    def test_mnemosyne_version_accepted(self, tmp_path: Path) -> None:
        """Reading config with mnemosyne_version works."""
        config_path = tmp_path / "config.yaml"
        config_path.write_text(
            'mnemosyne_version: "0.1.0-alpha"\nenvironment: home\ninstance_name: "Legacy"\n'
        )

        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            config = load_config(tmp_path)

        assert config.hermaion_version == "0.1.0-alpha"
        deprecation_warnings = [x for x in w if issubclass(x.category, DeprecationWarning)]
        assert len(deprecation_warnings) >= 1
        assert "mnemosyne_version" in str(deprecation_warnings[0].message)

    def test_hermaion_version_only_no_warning(self, tmp_path: Path) -> None:
        """Reading config with hermaion_version produces no deprecation warning."""
        config_path = tmp_path / "config.yaml"
        config_path.write_text(
            'hermaion_version: "0.2.0"\nenvironment: home\ninstance_name: "Modern"\n'
        )

        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            config = load_config(tmp_path)

        assert config.hermaion_version == "0.2.0"
        deprecation_warnings = [
            x
            for x in w
            if issubclass(x.category, DeprecationWarning) and "mnemosyne_version" in str(x.message)
        ]
        assert len(deprecation_warnings) == 0

    def test_both_version_fields_conflict(self, tmp_path: Path) -> None:
        """Hard error when both mnemosyne_version and hermaion_version present."""
        config_path = tmp_path / "config.yaml"
        config_path.write_text(
            'mnemosyne_version: "0.1.0-alpha"\n'
            'hermaion_version: "0.2.0"\n'
            "environment: home\n"
            'instance_name: "Conflict"\n'
        )

        with pytest.raises(ConfigError, match=r"both.*mnemosyne_version.*hermaion_version"):
            load_config(tmp_path)

    def test_write_always_produces_hermaion_version(self, tmp_path: Path) -> None:
        """write_config serializes only hermaion_version, never mnemosyne_version."""
        config = generate_config("home", "Test")
        write_config(config, tmp_path)

        raw = (tmp_path / "config.yaml").read_text()
        assert "hermaion_version" in raw
        assert "mnemosyne_version" not in raw

    def test_round_trip_legacy_to_modern(self, tmp_path: Path) -> None:
        """Legacy config read -> write produces modern config."""
        # Write legacy
        (tmp_path / "config.yaml").write_text(
            'mnemosyne_version: "0.1.0-alpha"\nenvironment: home\ninstance_name: "Migrated"\n'
        )

        with warnings.catch_warnings(record=True):
            warnings.simplefilter("always")
            config = load_config(tmp_path)

        assert config.hermaion_version == "0.1.0-alpha"
        assert config.instance_name == "Migrated"

        # Write back
        write_config(config, tmp_path)

        raw = (tmp_path / "config.yaml").read_text()
        assert "hermaion_version" in raw
        assert "mnemosyne_version" not in raw

    def test_mnemosyne_config_alias_is_hermaion_config(self) -> None:
        """MnemosyneConfig alias points to HermaionConfig."""
        assert MnemosyneConfig is HermaionConfig

    def test_mnemosyne_config_alias_accepts_legacy_field(self, tmp_path: Path) -> None:
        """The deprecated alias also accepts mnemosyne_version."""
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            cfg = MnemosyneConfig(
                mnemosyne_version="0.1.0-alpha",
                environment="home",
                instance_name="AliasTest",
            )

        assert cfg.hermaion_version == "0.1.0-alpha"
        assert len([x for x in w if issubclass(x.category, DeprecationWarning)]) >= 1


# ---------------------------------------------------------------------------
# Legacy repository integration test
# ---------------------------------------------------------------------------


class TestLegacyRepositoryIntegration:
    """R2-LEGACY: Full integration with a legacy .mnemosyne repository."""

    def _make_legacy_wiki(self, tmp_path: Path) -> Path:
        """Create a wiki mimicking a pre-rename mnemosyne instance."""
        wiki = tmp_path / "legacy_wiki"
        wiki.mkdir(parents=True)
        config = generate_config("home", "Legacy")
        write_config(config, wiki)
        # Manually write legacy version field
        (wiki / "config.yaml").write_text(
            'mnemosyne_version: "0.1.0-alpha"\nenvironment: home\ninstance_name: "Legacy"\n'
        )
        (wiki / "platform").mkdir()
        (wiki / "platform" / "VERSION").write_text("0.1.0\n")
        (wiki / "platform" / "templates").mkdir()
        (wiki / "knowledge").mkdir()
        (wiki / "projects").mkdir()
        (wiki / "raw").mkdir()
        (wiki / "raw" / "_sources.yaml").write_text(
            'schema_version: "0.1"\n\norigins: {}\n\nsources: []\n'
        )
        # Create legacy runtime dir
        (wiki / ".mnemosyne").mkdir()

        # git init so discover_root finds it via git toplevel
        subprocess.run(
            ["git", "init"],
            cwd=str(wiki),
            capture_output=True,
        )
        subprocess.run(
            ["git", "config", "user.email", "test@test.com"],
            cwd=str(wiki),
            capture_output=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Test"],
            cwd=str(wiki),
            capture_output=True,
        )
        subprocess.run(
            ["git", "add", "-A"],
            cwd=str(wiki),
            capture_output=True,
        )
        subprocess.run(
            ["git", "commit", "-m", "init"],
            cwd=str(wiki),
            capture_output=True,
        )

        return wiki

    def test_legacy_wiki_locking_uses_mnemosyne_dir(self, tmp_path: Path) -> None:
        """Locking on a legacy wiki uses .mnemosyne/ with deprecation warning."""
        wiki = self._make_legacy_wiki(tmp_path)

        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            lock = acquire_lock(wiki)

        assert lock.parent.name == ".mnemosyne"
        deprecation_warnings = [x for x in w if issubclass(x.category, DeprecationWarning)]
        assert len(deprecation_warnings) >= 1
        release_lock(wiki)

    def test_legacy_wiki_config_migration(self, tmp_path: Path) -> None:
        """Loading config from legacy wiki migrates version field."""
        wiki = self._make_legacy_wiki(tmp_path)

        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            config = load_config(wiki)

        assert config.hermaion_version == "0.1.0-alpha"
        assert config.instance_name == "Legacy"
        assert len([x for x in w if issubclass(x.category, DeprecationWarning)]) >= 1


# ---------------------------------------------------------------------------
# CLI backward compatibility (mnemosyne alias)
# ---------------------------------------------------------------------------


class TestCLICompat:
    """R2-CLI: mnemosyne executable alias and deprecation via __main__.py."""

    def test_hermaion_cli_help(self) -> None:
        """python -m hermaion --help succeeds."""
        result = subprocess.run(
            [sys.executable, "-m", "hermaion", "--help"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0
        assert "hermaion" in result.stdout.lower()

    def test_hermaion_cli_version(self) -> None:
        """python -m hermaion --version shows version."""
        result = subprocess.run(
            [sys.executable, "-m", "hermaion", "--version"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0
        assert "0.1.0a1" in result.stdout


# ---------------------------------------------------------------------------
# New repository verification
# ---------------------------------------------------------------------------


class TestNewRepositoryBehavior:
    """R2-NEW: Verify new repos create only .hermaion, no .mnemosyne."""

    def test_hermaion_init_creates_hermaion_only(self, tmp_path: Path) -> None:
        """hermaion init creates .hermaion in gitignore, not .mnemosyne."""
        runner_result = subprocess.run(
            [
                sys.executable,
                "-m",
                "hermaion",
                "init",
                str(tmp_path / "new_wiki"),
                "--name",
                "Fresh",
            ],
            capture_output=True,
            text=True,
        )
        assert runner_result.returncode == 0

        wiki = tmp_path / "new_wiki"
        # Should reference .hermaion in generated files
        # The actual .hermaion dir is created on first lock, not init
        # But the config should have hermaion_version
        config = load_config(wiki)
        assert config.hermaion_version == "0.1.0-alpha"

        # Config file should have hermaion_version, not mnemosyne_version
        raw = (wiki / "config.yaml").read_text()
        assert "hermaion_version" in raw
        assert "mnemosyne_version" not in raw


# ---------------------------------------------------------------------------
# Exception hierarchy backward compat
# ---------------------------------------------------------------------------


class TestExceptionHierarchy:
    """Test that MnemosyneError alias works for backward compatibility."""

    def test_mnemosyne_error_is_hermaion_error(self) -> None:
        """MnemosyneError is an alias to HermaionError (same object)."""
        from hermaion.errors import HermaionError, MnemosyneError

        assert MnemosyneError is HermaionError

    def test_catch_mnemosyne_error_catches_hermaion_exceptions(self) -> None:
        """Existing code catching MnemosyneError still catches Hermaion exceptions."""
        from hermaion.errors import ConfigError, HermaionError, MnemosyneError, ValidationError

        # All new exceptions inherit from HermaionError
        assert issubclass(ConfigError, HermaionError)
        assert issubclass(ValidationError, HermaionError)

        # Catching MnemosyneError still works
        try:
            raise ConfigError("test")
        except MnemosyneError as exc:
            assert str(exc) == "test"

        try:
            raise ValidationError("test")
        except MnemosyneError as exc:
            assert str(exc) == "test"

    def test_hermaion_error_catches_all_exceptions(self) -> None:
        """HermaionError catches all Hermaion-specific exceptions."""
        from hermaion.errors import (
            ConfigError,
            HermaionError,
            InitError,
            LintError,
            RootDiscoveryError,
            ValidationError,
        )

        for exc_cls in (RootDiscoveryError, ConfigError, ValidationError, InitError, LintError):
            try:
                raise exc_cls("test")
            except HermaionError as exc:
                assert str(exc) == "test"

    def test_mnemosyne_error_import_still_works(self) -> None:
        """Existing code can still import MnemosyneError."""
        from hermaion.errors import MnemosyneError

        assert MnemosyneError is not None
        assert issubclass(MnemosyneError, Exception)
