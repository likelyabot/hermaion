# Mnemosyne Core v0.1

> A local-first, Git-native, evidence-backed second brain built for Hermes.
>
> **Status:** Canonical implementation specification for the first public alpha  
> **Release target:** `v0.1.0-alpha`  
> **Primary and supported integration:** Hermes  
> **Platform priority:** Linux first; Windows and macOS best-effort  
> **License:** MIT — Copyright (c) 2026 Mnemosyne Project

---

## 1. Purpose

Mnemosyne gives an AI agent durable operational memory without turning the knowledge base into a proprietary database or hosted service.

It stores:

- Durable knowledge in readable Markdown
- Ongoing work in project pages
- Immutable supporting evidence under `raw/`
- Source provenance in a YAML registry
- Change history, authorship, and rollback in Git

Mnemosyne is designed, implemented, and tested primarily for Hermes. Its Markdown, YAML, Git, and CLI interfaces remain portable, so other agents may be adapted by the community, but compatibility with non-Hermes agents is best-effort and is not a v0.1 support commitment. Mnemosyne remains general-purpose within Hermes: it supports research, systems administration, troubleshooting, incidents, decisions, projects, communications, personal knowledge, client work where policy permits, and software development when relevant.

### Desired outcome

A useful interaction should improve later interactions:

```text
retrieve existing knowledge
→ determine whether current verification is needed
→ perform the task
→ identify durable new information
→ preserve useful evidence
→ update Mnemosyne safely
→ retrieve the result in a later session
```

---

## 2. Design goals

Mnemosyne v0.1 prioritizes:

1. **Readable ownership** — the user can inspect and edit everything with ordinary tools.
2. **Evidence provenance** — important claims can be traced to preserved sources.
3. **Operational trust** — historical knowledge is not confused with current live state.
4. **Safe autonomous maintenance** — agent writes are validated, scanned, committed, and recoverable.
5. **Low infrastructure burden** — no database, daemon, or hosted backend is required.
6. **Strict instance isolation** — home, work, and other installations never share content implicitly.
7. **General-purpose Hermes behavior** — coding is one supported workflow, not the organizing assumption.
8. **Public-project usability** — a new Hermes user can install, initialize, inspect, and understand the system quickly.

### Non-goals for v0.1

Mnemosyne v0.1 does not provide:

- A vector database
- A knowledge graph
- A web application
- A central synchronization service
- Automatic home/work synchronization
- Conversation-history storage
- Live monitoring or alerting
- Multi-user collaborative editing
- Automated merge resolution
- Writes into a dirty repository
- General migration machinery for versions that have never been deployed
- Automatic semantic merging of uncertain source origins
- Official compatibility guarantees for non-Hermes agents

---

## 3. Core safety invariants

The following guarantees must hold:

1. **Stable raw evidence is immutable.** A captured raw file is never edited in place.
2. **Knowledge pages cite source IDs, not arbitrary wiki pages as evidence.**
3. **Current runtime state comes from live systems.** Mnemosyne records durable knowledge and intended state.
4. **Each installation is independent.** Home and work use separate repositories, configuration, sources, indexes, Git history, and runtime state.
5. **Automated writes require a clean Git repository.** No staged, tracked-modified, or non-ignored untracked files may exist.
6. **One logical automated update produces one Git commit.**
7. **Every automated write runs deterministic lint and secret scanning before commit.**
8. **A repository-scoped lock prevents concurrent automated writers.**
9. **Git is the rollback authority.** Mnemosyne does not maintain a second per-file backup system.
10. **Uncertain source identity is never merged automatically.** A new origin is safer than an incorrect merge.
11. **Generated indexes and activity reports are derived output.** They are not authoritative state.
12. **Destructive or structural changes respect configured approval boundaries.**

---

## 4. Trust and authority model

| Question | Primary authority | Mnemosyne's role |
|---|---|---|
| What is running now? | Live system | Retrieve intended state and compare; do not override live observation |
| What should be configured? | Verified Mnemosyne page | Preserve intended state, rationale, and evidence |
| What happened historically? | Incident/project page plus raw evidence and Git | Summarize with provenance |
| What is the exact evidence? | Raw source | Resolve cited source ID to immutable bytes |
| What are we currently working on? | Project page | Maintain status, blockers, decisions, and next steps |
| What did a conversation say? | Conversation memory/session system | Mnemosyne stores only promoted durable outcomes |
| What does the user prefer? | User profile or memory | Mnemosyne may store explicit operational preferences only when appropriate |
| What is generally true? | Model knowledge or current external sources | Mnemosyne is authoritative only for installation-specific durable knowledge |

### Authority ordering

- Raw evidence outranks a derived summary for provenance.
- Live observation outranks stored knowledge for current runtime state.
- `live-verified` knowledge outranks `source-backed`, which outranks `unverified`.
- Conversation memory may route retrieval but does not silently override verified knowledge.
- A related wiki page provides context, not independent evidence.

---

## 5. Instance isolation

Every Mnemosyne installation is a separate Git repository.

Installations may share:

- Package code
- Templates
- Schema definitions
- Agent integration instructions
- Test methodology
- Release artifacts

They must not implicitly share:

- Knowledge or project pages
- Raw evidence
- Source registry records
- Git history
- Search caches
- Credentials
- Local configuration
- Conversation or Hindsight data
- Runtime transaction journals

There is no shared knowledge plane in v0.1.

---

## 6. Canonical repository layout

```text
mnemosyne-instance/
├── README.md
├── AGENTS.md
├── config.yaml
├── .gitattributes
├── .gitignore
│
├── knowledge/
│   ├── infrastructure/
│   ├── services/
│   ├── agents/
│   └── incidents/
│
├── projects/
│   ├── active/
│   └── archive/
│
├── raw/
│   ├── inbox/
│   │   └── .gitkeep
│   ├── api/
│   ├── ops/
│   ├── web/
│   ├── local/
│   ├── documents/
│   └── _sources.yaml
│
├── platform/
│   ├── VERSION
│   └── templates/
│       ├── entity.md
│       ├── service.md
│       ├── incident.md
│       ├── decision.md
│       ├── runbook.md
│       └── project.md
│
├── integrations/
│   └── hermes/
│       └── SKILL.md
│
└── scratch/
```

The installable project repository additionally contains:

```text
mnemosyne/
├── __init__.py
├── __main__.py
├── cli.py
├── root.py
├── config.py
├── models.py
├── lint.py
├── registry.py
├── transaction.py
├── search.py
├── reports.py
└── migrations/

tests/
examples/
docs/
pyproject.toml
```

### Ownership

- `knowledge/`, `projects/`, `raw/`, and `config.yaml` belong to the instance.
- `platform/templates/` and `integrations/` originate from the package release but are copied into the instance so they remain inspectable.
- `scratch/` and `raw/inbox/` are ignored and transient.
- Transaction journals live in Git administrative storage resolved through `git rev-parse --git-path`; they are not committed.

---

## 7. Versioning

Mnemosyne starts as a public alpha rather than exposing the internal design-history number.

```yaml
mnemosyne_version: "0.1.0-alpha"
wiki_schema_version: "0.1"
```

`raw/_sources.yaml` contains its own serialized format version:

```yaml
schema_version: "0.1"
```

Transaction journals contain an internal format version:

```yaml
journal_version: 1
```

Version rules:

- Public releases use semantic versioning; the first release is labeled `v0.1.0-alpha`.
- Python package metadata uses the PEP 440 equivalent `0.1.0a1`.
- Serialized schema versions change only when existing on-disk data requires migration.
- v0.1 does not implement a generic migration framework beyond reserving `mnemosyne/migrations/`.
- The first real incompatible schema change will receive a purpose-built migration.

---

## 8. Configuration

Minimal `config.yaml`:

```yaml
mnemosyne_version: "0.1.0-alpha"
wiki_schema_version: "0.1"

environment: home
instance_name: "Home Mnemosyne"

freshness:
  service_days: 7
  entity_days: 30
  incident_days: 90
  decision_days: 180
  runbook_verification_days: 30
  runbook_test_days: 90

classification:
  default: internal
  enforcement: off

approvals:
  create_domain: false
  delete_page: true
  major_rewrite: true
  resolve_conflict: true
  modify_platform_files: true
  modify_schema: true

transactions:
  require_clean_repository: true
  lock_timeout_seconds: 30

search:
  backend: auto

security:
  secret_scan_enabled: true

git:
  commit_user: "mnemosyne-agent"
  commit_email: "mnemosyne@local"
```

Work instances normally use:

```yaml
environment: work
classification:
  default: confidential
  enforcement: error
approvals:
  create_domain: true
  delete_page: true
  major_rewrite: true
  resolve_conflict: true
  modify_platform_files: true
  modify_schema: true
```

Git identity is applied per command through environment variables. Mnemosyne never changes global Git configuration.

---

## 9. Page model

Mnemosyne has two validated page models and six templates.

### 9.1 Knowledge page

Required core frontmatter:

```yaml
title: "Example"
type: service
status: current
verification: source-backed
last_verified: "2026-07-23"
date_created: "2026-07-20"
date_updated: "2026-07-23"
domain: services
```

Policy-controlled frontmatter normally populated by templates:

```yaml
classification: internal
```

Whether a missing classification is accepted, warned, or rejected is controlled by instance configuration.

Optional fields:

```yaml
summary: "Short index and search description."
tags: []
owners: []
sources: []
related: []
superseded_by: null
project: null
platforms: []
last_tested: null
```

Allowed `type` values:

```text
entity
service
incident
decision
runbook
```

Allowed `status` values:

```text
current
needs_verification
superseded
retired
```

Allowed `verification` values:

```text
unverified
source-backed
live-verified
```

Consistency rules:

- `unverified` requires `last_verified: null`.
- `source-backed` requires at least one valid source ID and a verification date.
- `live-verified` requires a verification date and at least one eligible direct-observation source.
- Deterministic lint cannot prove that every material prose claim was checked; that judgment belongs to the agent workflow.
- `last_tested` is valid only for runbooks.
- `superseded` requires `superseded_by`.
- `date_updated` changes on any material page edit; it does not imply verification.
- Wiki pages may be related to each other but may not be used as evidence sources.

### 9.2 Project page

Required core frontmatter:

```yaml
title: "Example Project"
type: project
status: active
date_created: "2026-07-23"
date_updated: "2026-07-23"
```

Policy-controlled frontmatter normally populated by templates:

```yaml
classification: internal
```

Optional fields:

```yaml
summary: "Short project description."
review_after: null
domain: operations
tags: []
related: []
```

Allowed project status values:

```text
active
blocked
completed
abandoned
```

Archived project pages must be `completed` or `abandoned`.

### 9.3 Templates

Templates remain separate for usability even though validation uses only two models:

- `entity.md`
- `service.md`
- `incident.md`
- `decision.md`
- `runbook.md`
- `project.md`

Every template resolves `classification` from the instance default unless explicitly overridden.

---

## 10. Freshness and verification

Freshness is derived and never persisted as page status.

Knowledge freshness states:

```text
fresh
overdue
unverified
```

Interpretation:

- `fresh`: `last_verified` is inside the configured window.
- `overdue`: verification exists but is outside the configured window.
- `unverified`: no valid verification date/evidence exists.

An overdue page may remain `status: current`; overdue means “re-check before relying on this as present state,” not “known false.”

### Runbooks

Runbooks report two independent conditions:

- Evidence/procedure review from `last_verified`
- Successful execution test from `last_tested`

Default windows are 30 and 90 days respectively.

### Projects

Projects do not receive a freshness state. Advisory review is based on `review_after`, otherwise `date_updated`.

---

## 11. Source registry

`raw/_sources.yaml` is committed, editable only through a validated transaction, and is authoritative for source provenance.

### 11.1 Explicit origin identity

Mnemosyne uses opaque persistent origin IDs rather than deriving identity from URLs.

```yaml
schema_version: "0.1"

origins:
  origin-550e8400-e29b-41d4-a716-446655440000:
    source_type: live-api
    system: "ollama1"
    account: null
    locator: "http://192.0.2.41:8080/v1/models"
    review_required: false
    note: "Configured local model endpoint"

sources:
  - source_id: src-20260723-550e8400
    origin_id: origin-550e8400-e29b-41d4-a716-446655440000
    path: raw/api/llama-cpp/2026-07-23T154218-v1-models.json
    sha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    observations:
      - observed_at: "2026-07-23T15:42:18-07:00"
        recorded_at: "2026-07-23T15:42:20-07:00"
        transaction_id: "txn-20260723-154218-550e8400"
        uri: "http://192.0.2.41:8080/v1/models"
    state: active
    superseded_by: null
    note: "Response from the configured models endpoint"
```

### 11.2 Origin rules

- `origin_id` is generated once as `origin-<UUIDv4>`.
- Human-readable provenance remains in the `origins` mapping.
- Configured adapters or repeated workflows store and reuse the origin ID.
- A changed locator does not automatically change origin identity.
- When an incoming source cannot be confidently matched, create a new origin with `review_required: true`.
- Mnemosyne never automatically merges two origins.
- Resolving a provisional origin updates metadata or intentionally reassigns future observations; it does not rewrite immutable raw files.
- Origin metadata and logs must not expose secrets. Credentials are removed from displayed locators.

### 11.3 Source rules

- `source_id` uses a date plus random suffix and is never reused.
- `path` is repository-relative and points to an immutable raw file.
- `sha256` is calculated over exact bytes.
- New observations include `observed_at`, `recorded_at`, and the recording transaction ID.
- Raw files may be text or binary.
- Different origins with identical bytes retain separate records and separate raw files.

### 11.4 Deduplication and content reversion

```text
same origin_id + same SHA-256
→ append an observation to the existing source record
→ do not create another raw file

same origin_id + different SHA-256
→ create a new source record and new immutable raw file

different origin_id + same SHA-256
→ create a separate source record and separate raw file
```

For A → B → A, the last observation is appended to the original A record. B remains preserved. Current content for an origin is the source record containing the newest observation, ordered by:

1. `observed_at`
2. `recorded_at`
3. `transaction_id`
4. `source_id`

No mutable `current` flag is stored.

### 11.5 Raw intake

1. Capture into ignored `raw/inbox/` or transaction scratch space.
2. Calculate SHA-256.
3. Resolve an existing `origin_id` or create a new origin.
4. Apply deduplication rules.
5. Choose a portable stable path under the correct raw category.
6. Build the source-registry update and any page updates in transaction staging.
7. Validate, scan, apply, and commit as one operation.

Stable raw files are never overwritten or deleted by normal automated workflows.

---

## 12. Retrieval and search

v0.1 uses lexical retrieval:

1. Parse page frontmatter and filter by type, domain, tags, status, and verification.
2. Use ripgrep when available.
3. Fall back to portable Python search.
4. Rank title and summary matches above body-only matches.
5. Return page path, summary, verification level, freshness, and matched excerpt.

Semantic indexing is deferred until observed retrieval failures justify it.

### Retrieval behavior

Before answering an installation-specific question, an agent integration should:

1. Search Mnemosyne for relevant knowledge and active projects.
2. Inspect verification and freshness.
3. Decide whether current live verification is required.
4. Resolve cited source IDs when provenance matters.
5. Surface conflicts between stored intent and live state.

---

## 13. Durable ingestion and promotion

The agent records information when at least one condition is met:

- A verified fact was established.
- A problem was resolved with reusable value.
- The user explicitly asked to remember or file it.
- Multiple sources were synthesized.
- A durable state changed.
- A consequential decision was made.
- An ongoing project materially changed.

The agent should not file:

- Temporary conversational details
- Speculative ideas with no future value
- Repeated facts already represented accurately
- Secrets that should not enter the repository
- Live-state observations that were not preserved as sources

### Project completion

When a project completes:

1. Review it for durable findings.
2. Promote durable conclusions into knowledge pages.
3. Move the project to `projects/archive/`.
4. Set status to `completed` or `abandoned`.
5. Link promoted pages back to the archived project.
6. Commit the archive and promotion as one logical transaction.

---

## 14. Generated reports

Mnemosyne does not transactionally maintain `index.md` or `log.md`.

### Index report

`mnemosyne report index` derives navigation from page frontmatter and may:

- Print Markdown to stdout
- Write to an ignored cache under `.mnemosyne/`
- Write to a user-specified path

The generated index is not authoritative and is not required for retrieval.

### Activity report

`mnemosyne report activity` derives human-readable history from:

- Git commit metadata
- Transaction trailers
- Paths changed
- Commit messages

Git remains the canonical audit log. No duplicate append-only `log.md` state is maintained.

---

## 15. Safe transaction model

### 15.1 Clean-repository precondition

Before an automated write, Mnemosyne requires:

- No staged changes
- No modified tracked files
- No non-ignored untracked files
- Current branch and starting commit recorded

Ignored paths such as `scratch/` and `raw/inbox/` do not block a transaction.

If dirty, Mnemosyne exits and reports the paths. It never stashes, commits, or preserves unrelated edits automatically.

### 15.2 Locking

A repository-scoped exclusive lock is acquired with `portalocker` at a path resolved through:

```text
git rev-parse --git-path mnemosyne.lock
```

The lock is held from the final precondition check through commit or recovery cleanup.

### 15.3 Transaction staging

All intended outputs are constructed under an ignored transaction directory before live paths are modified.

The transaction plan records:

- Transaction ID
- Operation and commit message
- Starting commit SHA
- Target paths
- Whether each target will be present or absent
- Expected result hashes for present paths
- Newly created paths

Staged paths must remain inside the transaction staging directory. Symlink and path-traversal escapes are rejected.

### 15.4 Minimal journal

Journal location:

```text
git rev-parse --git-path mnemosyne-transactions/<transaction-id>/journal.yaml
```

Example:

```yaml
journal_version: 1
transaction_id: txn-20260723-154218-550e8400
state: applying
starting_commit: abc123...
branch: main
operation: ingest-source
commit_message: "source: capture local model endpoint"
target_paths:
  - raw/api/llama-cpp/2026-07-23T154218-v1-models.json
  - raw/_sources.yaml
  - knowledge/services/local-model-endpoint.md
created_paths:
  - raw/api/llama-cpp/2026-07-23T154218-v1-models.json
result_paths:
  - path: raw/api/llama-cpp/2026-07-23T154218-v1-models.json
    state: present
    sha256: "..."
  - path: raw/_sources.yaml
    state: present
    sha256: "..."
  - path: knowledge/services/local-model-endpoint.md
    state: present
    sha256: "..."
commit_sha: null
error: null
```

States:

```text
prepared
applying
committing
committed
rolled_back
failed
```

### 15.5 Execution

1. Discover and validate wiki root.
2. Acquire lock.
3. Recheck clean-repository precondition.
4. Validate plan and construct every output in staging.
5. Run staged-content validation and secret scanning.
6. Write journal as `prepared`; at this point staging is complete and no live target has changed.
7. Set journal to `applying`.
8. Atomically replace or create target paths; delete only explicitly approved targets.
9. Run full repository lint and secret scan.
10. Stage only target paths.
11. Set journal to `committing`.
12. Commit with trailer:

```text
Mnemosyne-Transaction: <transaction-id>
```

13. Verify committed result paths and hashes.
14. Mark journal `committed` and record the commit SHA.
15. Release lock.

Every successful automated transaction commits. There is no `auto_commit` mode.

### 15.6 Failure before commit

Because the repository was clean at the starting commit, rollback uses Git:

- Restore tracked target paths from `starting_commit`.
- Remove only created target paths listed in the journal.
- Reset transaction-owned index entries.
- Verify the repository returns to the starting tree.
- Mark the journal `rolled_back` when restoration is fully verified.
- Mark it `failed` only when restoration or state verification is ambiguous.

Mnemosyne does not keep per-file backup copies.

### 15.7 Crash recovery

Before a new write, incomplete journals block operation.

Recovery behavior:

1. Search reachable history for exactly one commit with the exact transaction trailer.
2. If found and all committed result paths/hashes match, mark `committed`; do not roll back.
3. If no commit exists, verify `HEAD` still equals `starting_commit` and no unexpected paths changed.
4. Restore target paths from `starting_commit`, remove listed created paths, verify a clean tree, and mark `rolled_back`.
5. If `HEAD` changed, duplicate trailers exist, result hashes differ, restoration cannot be verified, or unexpected modifications exist, mark `failed` and require operator review.

This approach is robust because strict preconditions make ambiguous mixed-state recovery impossible to handle automatically.

---

## 16. Validation and security

### Deterministic lint

Lint checks:

- Required repository markers and configuration
- YAML and frontmatter parsing
- Knowledge/project schema rules
- Valid enum values and dates
- Source ID resolution
- Source path existence and SHA-256 match
- Raw immutability violations detectable from Git history or operation type
- Portable user-generated filenames
- Related-page path resolution
- Classification policy
- Verification/date consistency
- Runbook-only fields
- Project archive/status consistency
- Origin and source registry integrity

Lint may validate that `live-verified` pages cite eligible direct-observation sources. It does not claim to prove semantically that every material prose claim was checked.

### Secret scanning

The default implementation should wrap an established scanner such as `detect-secrets`. All target files and staged raw text are scanned before commit.

- Findings are masked in output.
- Binary files are not decoded as text.
- Intentional test fixtures use documented allow-listing.
- A scan failure aborts the transaction before commit.

### Classification

Allowed values:

```text
public
internal
confidential
restricted
```

Enforcement:

- `off`: do not lint presence
- `warn`: missing classification is a warning
- `error`: missing classification is an error

---

## 17. Root discovery

Priority:

1. Explicit `--root`
2. `MNEMOSYNE_ROOT`
3. `git rev-parse --show-toplevel`
4. Fail clearly

A candidate root is valid only when it contains:

- `config.yaml`
- `platform/VERSION`
- `platform/templates/`
- `knowledge/`
- `projects/`
- `raw/_sources.yaml`

An explicit but invalid root fails without fallback.

---

## 18. Command-line interface

Target v0.1 commands:

```text
mnemosyne init PATH
mnemosyne doctor [--root PATH]
mnemosyne lint [--root PATH]
mnemosyne search QUERY [--root PATH]
mnemosyne ingest FILE --origin ORIGIN_ID [--root PATH]
mnemosyne origin add [--root PATH]
mnemosyne page create TYPE TITLE [--root PATH]
mnemosyne freshness [--root PATH]
mnemosyne report index [--root PATH]
mnemosyne report activity [--root PATH]
mnemosyne transaction recover TRANSACTION_ID [--root PATH]
```

The first implementation phase delivers only `init`, `doctor`, `lint`, and root-level `--help`. Later phases add ingestion, transactions, search, freshness, and reports.

---

## 19. Hermes integration contract

Mnemosyne is a Hermes-first project. The supported integration must use the public CLI and on-disk formats rather than bypassing validation or writing authoritative files directly. The formats are intentionally portable, but integrations for other agents are community-supported, best-effort, and outside the v0.1 compatibility guarantee.

Hermes follows this loop:

1. Retrieve relevant Mnemosyne pages and projects.
2. Inspect evidence level and freshness.
3. Verify live state when the question depends on current conditions.
4. Complete the user task.
5. Decide whether the result is durable.
6. Preserve useful source evidence.
7. Update Mnemosyne through its validated transaction interface.

Hermes must not assume:

- Every project is software development.
- Every source is a code repository.
- Every durable output is code.
- Git is being used primarily for source code.
- Every runbook is a deployment procedure.

Approval is required according to configuration for page deletion, major rewrites, conflict resolution, platform changes, schema changes, and optionally domain creation.

---

## 20. Dependency choices

Recommended runtime dependencies:

```text
Python >= 3.11
Pydantic >= 2
PyYAML >= 6
portalocker >= 2
Typer >= 0.12
detect-secrets >= 1.5
```

External capabilities:

- Git is required.
- Ripgrep is preferred but optional.
- No qmd or semantic index is required in v0.1.

Mature libraries are preferred over custom platform-specific implementations. Linux is the reference platform. Windows and macOS portability should be preserved where practical, but failures unique to those platforms do not block the first alpha unless they indicate data-loss or repository-corruption risk.

---

## 21. Public-project structure

```text
mnemosyne/
├── README.md
├── LICENSE
├── CHANGELOG.md
├── CONTRIBUTING.md
├── SECURITY.md
├── pyproject.toml
├── docs/
│   ├── concepts.md
│   ├── architecture.md
│   ├── agent-integration.md
│   └── design-history/
├── mnemosyne/
├── integrations/
│   └── hermes/
├── examples/
│   └── home-lab-demo/
└── tests/
```

Public fixtures must be synthetic. Real client names, private hostnames, addresses, emails, screenshots, raw exports, and credentials must never enter repository history.

Mnemosyne is licensed under the MIT License. The repository `LICENSE` file uses:

```text
Copyright (c) 2026 Mnemosyne Project
```

`pyproject.toml` declares the SPDX expression `MIT` and includes the `LICENSE` file in distribution artifacts. No Contributor License Agreement is required for v0.1. `CONTRIBUTING.md` states that submitted contributions are provided under the project's MIT License.

---

## 22. Definition of v0.1 success

Mnemosyne v0.1 is successful when it proves one complete vertical loop:

```text
initialize a wiki
→ register an origin
→ ingest immutable evidence
→ create or update source-backed knowledge
→ validate and commit safely
→ retrieve it in a later interaction
→ report when it requires re-verification
```

The implementation must also demonstrate:

- A non-coding knowledge workflow
- Home/work repository isolation
- Failure recovery without per-file backups
- No knowledge update when the repository is dirty
- Traceability from an answer to raw evidence
- A usable installation path for a Hermes operator other than the original author

---

## 23. Design ancestry

This v0.1 specification consolidates the Mnemosyne wiki-layout design history through the final v4.1.1 cleanup while deliberately simplifying implementation. The retained concepts are evidence-backed Markdown, independent installations, explicit verification, immutable raw sources, projects, runbooks, Git audit, freshness, classification, and general-purpose Hermes behavior.

The intentionally removed complexity includes writes around unrelated local edits, per-file backup journals, derived origin hashes, committed generated indexes/logs, speculative migration frameworks, and a test inventory organized as hundreds of isolated assertions.
