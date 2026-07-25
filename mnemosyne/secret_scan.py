"""Secret preflight scanning using detect-secrets.

Scans text-like content for credentials, tokens, and keys before
staging.  Binary content is classified but not decoded.

Uses ``detect-secrets`` via its CLI for reliable cross-version
compatibility.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from mnemosyne.errors import ValidationError
from mnemosyne.plans import SecretFinding, SecretScanResult

if TYPE_CHECKING:
    pass


def _detect_secrets_cmd() -> str:
    """Resolve the detect-secrets CLI binary.

    Checks the current process's bin directory first (venv),
    then falls back to PATH.
    """
    import shutil
    import sys

    # Try PATH first
    cmd = shutil.which("detect-secrets")
    if cmd:
        return cmd

    # Fallback: same directory as this Python executable (venv)
    candidate = os.path.join(os.path.dirname(sys.executable), "detect-secrets")
    if os.path.isfile(candidate):
        return candidate

    return "detect-secrets"  # Best effort


def _detect_secrets_available() -> bool:
    """Check if detect-secrets CLI is available."""
    try:
        result = subprocess.run(
            [_detect_secrets_cmd(), "--version"],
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
        Structured scan result using the shared plans model.

    Raises
    ------
    ValidationError
        If the scanner is unavailable, fails, or times out.
    """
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
        suffix = f".{filename.rsplit('.', 1)[-1]}" if "." in filename else ".txt"
        with tempfile.NamedTemporaryFile(
            mode="wb",
            delete=False,
            prefix="mnemosyne_scan_",
            suffix=suffix,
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
                [_detect_secrets_cmd(), "scan", tmp_path],
                capture_output=True,
                text=True,
                timeout=30,
            )
        except subprocess.TimeoutExpired:
            raise ValidationError(
                "Secret scanner timed out",
                code="SECRET_SCANNER_TIMEOUT",
            )
        except OSError as exc:
            raise ValidationError(
                f"Secret scanner execution failed: {exc}",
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
            with contextlib.suppress(OSError):
                os.unlink(tmp_path)


def _path_exists(path: str) -> bool:
    """Check if a path exists without importing os at module level."""
    try:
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
