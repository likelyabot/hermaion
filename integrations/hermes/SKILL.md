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
- Phase 2B: Transaction engine with locking, audit log, and rollback complete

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

## Phase 2B capabilities

The Phase 2B implementation adds transaction safety for live mutation:

### Repository Locking
- File-based lock at `.mnemosyne/transaction.lock` with PID + timestamp
- Configurable timeout and stale-lock detection (default 1-hour threshold)
- Context manager for clean acquire/release

### Transaction Log
- Append-only `raw/.transactions.yaml` audit trail
- Records transaction ID, timestamps, actions, registry hashes before/after
- Idempotency — re-applying a committed transaction is a no-op

### Transaction Engine
- **BEGIN**: Acquire lock, verify clean Git index, validate plan freshness, check idempotency, create backups
- **COMMIT**: Move staged content to live tree, verify hashes, record transaction, Git commit
- **ROLLBACK**: On failure, restore backups, clean staging, release lock
- `plan_and_apply()` for single-command mode
- `apply_plan()` for explicit two-phase mode

### CLI Commands
- `mnemosyne origin add` — Applies directly (no `--dry-run` required)
- `mnemosyne source ingest` — Applies with transaction safety
- `mnemosyne apply <plan.json>` — Two-phase workflow (plan → review → apply)
- `--dry-run` still available on `origin add` and `source ingest` for preview

## Safety rules (Phase 2B)

- Transactions require a clean Git index (no staged changes)
- Plans must be fresh — registry hash must match current state
- File-based locking prevents concurrent mutations
- All mutations are atomic with full rollback on failure
- Every transaction is recorded in the audit log and committed to Git

## Non-Hermes integrations

Mnemosyne is a Hermes-first project. Compatibility with other agents is community-supported, best-effort, and outside the v0.1 support commitment.
