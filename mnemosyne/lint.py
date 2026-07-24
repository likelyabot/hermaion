"""Read-only lint engine for Mnemosyne instances."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path

import yaml

from mnemosyne.config import load_config
from mnemosyne.errors import ValidationError
from mnemosyne.markdown import parse_frontmatter
from mnemosyne.models import (
    KnowledgePage,
    ProjectPage,
    SourceRegistry,
    _validate_related_path,
    validate_project_archive_status,
)
from mnemosyne.path_safety import PathSafetyError, validate_repo_relative_path

# ---------------------------------------------------------------------------
# Diagnostic model
# ---------------------------------------------------------------------------


class Severity(StrEnum):
    ERROR = "ERROR"
    WARNING = "WARNING"
    INFO = "INFO"


@dataclass
class Diagnostic:
    """A single lint finding."""

    severity: Severity
    path: str
    location: str
    code: str
    message: str


# ---------------------------------------------------------------------------
# Linter
# ---------------------------------------------------------------------------

ALLOWED_PLATFORM_NAMES = {
    "AGENTS.md",
    "README.md",
    "config.yaml",
    ".gitattributes",
    ".gitignore",
    "index.md",
    "log.md",
}


def _is_portable_name(name: str) -> bool:
    """Check if *name* is a portable, lowercase filename (no spaces, no uppercase)."""
    if name in ALLOWED_PLATFORM_NAMES:
        return True
    # Lowercase, alphanumeric, hyphens, underscores, dots
    return bool(re.match(r"^[a-z0-9][a-z0-9._-]*$", name))


def _file_sha256(path: Path) -> str:
    """Calculate the SHA-256 hash of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


class Linter:
    """Read-only repository linter."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.diagnostics: list[Diagnostic] = []

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(self) -> list[Diagnostic]:
        """Run all lint checks and return structured diagnostics."""
        self.diagnostics = []
        self._check_config()
        self._check_registry()
        self._check_knowledge_pages()
        self._check_project_pages()
        self._check_naming()
        return self.diagnostics

    def _add(self, severity: Severity, path: str, location: str, code: str, message: str) -> None:
        self.diagnostics.append(
            Diagnostic(severity=severity, path=path, location=location, code=code, message=message)
        )

    def _error(self, path: str, location: str, code: str, message: str) -> None:
        self._add(Severity.ERROR, path, location, code, message)

    def _warning(self, path: str, location: str, code: str, message: str) -> None:
        self._add(Severity.WARNING, path, location, code, message)

    # ------------------------------------------------------------------
    # Config checks
    # ------------------------------------------------------------------

    def _check_config(self) -> None:
        """Validate config.yaml."""
        config_path = self.root / "config.yaml"
        if not config_path.exists():
            self._error(str(config_path), "file", "CONFIG_MISSING", "config.yaml not found")
            return

        try:
            config = load_config(self.root)
        except Exception as exc:
            self._error(str(config_path), "file", "CONFIG_INVALID", str(exc))
            return

        # Classification enforcement check (applied per-page later)
        self._config = config  # type: ignore[name-defined]

    # ------------------------------------------------------------------
    # Registry checks
    # ------------------------------------------------------------------

    def _check_registry(self) -> None:
        """Validate raw/_sources.yaml."""
        registry_path = self.root / "raw" / "_sources.yaml"
        if not registry_path.exists():
            self._error(
                str(registry_path), "file", "REGISTRY_MISSING", "raw/_sources.yaml not found"
            )
            return

        try:
            raw = yaml.safe_load(registry_path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            self._error(
                str(registry_path), "file", "REGISTRY_PARSE_ERROR", f"YAML parse error: {exc}"
            )
            return

        if not isinstance(raw, dict):
            self._error(
                str(registry_path), "file", "REGISTRY_INVALID", "Registry must be a YAML mapping"
            )
            return

        try:
            registry = SourceRegistry(**raw)
            self._registry = registry  # type: ignore[name-defined]
        except Exception as exc:
            self._error(str(registry_path), "file", "REGISTRY_SCHEMA_ERROR", str(exc))

        # Validate source paths exist and SHA-256 matches
        if hasattr(self, "_registry"):
            for src in self._registry.sources:
                raw_path = self.root / src.path

                # Symlink checks for raw sources
                try:
                    validate_repo_relative_path(
                        src.path,
                        root=self.root,
                        required_prefix="raw",
                        allow_symlinks=False,
                        label="registry source path",
                    )
                except PathSafetyError as exc:
                    self._error(
                        str(registry_path),
                        f"sources[].path:{src.path}",
                        "SOURCE_PATH_SYMLINK",
                        f"Raw source path rejected: {exc}",
                    )
                    continue

                if not raw_path.exists():
                    self._error(
                        str(registry_path),
                        f"sources[].path:{src.path}",
                        "SOURCE_PATH_MISSING",
                        f"Raw file for '{src.source_id}' not found: {src.path}",
                    )
                elif raw_path.is_dir():
                    self._error(
                        str(registry_path),
                        f"sources[].path:{src.path}",
                        "SOURCE_PATH_IS_DIR",
                        f"Raw path for '{src.source_id}' is a directory, not a file: {src.path}",
                    )
                else:
                    actual_hash = _file_sha256(raw_path)
                    if actual_hash != src.sha256:
                        self._error(
                            str(registry_path),
                            f"sources[].sha256:{src.source_id}",
                            "SOURCE_HASH_MISMATCH",
                            f"SHA-256 mismatch for '{src.source_id}': expected {src.sha256[:16]}..., got {actual_hash[:16]}...",
                        )

    # ------------------------------------------------------------------
    # Knowledge page checks
    # ------------------------------------------------------------------

    def _check_knowledge_pages(self) -> None:
        """Validate all knowledge pages."""
        knowledge_dir = self.root / "knowledge"
        if not knowledge_dir.is_dir():
            self._error(
                str(knowledge_dir),
                "directory",
                "KNOWLEDGE_DIR_MISSING",
                "knowledge/ directory not found",
            )
            return

        for md_file in sorted(knowledge_dir.rglob("*.md")):
            self._check_knowledge_page(md_file)

    def _check_knowledge_page(self, path: Path) -> None:
        """Validate a single knowledge page."""
        rel = str(path.relative_to(self.root))
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            self._error(rel, "file", "READ_ERROR", str(exc))
            return

        frontmatter, _body = parse_frontmatter(text)
        if not frontmatter:
            self._error(rel, "frontmatter", "FRONTMATTER_MISSING", "No YAML frontmatter found")
            return

        # Validate as KnowledgePage
        try:
            page = KnowledgePage(**frontmatter)
        except Exception as exc:
            self._error(rel, "frontmatter", "PAGE_SCHEMA_ERROR", str(exc))
            return

        # Check verification/source consistency with registry
        if page.verification in ("source-backed", "live-verified") and page.sources:
            if hasattr(self, "_registry"):
                known_ids = {s.source_id for s in self._registry.sources}
                for sid in page.sources:
                    if sid not in known_ids:
                        self._error(
                            rel,
                            "frontmatter.sources",
                            "SOURCE_NOT_FOUND",
                            f"Source ID '{sid}' not found in registry — missing evidence for {page.verification} page",
                        )

        # Classification check
        if hasattr(self, "_config"):
            enforcement = self._config.classification.enforcement  # type: ignore[attr-defined]
            if enforcement != "off" and page.classification is None:
                severity = Severity.WARNING if enforcement == "warn" else Severity.ERROR
                self._add(
                    severity,
                    rel,
                    "frontmatter.classification",
                    "CLASSIFICATION_MISSING",
                    "Page is missing classification",
                )

        # Related paths check — use path_safety for filesystem-level checks
        if page.related:
            for ref in page.related:
                # Static validation (already done in model, but catch edge cases)
                try:
                    _validate_related_path(ref)
                except ValueError as exc:
                    self._error(
                        rel,
                        "frontmatter.related",
                        "RELATED_PATH_INVALID",
                        f"Related path is invalid: {exc}",
                    )
                    continue

                # Filesystem-level path safety
                try:
                    validate_repo_relative_path(
                        ref,
                        root=self.root,
                        allow_symlinks=True,
                        label="related path",
                    )
                except PathSafetyError as exc:
                    self._error(
                        rel,
                        "frontmatter.related",
                        "RELATED_PATH_ESCAPE",
                        f"Related path safety check failed: {exc}",
                    )
                    continue

                ref_path = self.root / ref
                if not ref_path.exists():
                    self._warning(
                        rel,
                        "frontmatter.related",
                        "RELATED_NOT_FOUND",
                        f"Related page not found: {ref}",
                    )

        # Wiki pages cannot be used as evidence sources
        if page.sources:
            for sid in page.sources:
                if sid.startswith("knowledge/") or sid.startswith("projects/"):
                    self._error(
                        rel,
                        "frontmatter.sources",
                        "WIKI_AS_EVIDENCE",
                        f"Wiki pages cannot be used as evidence: {sid}",
                    )

        # Validate type/domain/path consistency
        domain_dir = path.parent.name
        valid_domains = {"infrastructure", "services", "agents", "incidents", "users"}
        if domain_dir not in valid_domains:
            self._warning(
                rel, "path", "UNKNOWN_DOMAIN", f"Unknown knowledge domain directory: {domain_dir}"
            )

    # ------------------------------------------------------------------
    # Project page checks
    # ------------------------------------------------------------------

    def _check_project_pages(self) -> None:
        """Validate all project pages."""
        projects_dir = self.root / "projects"
        if not projects_dir.is_dir():
            self._error(
                str(projects_dir),
                "directory",
                "PROJECTS_DIR_MISSING",
                "projects/ directory not found",
            )
            return

        for md_file in sorted(projects_dir.rglob("*.md")):
            self._check_project_page(md_file)

    def _check_project_page(self, path: Path) -> None:
        """Validate a single project page."""
        rel = str(path.relative_to(self.root))
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            self._error(rel, "file", "READ_ERROR", str(exc))
            return

        frontmatter, _body = parse_frontmatter(text)
        if not frontmatter:
            self._error(rel, "frontmatter", "FRONTMATTER_MISSING", "No YAML frontmatter found")
            return

        try:
            page = ProjectPage(**frontmatter)
        except Exception as exc:
            self._error(rel, "frontmatter", "PAGE_SCHEMA_ERROR", str(exc))
            return

        # Archive status check
        try:
            validate_project_archive_status(page.status, path)
        except ValidationError as exc:
            self._error(rel, "frontmatter.status", exc.code or "ARCHIVE_STATUS_ERROR", exc.args[0])

        # Classification check
        if hasattr(self, "_config"):
            enforcement = self._config.classification.enforcement  # type: ignore[attr-defined]
            if enforcement != "off" and page.classification is None:
                severity = Severity.WARNING if enforcement == "warn" else Severity.ERROR
                self._add(
                    severity,
                    rel,
                    "frontmatter.classification",
                    "CLASSIFICATION_MISSING",
                    "Page is missing classification",
                )

        # Related paths check for projects — use path_safety
        if page.related:
            for ref in page.related:
                try:
                    _validate_related_path(ref)
                except ValueError as exc:
                    self._error(
                        rel,
                        "frontmatter.related",
                        "RELATED_PATH_INVALID",
                        f"Related path is invalid: {exc}",
                    )
                    continue

                # Filesystem-level path safety
                try:
                    validate_repo_relative_path(
                        ref,
                        root=self.root,
                        allow_symlinks=True,
                        label="related path",
                    )
                except PathSafetyError as exc:
                    self._error(
                        rel,
                        "frontmatter.related",
                        "RELATED_PATH_ESCAPE",
                        f"Related path safety check failed: {exc}",
                    )
                    continue

                ref_path = self.root / ref
                if not ref_path.exists():
                    self._warning(
                        rel,
                        "frontmatter.related",
                        "RELATED_NOT_FOUND",
                        f"Related page not found: {ref}",
                    )

    # ------------------------------------------------------------------
    # Naming checks
    # ------------------------------------------------------------------

    def _check_naming(self) -> None:
        """Check portable naming for user-generated content."""
        for md_file in sorted(self.root.rglob("*.md")):
            rel = md_file.relative_to(self.root)
            parts = rel.parts

            # Skip platform/integration directories
            if parts and parts[0] in ("integrations", "platform", "design"):
                continue
            # Skip scratch and raw/inbox
            if "scratch" in parts:
                continue
            if "raw" in parts and "inbox" in parts:
                continue

            # Check the filename itself
            name = md_file.name
            if not _is_portable_name(name):
                self._warning(
                    str(rel),
                    "filename",
                    "NON_PORTABLE_NAME",
                    f"Filename '{name}' may not be portable across filesystems",
                )


# ---------------------------------------------------------------------------
# Top-level convenience
# ---------------------------------------------------------------------------


def lint_root(root: Path) -> list[Diagnostic]:
    """Run the linter against *root* and return all diagnostics."""
    linter = Linter(root)
    return linter.run()


def format_diagnostics(diagnostics: list[Diagnostic], fmt: str = "text") -> str:
    """Format diagnostics for human output."""
    if fmt == "json":
        return json.dumps([asdict(d) for d in diagnostics], indent=2)

    lines: list[str] = []
    for d in diagnostics:
        lines.append(f"{d.severity.value} {d.path} {d.location} {d.code}: {d.message}")
    return "\n".join(lines)
