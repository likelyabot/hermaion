# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in Mnemosyne, please report it responsibly:

1. **Do not** open a public issue
2. Send a detailed report to the project maintainer
3. Include steps to reproduce the vulnerability
4. Allow reasonable time for a fix before public disclosure

### What to report

- Path traversal or symlink escape vulnerabilities in the transaction or file handling code
- Secret-scanning bypasses
- YAML injection or deserialization issues
- Repository corruption vectors
- Issues that could lead to data loss or unauthorized writes

### What not to report

- Missing features or design limitations documented in the spec
- Non-Linux platform incompatibilities (Windows/macOS are best-effort in v0.1)
- Missing security features that are intentionally deferred to later phases

## Security features

Mnemosyne includes the following security mechanisms (some in later phases):

- **Read-only lint**: `mnemosyne lint` never modifies files
- **Configuration validation**: Invalid configurations are rejected
- **Path validation**: Source paths must be under `raw/`, absolute paths and traversal are rejected
- **Clean-repository requirement**: Automated writes require a clean Git state (Phase 2+)
- **Secret scanning**: Staged content is scanned before commit (Phase 2+)
- **Immutable raw evidence**: Raw files are never edited in place (Phase 2+)
- **Transaction journals**: Crash recovery without per-file backups (Phase 3+)
- **Classification enforcement**: Sensitive pages must carry classification labels

## Supported versions

| Version | Supported |
|---------|-----------|
| 0.1.0-alpha | Yes |
