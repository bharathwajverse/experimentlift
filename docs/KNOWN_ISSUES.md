# Known issues

Updated: 2026-12-08.

M7 build-tool audit found `wheel==0.45.1` affected by
[CVE-2026-24049](https://github.com/advisories/GHSA-8rrh-rw8j-w5fx).
Builder/documentation pins now use audited 0.48.0, and the strict security
inventory includes that release build tool. The vulnerable unpack CLI was not
used by the build scripts; the known-high tool dependency was still replaced.

M6 dependency finding: the installed pytest 8.4.2 dev pin matched the moderate
Unix tmpdir advisory GHSA-6w46-j5rx-g56g. Both pins now use the listed fixed
9.0.3 release; local dependency consistency and fixed-snapshot audit pass.
The independent CI security gate passed PR #33 exact-head 47891174790 and post-merge 47892337303. This tooling fix does
not establish absence of unknown vulnerabilities or all shared-host tmpdir risk.

M6 availability findings (2026-12-07):

- **KI-028 (High):** synchronous JWT verification in async middleware blocked
  unrelated requests during JWKS/network delay. Local concurrent ping probe
  was 332.93 ms with a 300 ms stalled verifier. Dedicated bounded execution,
  explicit network timeout, cancellation-capacity and recovery regressions
  passed PR #30 exact-head CI `47756054003` and post-merge `47756571419`.
- **KI-029 (High before public exposure):** direct API callers bypassed web
  request-body limits and had no authenticated rate bound. The direct API now
  has actual-byte/time body bounds and bounded per-subject rate state in local
  tests and the same PR #30 CI. Multi-process/shared gateway, connection and unauthenticated ingress
  limits remain required; process-local protection is not distributed control.
- **KI-030 (Medium, open):** the executor bounds active verification count and
  caller wait, not native worker lifetime. PyJWT's socket timeout is per I/O;
  a trickling issuer or permanently stalled custom verifier can occupy a slot
  indefinitely. Python joins executor threads at process exit despite
  nonblocking shutdown. The current slice uses cancellable async HTTPS in the
  production factory and real OIDC fixture, with total deadlines and real
  trickle/cancellation/recovery regressions; PR #31 exact-head `47799556129` and
  post-merge `47800865013` passed all six CI jobs. Arbitrary
  injected synchronous verifiers retain this native lifetime limitation. OS DNS
  resolution/native library termination is not claimed forcibly interruptible.

| ID | Severity | Reproduction / evidence | Consequence | State |
|---|---|---|---|---|
| KI-001 | High | Reverse allocation mapping order. | Assignment changed for equivalent allocation. | Resolved by canonical arm order; regression test passes |
| KI-002 | High | Analyze unequal arm sizes and inspect expected cells. | Fisher fallback selection could be wrong. | Resolved with row/column marginal formula and regression |
| KI-003 | High | Reuse an idempotency key with changed payload. | Conflict was silently discarded. | Resolved; changed payload now rejected |
| KI-004 | High | Analyze default missing outcomes. | Displayed conversion denominator differed from ITT effect. | Resolved; assigned denominator used consistently |
| KI-005 | Medium | Inspect report schema. | Wald diagnostic CI was absent. | Resolved in report v0.2 with independent reference test |
| KI-006 | Medium | Supply arm-asymmetric exposures. | Differential exposure was not diagnosed. | Resolved with optional diagnostic rates/test |
| KI-007 | Medium | Supply naive timestamps or out-of-window assignment. | Validation was incomplete. | Resolved with model/analysis validators |
| KI-008 | Medium | Review A/A operating-characteristic output. | Only positive wins and no Monte Carlo interval were reported. | Resolved with decision rate, Wilson intervals and coverage |
| KI-009 | Process | Inspect local/remote history and compare `main` SHAs. | Initial absence of reviewable history is resolved. | Resolved; bootstrap commit `cba2539656e97e91a725f950ab6c770ea7333685` is present on remote `main` |
| KI-010 | Local test limitation | Historically no local Docker/PostgreSQL existed during M0–M6; as of 2026-12-08 Docker Desktop provides a disposable local `postgres:16` container (`127.0.0.1:15432`) for Windows PG/migration suites. | Resolved locally for native Windows PG16 testing (`215 passed` + `2 migration passed`); Linux container/Node 24/Trivy gates remain separate from Windows evidence | Open for Linux container tooling when offline/unavailable; Windows local PG resolved |
| KI-011 | Low | Install the built wheel in isolated environments locally and in GitHub Actions. | Packaging/install compatibility is now demonstrated on local Python 3.11 and Linux Python 3.11–3.14. | Resolved; Actions run `44875593856` passed all four artifact-install jobs |
| KI-012 | High | Supply NaN/infinite or mutate validated allocation. | SRM could fail open and frozen configuration could change. | Resolved with finite validation, immutable serializable allocation and regressions |
| KI-013 | High | Analyze records created for another experiment revision. | Foreign data could be attributed to the current configuration. | Resolved with required experiment/revision provenance and mismatch rejection |
| KI-014 | High | Supply pre-assignment or post-analysis outcomes/exposures/assignments. | Pre-treatment or unavailable future data could affect results. | Resolved with assignment-relative analysis cutoff enforcement |
| KI-015 | High | Compare sparse simulation decision with production. | Simulation used different correction/routing and overstated sparse wins. | Resolved by sharing production statistics helper; sparse Fisher regression passes |
| KI-016 | Medium | Render both critical issues and warnings or ignore an exposure. | Markdown could suppress warnings and ignored-exposure warning was absent. | Resolved with separate rendering and post-exposure warning calculation |
| KI-017 | High | Force the Newcombe interval computation to fail. | The analysis substituted a fabricated `(-1.0, 1.0)` decision interval. | Resolved; raises typed `StatisticUnavailableError` naming Newcombe (`tests/test_analysis.py::test_newcombe_failure_is_not_papered_over_with_fabricated_bounds`) |
| KI-018 | Medium | Supply exposure records outside the window or for an unassigned participant. | Ignored exposures were counted as ignored outcome events. | Resolved; separate `ignored_exposures` field and distinct `out_of_window_or_unassigned_exposures_ignored` warning |
| KI-019 | High | Analyze a configuration where one arm has zero assignments. | Report could claim `COMPLETE/VALID` with no estimate from that arm. | Resolved; critical `arm_without_assignments` issue forces `INVALID` |
| KI-020 | Low | Inspect package resolution inputs and release packaging. | Python direct constraints and transitive dependencies across Python 3.11–3.14 resolve online without a universal cross-platform hash lockfile; official Linux x86_64/Python 3.12 releases retain an exact SHA-256-verified binary wheelhouse (`runtime-dependencies.json`). | Policy documented in [GOVERNANCE.md](GOVERNANCE.md); Linux release closure hash-verified, universal cross-OS lock deferred |
| KI-021 | Process | Inspect public repository metadata, `LICENSE`, and `pyproject.toml`. | Owner selected MIT License (`bharathwajverse`, 2026); `LICENSE`, `pyproject.toml`, `README.md`, and docs synchronized. Third-party dependencies retain their own licenses. | Resolved (`LICENSE`, `pyproject.toml`) |
| KI-022 | Process | Query `main` branch protection through the authenticated GitHub API. | 2026-12-08 authenticated GET readback confirms all eight CI contexts (`Dependency and source security`, `PostgreSQL 16 integration`, `Next.js and browser workflows`, `Python 3.11`–`3.14`, and `Release readiness / Artifact and private deployment`) pinned to GitHub Actions app 15368, strict up-to-date checks, admin enforcement, required PR, conversation resolution, and force-push/deletion disabled. Approval count is zero; human approval is not enforced. | Resolved for all eight accepted contexts; independent review remains project process |
| KI-023 | Low | Inspect annotations from Actions runs before and after upgrading action runtimes. | `checkout@v4` and `setup-python@v5` targeted deprecated Node.js 20; pinned v5/v6 upgrades removed the warnings. | Resolved; PR run `44876024706` and post-merge run `44876111286` passed all four jobs with zero annotations |
| KI-024 | High | Initial draft of M1 migration imported mutable application `Base.metadata`. | A later ORM edit could rewrite historical bootstrap DDL; old databases and fresh installations could diverge. | Resolved with explicit frozen DDL; migration test `test_upgrade_downgrade_reupgrade_and_drift` passed against real PostgreSQL 16 in CI run `44909032886` |
| KI-025 | Medium | Local Docker daemon is unavailable; the configured index has no SQLAlchemy distribution, and direct PyPI resolution cannot find `greenlet` for this environment. | Local PostgreSQL checks cannot run; CI must install dependencies and run against PostgreSQL 16. | Resolved by CI evidence: run `44909032886` `PostgreSQL 16 integration` passed 1 migration + 10 integration + 65 regression tests with no skips. Local service still absent (KI-010) |
| KI-026 | High | In one flush, `tests/test_db_postgres.py` pending `Workspace` + `Experiment` produced `INSERT INTO experiments` before `workspaces`, rejected by `fk_experiment_workspace` (CI run `44887532959`, `10 failed`). | Models declare table-level FKs with no `relationship()`s, so SQLAlchemy has no dependency edges and tie-breaks on mapper name; `"Experiment"` sorts before `"Workspace"`. Also made `test_revision_cannot_be_inserted_active` pass for the wrong reason (`IntegrityError` is a `DBAPIError`) without ever reaching the revision guard. | Resolved by flushing each parent before its children in the two affected tests and documenting the contract in `src/experimentlift/db/models.py`; DB-free probe confirmed `workspaces → experiments → experiment_revisions → variants`, and CI run `44909032886` passed all 10 integration tests |
| KI-027 | High | With one transaction holding an uncommitted variant allocation change, a concurrent revision activation committed against the old allocations (`tests/test_db_postgres.py::test_variant_change_cannot_race_with_activation`; CI run `45652067417`: 1 failed, 10 passed). | Activation could succeed, then the variant edit could commit and invalidate the supposedly frozen allocation. The metric guard had the same serialization gap. | Resolved by locking the parent revision row in both write guards until commit; PostgreSQL 16 CI run `45652442606` passed both concurrency regressions (12/12 integration), migration (1) and baseline (65) |

## In-session adversarial review conclusions (2026-11-21)

Reviewed all eight source modules end to end:

| Module | Conclusion |
|---|---|
| `analysis.py` | KI-001–KI-008, KI-012–KI-019 findings above; all repaired with regressions |
| `models.py` | Frozen schemas, revision provenance, finite/immutable allocation; no additional defects |
| `report.py` | JSON round-trip and non-estimable Markdown covered by `tests/test_report.py`; no additional defects |
| `cli.py` | Synthetic-only scenario, fixed seed, no provider dependency; no additional defects |
| `power.py` | Planning-only normal approximation, documented as such; no additional defects |
| `simulation.py` | Reuses production `calculate_proportion_statistics`; parity regression passes; no additional defects |
| `generator.py` | Seeded synthetic generation with explicit synthetic labels; no additional defects |
| `__init__.py` | Package docstring only; no defects |

Probes that were adjudicated as non-defects and dismissed:

- `nan` score-test path — unreachable; inputs route to Fisher instead.
- `total_assigned == 0` SRM guard — guarded; no fail-open.
- Degenerate Newcombe probes `(0,1,0,1)`, `(1,1000000,0,1000000)`, `(999999,1000000,1000000,1000000)` — all returned finite intervals.
- `(5,10,5,10)`, `(0,100,0,100)`, `(100,100,100,100)`, `(3,100,2,100)` — all finite, no spurious warnings.

Limitation: the delegated independent review process could not run (provider usage limit), so this in-session pass substitutes for it and is disclosed as such.
