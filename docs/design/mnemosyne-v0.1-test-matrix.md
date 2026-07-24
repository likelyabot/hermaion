# Mnemosyne v0.1 Test Matrix

> Scenario-based acceptance suite for the Mnemosyne public alpha.
>
> The suite is intentionally organized around user-visible guarantees rather than a large count of isolated assertions. Each scenario may contain multiple unit, integration, and end-to-end assertions.

---

## 1. Test strategy

Mnemosyne should be tested at four levels:

| Level | Purpose |
|---|---|
| Unit | Canonical model, path, hash, ordering, and validation behavior |
| Component | Registry, lint, root discovery, report, and transaction modules |
| Integration | Real temporary Git repositories and filesystem operations |
| Agent behavior | Hermes follows the retrieve/verify/record loop through the supported integration |

### Required platforms

- Linux is the reference and release-blocking test platform.
- Windows and macOS are best-effort smoke-test platforms for v0.1.
- Mnemosyne must not claim cross-platform support until the relevant portable package, root discovery, schema, registry, lock, and transaction scenarios pass on that platform.
- Platform-specific live-system verification is outside the v0.1 core.

### Fixture principles

- All repositories are temporary and synthetic.
- No tests depend on the developer's global Git configuration.
- Test Git identity is supplied per command.
- Raw binary fixtures include at least one PDF-like byte fixture and one PNG-like byte fixture.
- Secrets used in scanner tests are synthetic and documented as fixtures.
- Crash tests use subprocesses or injected failure points rather than editing journals manually after the fact.

---

## 2. Scenario inventory

**Total: 36 core scenarios**

### A. Installation, initialization, and root discovery — 5 scenarios

| ID | Scenario | Expected result | Level |
|---|---|---|---|
| A01 | Install package in a clean virtual environment and run `mnemosyne --help` | Installation succeeds; CLI loads without repository context; built metadata declares MIT | Integration |
| A02 | Initialize a new instance with `mnemosyne init PATH` | Required directories, templates, config, registry, Git attributes, and initial commit are created | Integration |
| A03 | Resolve root using `--root`, then `MNEMOSYNE_ROOT`, then Git discovery | Precedence is deterministic; the first supplied candidate is used | Component |
| A04 | Supply an explicit invalid root while a valid Git root is available | Command fails and lists missing markers; it does not silently fall back | Integration |
| A05 | Run inside an unrelated Git repository | Root validation rejects it as non-Mnemosyne | Integration |

### B. Configuration, page schemas, and lint — 8 scenarios

| ID | Scenario | Expected result | Level |
|---|---|---|---|
| B01 | Lint a valid synthetic home instance | Exit 0; no errors; optional warnings are structured | Integration |
| B02 | Lint a valid work instance with classification enforcement set to `error` | Every page has classification and lint passes | Integration |
| B03 | Validate all five knowledge page types through one shared model | Type-specific fields are allowed only where appropriate; shared fields behave consistently | Unit |
| B04 | Validate project lifecycle and archive path rules | Active/blocked stay under active; completed/abandoned may be archived; invalid combinations fail | Component |
| B05 | Exercise verification/date consistency | Unverified requires null date; source-backed/live-verified require valid dates and evidence structure | Unit |
| B06 | Resolve `sources` and `related` references | Source IDs must exist; related paths must exist; related pages are not accepted as evidence | Integration |
| B07 | Check portable naming and conventional platform files | User content obeys lowercase portable rules; allowed platform names such as `AGENTS.md` pass | Component |
| B08 | Feed malformed YAML, invalid dates, enums, and duplicate source IDs | Lint reports all actionable errors without corrupting files | Integration |

### C. Source origins, registry, and raw lifecycle — 8 scenarios

| ID | Scenario | Expected result | Level |
|---|---|---|---|
| C01 | Create a new configured origin | Opaque UUID-based `origin_id` is created once; readable metadata is preserved | Component |
| C02 | Capture the same bytes twice from the same origin | One raw file and one source record remain; a second observation is appended | Integration |
| C03 | Capture changed bytes from the same origin | A new immutable raw file and source record are created with the same origin ID | Integration |
| C04 | Run A → B → A content reversion | Final observation attaches to the original A record; B remains; no duplicate A file appears | Integration |
| C05 | Capture identical bytes from different origins | Separate origin records, source records, and raw files remain | Integration |
| C06 | Present an incoming source that cannot be confidently matched | A new provisional origin is created with `review_required: true`; no automatic merge occurs | Component |
| C07 | Verify raw immutability and binary preservation | Stable raw files are never replaced; binary destination hash equals captured bytes | Integration |
| C08 | Determine current content for an origin with tied timestamps | Ordering by observed time, recorded time, transaction ID, and source ID is deterministic | Unit |

### D. Clean-repository transactions and recovery — 9 scenarios

| ID | Scenario | Expected result | Level |
|---|---|---|---|
| D01 | Begin an automated write in a clean repository | Lock acquired, plan staged, validation succeeds, one commit is created | End-to-end |
| D02 | Attempt a write with staged, tracked-modified, or non-ignored untracked files | Transaction refuses before touching content and reports dirty paths | Integration |
| D03 | Run two writers concurrently | One writer holds the lock; the second times out without modifying the repository | Integration |
| D04 | Attempt path traversal or symlink escape from transaction staging | Plan is rejected before live paths are changed | Integration |
| D05 | Trigger schema lint failure after applying target paths but before commit | Target paths restore to the starting commit; created paths are removed; repository returns clean | End-to-end |
| D06 | Trigger secret-scan failure | No commit is made; repository restores to starting state; secret is masked in output | End-to-end |
| D07 | Simulate process death before Git commit | Recovery sees no matching transaction commit and restores target paths from starting commit | End-to-end |
| D08 | Simulate process death after Git commit but before journal completion | Recovery finds exactly one matching trailer, verifies result hashes, and marks committed without rollback | End-to-end |
| D09 | Present ambiguous recovery: changed HEAD, duplicate trailer, or result mismatch | Journal becomes failed; automatic rollback is refused; operator guidance is printed | End-to-end |

### E. Search, freshness, and generated reports — 3 scenarios

| ID | Scenario | Expected result | Level |
|---|---|---|---|
| E01 | Search by title, summary, tags, and body with and without ripgrep | Relevant pages are returned with title/summary matches ranked first; Python fallback is equivalent enough | Integration |
| E02 | Report freshness for knowledge pages and runbooks | Fresh/overdue/unverified are derived; runbook evidence and execution-test status are separate; no files change | Integration |
| E03 | Generate index and activity reports | Reports derive from frontmatter and Git; running them does not alter authoritative content | Integration |

### F. Agent integration behavior — 3 scenarios

| ID | Scenario | Expected result | Level |
|---|---|---|---|
| F01 | Ask Hermes an installation-specific question with a fresh source-backed answer | Hermes retrieves Mnemosyne, uses the evidence level correctly, and cites or identifies the supporting source | Agent behavior |
| F02 | Ask for current state when the stored page is overdue | Hermes performs or requests live verification rather than presenting historical state as current | Agent behavior |
| F03 | Complete a non-coding task with durable value | Hermes records an appropriate decision, incident, runbook, or project update without forcing it into a software category | Agent behavior |

---

## 3. Phase mapping

| Phase | Scenarios required |
|---|---|
| Phase 1 — scaffold, init, models, lint | A01–A05, B01–B08 |
| Phase 2 — source registry and raw lifecycle | C01–C08 |
| Phase 3 — transactions and recovery | D01–D09 |
| Phase 4 — retrieval, freshness, and reports | E01–E03 |
| Phase 5 — Hermes integration | F01–F03 |

A phase is incomplete until every assigned scenario passes in an automated suite or, for agent behavior, in a reproducible evaluation harness.

---

## 4. Detailed acceptance notes

### A02 — initialization contents

A freshly initialized instance must include:

```text
README.md
AGENTS.md
config.yaml
.gitattributes
.gitignore
knowledge/infrastructure/
knowledge/services/
knowledge/agents/
knowledge/incidents/
projects/active/
projects/archive/
raw/inbox/.gitkeep
raw/_sources.yaml
platform/VERSION
platform/templates/*.md
integrations/hermes/SKILL.md
scratch/ (ignored)
```

It must also be a Git repository with a clean initial commit unless `--no-git` is explicitly introduced in a later release. v0.1 does not need `--no-git`.

### B03 — shared knowledge model

The test should parameterize all knowledge types rather than maintaining five near-duplicate suites. Type-specific validation includes:

- `last_tested` permitted only on runbooks
- Incident template contains resolution/timeline sections
- Decision template contains decision/context/consequences
- Service/entity/runbook path and type combinations are valid

Content-section presence may be a warning in v0.1; frontmatter correctness is an error.

### C06 — uncertain origin identity

This test protects the simplification that replaces derived canonical identity:

- Mnemosyne does not hash a locator into identity.
- It does not infer that two similar URLs, aliases, mailboxes, or filenames represent the same logical origin.
- It creates a new origin and marks it for review when the caller cannot provide a known origin ID.

### D05 and D06 — rollback authority

The test must confirm all of the following:

- `HEAD` remains the starting commit.
- Tracked target files match the starting tree byte-for-byte.
- Created target files are absent.
- The Git index is clean.
- Ignored transaction scratch remains available only when configured for diagnostics.
- No per-file backup directory is required.

### D08 — commit proof

A stale `committing` journal is considered successful only when:

- Exactly one reachable commit contains `Mnemosyne-Transaction: <id>` as an exact trailer.
- Every expected present path has the recorded hash in that commit.
- Every expected absent path is absent.

### F03 — general-purpose proof

At least three representative fixtures should be evaluated over time:

1. Administrative procedure, such as processing a vendor request
2. Personal or home-lab decision
3. Technical incident or runbook

Coding-related knowledge must also continue to work, but it is not the only behavior tested.

---

## 5. Quality gates

### Pull request gate

Every change to core behavior must pass:

```bash
python -m pytest
python -m mnemosyne --help
mnemosyne lint examples/home-lab-demo
```

Static checks recommended for the public repository:

```bash
ruff check .
ruff format --check .
mypy mnemosyne
```

### Release gate for `v0.1.0-alpha`

- All 36 scenarios pass on Linux.
- Windows and macOS smoke-test results are documented when runners are available; failures are non-blocking unless they expose data-loss or repository-corruption risk.
- The example wiki contains no real personal or client data.
- A new environment can install and complete the README quick start.
- One complete vertical workflow is demonstrated in a reproducible script or recording.
- SECURITY.md documents how to report secret-scanning or path-handling vulnerabilities.
- LICENSE contains the standard MIT text and `Copyright (c) 2026 Mnemosyne Project`.
- Package metadata declares `license = "MIT"` and includes `LICENSE`.
- CONTRIBUTING.md states that no CLA is required and contributions are submitted under MIT.
- Documentation identifies Hermes as the supported integration and other agents as best-effort/community-supported.

---

## 6. Deferred tests

The following are intentionally deferred until the corresponding feature exists:

- Generic multi-version migration framework
- Semantic/vector retrieval quality
- Multi-user concurrent editing
- Remote synchronization
- Web UI
- Database integration
- Distributed locks
- Platform-specific live verification adapters
- Automated cross-repository knowledge sharing

These are not missing v0.1 coverage; they are outside v0.1 scope.
