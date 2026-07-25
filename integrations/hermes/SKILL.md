# Mnemosyne — Hermes Integration

> Mnemosyne is a local-first, Git-native, evidence-backed second brain.
> This skill defines the supported Hermes integration contract.

## Overview

Mnemosyne is designed, implemented, and tested primarily for Hermes.
Integrations for other agents are community-supported and best-effort.

## Installation

```bash
# With secret scanning (recommended)
python -m pip install -e /path/to/mnemosyne[secret-scanning]

# Without secret scanning
python -m pip install -e /path/to/mnemosyne
```

## Quick start

```bash
# Initialize a new instance
mnemosyne init ./my-wiki --environment home --name "My Mnemosyne"

# Inspect instance health
mnemosyne doctor --root ./my-wiki

# Validate knowledge and structure
mnemosyne lint --root ./my-wiki
```

## Integration loop

When answering installation-specific questions, follow this loop:

1. **Retrieve** relevant Mnemosyne pages and projects using `mnemosyne` CLI or direct file reads.
2. **Inspect** evidence level (`verification`) and freshness (`last_verified`).
3. **Verify** live state when the question depends on current conditions — stored knowledge is not proof of current state.
4. **Complete** the user task.
5. **Decide** whether the result is durable.
6. **Preserve** useful source evidence.
7. **Update** Mnemosyne through its validated CLI interface.

## Safety rules

- Use the `mnemosyne` CLI for all operations; do not write knowledge files directly.
- Read-only commands (`doctor`, `lint`) never modify the repository.
- Automated writes require a clean Git repository (Phase 2+).
- Secrets must not enter the repository.
- Classification policy must be respected.
- Mnemosyne is not a conversation-history store — only promote durable knowledge.

## Root discovery

Mnemosyne locates the wiki root through:
1. Explicit `--root PATH` argument
2. `MNEMOSYNE_ROOT` environment variable
3. Git `--show-toplevel` (must contain Mnemosyne markers)

## Knowledge page types

| Type | Purpose |
|---|---|
| `entity` | Hardware, hosts, systems |
| `service` | Software, endpoints, configurations |
| `incident` | Active or resolved problems |
| `decision` | Architectural or operational decisions |
| `runbook` | Procedures and troubleshooting guides |
| `project` | Ongoing work and investigations |

## Verification levels

| Level | Meaning |
|---|---|
| `unverified` | No evidence has been preserved |
| `source-backed` | Claims trace to preserved source evidence |
| `live-verified` | Verified against current live systems |

## Versioning

- Package version: `0.1.0a1` (PEP 440)
- Schema version: `0.1`
- First public release: `v0.1.0-alpha`
- Phase 2A: Source registry and immutable evidence domain layer complete

## Phase 2A capabilities

The Phase 2A implementation adds:
- Stale plan detection via SHA-256 registry comparison
- Staging isolation with 8 diagnostic codes and exclusive creation mode
- Bounded collision handling for source IDs and raw paths
- Extended locator sanitization with structured URL parsing
- Plan invariants validation (rejected/accepted state consistency)
- Secret scanning as optional `[secret-scanning]` extra
- Timezone-aware current-state resolution
- Source verification path-safety layer

## Non-Hermes integrations

Mnemosyne is a Hermes-first project. Compatibility with other agents is community-supported, best-effort, and outside the v0.1 support commitment.
