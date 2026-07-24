"""Secret preflight scanning using detect-secrets.

Scans text-like content for credentials, tokens, and keys before
staging.  Binary content is classified but not decoded.

Uses ``detect-secrets`` via its CLI for reliable cross-version
compatibility.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass


@dataclass
class SecretFinding:
    """A single secret finding from the scanner."""

    category: str
    file: str
    line: int | None = None
    severity: str = "high"
    # Never stores the actual secret value


@dataclass
class SecretScanResult:
    """Structured result of a secret scan."""

    clean: bool
    findings: list[SecretFinding] = field(default_factory=list)

    @property
    def has_findings(self) -> bool:
        return len(self.findings) > 0


def _detect_secrets_available() -> bool:
    """Check if detect-secrets CLI is available."""
    try:
        result = subprocess.run(
            ["detect-secrets", "--version"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return False


def scan_content(
    content: bytes,
    *,
    is_binary: bool = False,
    filename: str = "content",
) -> SecretScanResult:
    """Scan *content* for secrets.

    Parameters
    ----------
    content:
        The raw bytes to scan.
    is_binary:
        Whether the content is binary.  Binary content is skipped.
    filename:
        Human-readable filename for reporting.

    Returns
    -------
    SecretScanResult
        Structured scan result.

    Raises
    ------
    ValidationError
        If the scanner fails and we are not in diagnostic mode.
    """
    from mnemosyne.errors import ValidationError

    if is_binary:
        return SecretScanResult(
            clean=True,
            findings=[],
        )

    if not _detect_secrets_available():
        raise ValidationError(
            "Secret scanning requires 'detect-secrets'. Install with: pip install detect-secrets",
            code="SECRET_SCANNER_UNAVAILABLE",
        )

    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            delete=False,
            prefix="mnemosyne_scan_",
            suffix=f".{filename.rsplit('.', 1)[-1] if '.' in filename else 'txt'}",
        ) as tmp:
            # Try to decode as text for scanning
            try:
                text = content.decode("utf-8")
                tmp.write(text.encode("utf-8"))
            except UnicodeDecodeError:
                # Binary content that wasn't detected earlier
                tmp_path = tmp.name
                return SecretScanResult(
                    clean=True,
                    findings=[],
                )
            tmp_path = tmp.name

        # Use detect-secrets CLI to scan the file
        try:
            result = subprocess.run(
                ["detect-secrets", "scan", tmp_path],
                capture_output=True,
                text=True,
                timeout=30,
            )
        except subprocess.TimeoutExpired:
            raise ValidationError(
                "Secret scanner timed out",
                code="SECRET_SCANNER_TIMEOUT",
            )
        except OSError as e:
            raise ValidationError(
                f"Secret scanner execution failed: {e}",
                code="SECRET_SCANNER_ERROR",
            )

        if result.returncode != 0:
            raise ValidationError(
                f"Secret scanner failed: {result.stderr}",
                code="SECRET_SCANNER_ERROR",
            )

        # Parse JSON output
        try:
            baseline = json.loads(result.stdout)
        except json.JSONDecodeError:
            raise ValidationError(
                "Secret scanner returned invalid JSON output",
                code="SECRET_SCANNER_ERROR",
            )

        findings: list[SecretFinding] = []
        results = baseline.get("results", {})
        for line_key, entries in results.items():
            try:
                line_num = int(line_key)
            except ValueError:
                line_num = None

            for entry in entries:
                # entry is a dict like:
                # {"type": "AWS Key", "hashed_secret": "...", ...}
                category = entry.get("type", "Unknown")
                findings.append(
                    SecretFinding(
                        category=category,
                        file=filename,
                        line=line_num,
                        severity="high",
                    )
                )

        return SecretScanResult(
            clean=len(findings) == 0,
            findings=findings,
        )
    finally:
        if tmp_path and _path_exists(tmp_path):
            try:
                import os

                os.unlink(tmp_path)
            except OSError:
                pass


def _path_exists(path: str) -> bool:
    """Check if a path exists without importing os at module level."""
    try:
        import os

        return os.path.exists(path)
    except OSError:
        return False


@dataclass
class ScanReport:
    """Human-readable scan report."""

    total_files: int
    clean_files: int
    files_with_findings: int
    total_findings: int
    finding_categories: dict[str, int] = field(default_factory=dict)

    def __str__(self) -> str:
        lines = [
            f"Secret scan complete: {self.total_files} files scanned.",
            f"  Clean: {self.clean_files}",
            f"  Findings in {self.files_with_findings} files",
            f"  Total findings: {self.total_findings}",
        ]
        for cat, count in sorted(self.finding_categories.items()):
            lines.append(f"    {cat}: {count}")
        return "\n".join(lines)
