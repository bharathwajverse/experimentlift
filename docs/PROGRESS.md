# Progress

## Current phase: M0 PASS; M1 PASS; M2 PASS; M3 PASS; M4 PASS; M5 PASS; M6 PASS; M7 PASS (`v0.2.0`)

M6 PR #33 exact-head `47891174790` and post-merge `47892337303` passed all
seven jobs on accepted main `61468c56ea8045a54f64afc9c06401c23554ac82`.
PostgreSQL: 199 tests plus two migration checks, 94.30% package coverage.
Web: 47 unit tests, 25 browser tests with two explicit viewport skips, plus
real disposable OIDC. All predefined measurement targets passed; precise
measurements and limitations are in [reliability](RELIABILITY.md).
M7 is now being implemented; packaging/deployment/release evidence is pending.

## M7 accepted release evidence (`v0.2.0`)

- **PR #35 (`feat/m7-release-readiness`, exact head `fc4369c450e5c81216aed40c0e2364d276cb3768`)**: CI run `48112402039` passed all **8/8** jobs (`Dependency and source security`, `Next.js and browser workflows`, `PostgreSQL 16 integration`, `Python 3.11`–`3.14`, and `Release readiness / Artifact and private deployment`).
- **Merged `main` (`7b05b3ec34fdc96c8b407cbff9c43262f759c54a`)**: Post-merge CI run `48113680611` passed all **8/8** jobs; `main` branch protection updated and read back with all 8 required checks pinned to GitHub Actions app `15368`.
- **Published Release (`v0.2.0`)**: Release workflow `48115097992` (`verify-tag`, `artifacts`, `publish`) succeeded and published `https://github.com/bharathwajverse/experimentlift/releases/tag/v0.2.0`. All 6 public assets (`experimentlift-0.2.0-py3-none-any.whl`, `experimentlift-source-v0.2.0.zip`, `experimentlift-web-v0.2.0.zip`, `experimentlift-runtime-linux-py312-v0.2.0.zip`, `release-manifest.json`, `SHA256SUMS`) were downloaded and verified via `scripts/verify_release.py --sha 7b05b3ec34fdc96c8b407cbff9c43262f759c54a --require-clean`. Issue #34 closed.
- **Local Windows + Docker PG16 / container verification**:
  - `tests/test_api_runtime.py` + `tests/test_deployment_postgres.py`: `6 passed` against local Docker `postgres:16` (`127.0.0.1:15432`).
  - Full non-migration suite (`--ignore=tests/test_db_migration.py --cov=experimentlift --cov-fail-under=80`): `215 passed` in `104.57s`, `94.13%` package coverage.
  - Migration round-trip suite (`tests/test_db_migration.py`): `2 passed` in `9.85s`.
  - Isolated wheel (`experimentlift-0.2.0-py3-none-any.whl`): `pip check` clean, `experimentlift-api --help` & `experimentlift --help` exit 0, `License-Expression: MIT`, `scripts/rehearse_demo.py` (`0.0306` RD, `SYNTHETIC`).
  - Distroless `gcr.io/distroless/cc-debian13` (`api`/`migrate`) & `node:24-alpine` (`web`) nonroot `10001:10001` containers built locally, read-only web HTTP 200 verified, and Trivy `0.77.0 --severity HIGH,CRITICAL --exit-code 1` passed (`api`: 0 HIGH/CRITICAL, 30 MEDIUM, 14 LOW; `web`: 0 CVEs); `bandit` 0 issues, `npm audit` 0 vulnerabilities.
  - No public application deployment, paid AI provider, or real participant data is claimed.

## Historical milestone implementation record

M5's final UI merged in PR #28 at `70143f8`; exact-head run `47753316453`
and post-merge run `47753660355` passed all six jobs. The earlier code run
below retains detailed unit/browser/coverage evidence. M6 is now in progress.

The first M6 auth/edge slice has local regressions for a stalled verifier,
concurrent public route, worker saturation, client timeout/cancellation,
recovery, actual streamed body limits and per-subject request rates. Local
suite: 123 passed, 32 PostgreSQL-only skips before two additional focused edge/lifecycle tests; all 13 boundary tests pass. A single diagnostic with a 300 ms
blocking verifier measured public-ping elapsed time of 332.93 ms before repair
and 5.46 ms afterward on local Windows/Python 3.11. This is a reproduction
probe, not a representative p50/p95 or production capacity claim. Real CI,
independent review and later M6 measurements remain gates. PR #30 subsequently
passed exact-head CI `47756054003` and post-merge `47756571419`, all six jobs
each, including 155 PostgreSQL tests plus two migration checks and 94.14%
package coverage.

The next M6 slice replaces production PyJWT network retrieval with an async
HTTPS client: two-second total verification deadline, 64 KiB raw identity
responses, 32-key/2048–8192-bit RSA bounds, five-minute cache, singleflight
refresh and one-second global refresh cooldown. Production factory and actual
OIDC browser fixture use this transport. Synchronous injected verifiers remain
compatible through bounded native execution, with the KI-030 lifetime caveat.
Test-first real HTTPS stall/trickle, cancellation, hostile documents, rotation,
claim/signature rejection and recovery checks passed PR #31 exact-head CI
`47799556129` and post-merge `47800865013`, all six jobs each. PostgreSQL ran
190 tests plus two migration checks with 94.21% package coverage. No whole-M6
performance claim is made.

The current M6 slice bounds AI proposal history with default 20/maximum 100
records, scoped UUID keyset cursors and joined decision/actor reads. Six new
HTTP checks first failed for ignored limits/cursors and unbounded default;
the updated API suite passes 11 tests locally. A new synthetic PostgreSQL
1000-generation/500-decision fixture checks all pages, timestamp ties, actors,
hashes, cursor scope and constant repository SELECT counts, and emits observed
warm-page p50/p95, original N+1 query cost and EXPLAIN ANALYZE into CI logs.
PR #32 exact-head `47825858444` and post-merge `47827530276` passed all six jobs:
198 PostgreSQL tests plus two migrations, 94.30% coverage. Warm 100-row history
reads measured p50 10.064 ms/p95 14.641 ms; first/cursor pages use one/two
SELECTs, compared with 1,501 for the original 1,000-row all-history shape.
These are repository measurements with different returned row counts, not an
end-to-end equal-work speedup claim.

The remaining M6 slice adds real API/report and production-page measurements,
four-worker bounded reads, failed-read recovery, dependency/SAST CI and an
updated threat review. Targets/datasets are defined in [reliability](RELIABILITY.md).
The initial Python audit's moderate pytest advisory is fixed by synchronizing
both pins to 9.0.3. Local full suite: 166 passed, 35 PostgreSQL-only skips;
dependency consistency, fixed-snapshot Python audit, current Bandit, web lockfile
audit, web typecheck and 47 web unit tests pass. Web coverage remains 87.03%
statements/89.30% lines. New PG/browser measurements and the seventh CI security
job are not yet accepted; exact-head and post-merge CI remain gates.

M5's planning/history backend slice merged in PR #27 at `b81882f`;
exact-head CI `47689100327` and post-merge `47689481959` passed all six jobs.
PostgreSQL ran 142 tests plus two migration checks, with 94.15% package coverage.
PR #28 adds reviewed setup, an unsaved planning preview, typed
immutable report history, full uncertainty and fail-closed EvidenceGuard
explanations. Code head `e0565af` passed all six CI jobs in run `47752814093`:
47 web unit tests, 24 PostgreSQL-backed browser tests at three widths and the
real OIDC test. Web coverage is 87.03% statements and 89.30% lines; branches
are 77.69%, functions 81.66%. Independent final review found no code blocker.
Synthetic visual inspection at 360/768/1280px verified the reference metrics,
full interval, inconclusive label, keyboard table focus and no page overflow.
That visual pass used intercepted responses; actual API behavior is separately
verified by CI. Merge and post-merge verification passed as recorded above.
Statistical formulas remain unchanged.

M4 meets the frontend foundation exit criteria. Independent closeout review
found no remaining blocker against the roadmap's M4 scope. The disposable OIDC
integration in PR #24 merged at `a1dfd6b`; exact-head run `47647775033` and
post-merge run `47648109429` passed all six jobs. It exercises code and S256 PKCE,
the real Auth.js callbacks and API JWT verifier, signed ID/access token
audience separation, private session JSON and logout against PostgreSQL.
Protocol tests cover one-use codes, mismatch/expiry and exact callback rules.
An external production identity provider remains unconfigured and unverified.

Web PR #22 merged at `e169820`; exact-head run
`47644837962` passed all six jobs, including 25 web unit tests and 12 browser
tests (owner/member/foreign access and keyboard navigation at three widths).
Post-merge run `47645074765` passed all six jobs. A local Chrome visual pass
at 360/768/1280px inspected synthetic workspace, member detail and denied-access
views: no horizontal overflow, readable wrapping and a visible solid skip-link
focus outline. This used intercepted synthetic API responses; actual database
flows are covered separately by CI. A full manual assistive-technology audit
remains unverified; the scoped visual findings above do not claim one.
List API PR #21 merged at `408b493` and post-merge run `47615392293`
passed all five jobs. Independent review fixes
cover bounded mutation bodies, strong session secrets and reachable paged
revision history. Direct route, session privacy, workspace navigation and owner
draft/activation tests give full-source coverage of 84.13% statements and 86.03% lines;
CI enforces 80% for both. Branch coverage is 71.65% and functions 76.27%,
reported separately rather than implied to meet 80%.
Real sign-in is verified with the disposable HTTPS provider. Production
provider compatibility and public deployment belong to later delivery gates.

M3 provider-neutral synthetic AI proposals merged in PR #18 at `429a1de`;
issue #17 is closed. Its exact PR head passed all five jobs in CI run
`47613718944`, and post-merge `main` run `47613913400` passed all five jobs.
The amended code run `47613501959` measured 131 PostgreSQL 16 tests and
93.93% package coverage. Independent review identified an implicit synthetic
source default; a test-first fix made provenance explicit, and PostgreSQL
tests assert that an expired worker cannot complete after lease reclamation.
This is a synthetic no-network demo, not a paid AI integration or public
deployment.

M2's authenticated PostgreSQL API is on `main` through PRs #7, #9, #10, #11,
#12, #13 and #15. It supports workspace-scoped experiment/revision lifecycle,
deterministic durable assignment, replay-safe event/exposure ingestion, and
append-only versioned analyses. PR #13's synthetic two-arm API-to-database
test completed a measurement window and independently checked the `COMPLETE`,
`VALID`, inconclusive report against its inputs. Its final PR run
`47534456801` and post-merge `main` run `47534641941` passed PostgreSQL 16
and Python 3.11–3.14, all five jobs on each exact commit. The local suite has
93 passing tests and 27 PostgreSQL-only skips; local PostgreSQL is unavailable.

Independent reviews of the M2 slices found and resolved input, replay,
isolation, clock and startup compatibility defects before merge. The report's
`SYNTHETIC`/`OBSERVED` source is declared by the caller, not independently
attested. A public deployment still requires gateway request-size/rate limits;
no public service or real customer data processing is claimed. M2 closeout
passed full-suite PostgreSQL 16 coverage at 94.16% (118 tests) on PR #14's
exact head, CI run `47609448204`. PR #14 merged at `720302a6f89a0f9d4705424ef15c6629ff5aaaed`;
post-merge main run `47609850748` passed all five jobs, and issue #6 is closed.
The detailed evidence is in `VERIFICATION_MATRIX.md`.

## Earlier M1 status and historical audit

The sections below record earlier checkpoints. Statements about missing
FastAPI or a blocked Phase 3 describe those historical checkpoints, not the
current M2 implementation.

M0 merged at `3226b7eef9cf3b21007462fd24cc8c5130d43080` with
post-merge CI run `44876504981` passing Python 3.11–3.14.

**M1 PostgreSQL evidence is now demonstrated in CI.** Branch
`feat/m1-postgresql-foundation` (PR #3) reaches SHA
`110c323fad1a9e582d582b485c41911236e41f35`; Actions run `45652442606`
completed `success` with 5/5 jobs green — `PostgreSQL 16 integration`,
`Python 3.11`, `Python 3.12`, `Python 3.13`, `Python 3.14`. The PostgreSQL
job reported `1 passed` (migration), `12 passed` (integration) and `65 passed`
(statistical baseline), with no skips, confirming
`EXPERIMENTLIFT_TEST_DATABASE_URL` was set and tests hit a real
`postgres:16` service. Server logs show each immutability guard rejecting the
invalid write it exists to reject.

**M1 merged** as PR #3 at `c9fd52bb08b949501dd592d81d717691e1963028`.
Post-merge Actions run `45653341203` passed all five jobs on that exact
`main` SHA. M1 is PASS; no M2 work has begun.

Repair history for the M1 feature branch (now merged):

- `3fe427d` added the schema, Alembic config, migration and CI job.
- `95b310e` added revision/variant/history immutability guards and closed a
  hole where a metric could move between revisions; CI run `44887532959`
  then failed the PostgreSQL job (`10 failed`, `fk_experiment_workspace`).
- Root cause: the models intentionally declare table-level
  `ForeignKeyConstraint`s with no ORM `relationship()`s, so a `Session`
  derives no parent/child dependency edges and falls back to mapper-name
  ordering — `"Experiment"` sorts before `"Workspace"`, so a single flush
  emitting a child before its parent is rejected by PostgreSQL.
  Reproduced DB-free with a mock-engine probe (first INSERT was `experiments`).
- `c80b8c7` ordered parent flushes before child inserts in the affected tests
  and documented the flush-order contract in `models.py`; the probe then
  observed `workspaces`, `experiments`, `experiment_revisions`, `variants`.
  Production `store.py` paths use Core inserts and were unaffected.
- `681c370` added a concurrent-activation reproducer. CI run `45652067417`
  failed it (`1 failed, 10 passed`): activation committed against old variant
  allocations while a variant edit was uncommitted.
- `110c323` serialized variant and metric edits with activation by locking
  the parent revision row. CI run `45652442606` passed both race regressions,
  the migration round trip, and all statistical tests.

Implemented: configuration validation, deterministic HMAC allocation with
in-process first-assignment persistence, terminal outcomes, dedupe,
fixed-horizon analysis, validity gates, reports, seeded simulation checks and
CLI, plus the M1 persistence foundation (12 workspace-scoped tables, frozen
initial migration, immutability triggers, assignment/event idempotency with
typed conflicts).

Not implemented: FastAPI, authz, durable audit-event ingestion, durable exposure
ingestion, creative storage, AI generation, frontend, Docker configuration,
deployment, production observability, deletion workflow, provider
integrations or real-world validation. The `ai_generations` table is deferred
until a documented AI-milestone requirement exists.

The 2026-11-21 audit first ran the pre-audit suite, then repaired the
documented gaps test-first. Current local evidence is 65 passing tests,
successful `compileall`, `pip check`, JSON/Markdown CLI smoke tests and
a clean whitespace scan of all source/documentation candidates. The in-session
adversarial review of all eight modules is complete (see `KNOWN_ISSUES.md`); the
independent external review could not run because the provider usage limit was
reached, and that limitation is recorded.
Phase 3 has not started: its PostgreSQL gate is BLOCKED. `docker version` cannot
reach the Docker Desktop Linux engine, no `psql`/`pg_ctl`/`initdb`/`postgres`
binary exists on PATH, and `localhost:5432` refuses connections. Because Phase 3
acceptance requires real PostgreSQL migration, API and database E2E evidence,
no Phase 3 code was written; see `DECISION_LOG.md` for the gate decision.

## Gate decision (2026-11-21)

- Phase 0–2: **PASS** — 14/14 P02 requirements PASS, 0 FAIL, 0 NOT TESTED;
  65 collected tests pass, `compileall` and `pip check` succeed, JSON and
  Markdown CLI smoke runs exit 0 and label output `SYNTHETIC`.
- Phase 3: **BLOCKED** — local PostgreSQL absent (no daemon, no binaries,
  closed port 5432); Phase 3 implementation deliberately deferred. This block
  is about *local* availability only: CI supplies a disposable `postgres:16`
  service, which is how M1 was verified.
- M1: **PASS** — PR #3 merged and post-merge CI on `main` passed; see the
  M1 gate section below.
- Open, disclosed limitations: KI-010 (local PostgreSQL), KI-020 (transitive
  lock policy), KI-021 (project license), KI-022 (branch protection), and
  external Phase 0–2 review unavailable.

## M1 gate: PASS on merged `main` (2026-11-25)

- Feature branch `feat/m1-postgresql-foundation`, fix SHA
  `110c323fad1a9e582d582b485c41911236e41f35`, merged via PR #3.
- Actions run `45652442606` concluded `success`; 5/5 jobs green:
  `PostgreSQL 16 integration` (`139340220768`), `Python 3.11`, `3.12`, `3.13`,
  `3.14`.
- PostgreSQL job evidence: `1 passed in 1.93s` (migration upgrade/downgrade/
  re-upgrade/drift), `12 passed in 1.90s` (integration), `65 passed in 3.61s`
  (statistical baseline). No skips, so the real-database path executed.
- Server-side log confirms each guard rejected the invalid write it exists to
  reject: `activated revision is immutable`, `activated revision variants are
  immutable`, `revisions must be inserted as draft`, `metric identity is
  immutable`, `experiment identity is immutable`, `immutable historical row`,
  plus the FK and unique-constraint rejections.
- Failed predecessor run `44887532959` at `95b310e` (`10 failed`,
  `fk_experiment_workspace`) is repaired by `c80b8c7` and recorded as KI-026.
- Independent security-review agent found no critical/high findings; its
  trigger-owner and destructive-downgrade caveats are documented in
  `docs/DATABASE_SCHEMA.md`. The separate code-review agent failed to start
  (provider usage limit); a distinct in-session adversarial diff review
  found the concurrency bug and produced RED/GREEN CI evidence. This is
  **not** represented as a successful second independent agent review.
- PR #3 merged at `c9fd52bb08b949501dd592d81d717691e1963028`; the
  remote `main` SHA matched, and post-merge run `45653341203` passed the
  PostgreSQL integration job and Python 3.11–3.14 matrix (5/5). Local
  PostgreSQL remains unavailable (KI-010).

## M0 gate: PASS (2026-11-21)

- Reproduced 65 passing tests in the existing environment.
- A new temporary Python 3.11 environment installed `.[dev]`; `pip check` and
  all 65 tests passed there.
- Built `experimentlift-0.1.0-py3-none-any.whl`, installed it into a second
  clean environment, and passed `pip check`, all 65 tests and the JSON CLI smoke.
- Verified authenticated GitHub account `bharathwajverse`, author-email
  attribution, the empty public target repository and default branch `main`.
- Configured local `main`, verified local author config and added the expected
  `origin`.
- Added SHA-pinned, read-only GitHub Actions CI that installs the built wheel in
  a fresh environment across Python 3.11–3.14.
- Independent M0 review found one high issue (editable install did not exercise
  the wheel); it was repaired before commit. The follow-up review found no
  critical/high blockers.
- Bootstrap commit `cba2539656e97e91a725f950ab6c770ea7333685` was pushed to
  remote `main`; local and remote SHAs matched.
- GitHub Actions run `44875593856` passed on that exact SHA. Python 3.11, 3.12,
  3.13 and 3.14 each built and installed the wheel, passed `pip check`, import,
  compile, all 65 tests, and JSON/Markdown CLI smokes.
- KI-009 and KI-011 are closed by remote history and clean cross-version CI
  evidence. Branch protection is not enabled (KI-022).
- PR CI annotations exposed deprecated Node.js 20 action runtimes (KI-023);
  action pins were upgraded to `checkout@v5` and `setup-python@v6`. PR run
  `44876024706` and post-merge run `44876111286` passed all four Python jobs
  with zero annotations.
- PR #1 was squash-merged as `472e80a553122f859c533049aa2e57940b8631d2`;
  local and remote `main` matched before this final evidence update.

## Phase 3 unblock prerequisites

1. Reachable PostgreSQL 16+ instance accepting connections on an approved
   disposable port. **Satisfied for M1 verification via the CI
   `postgres:16` service**; still unsatisfied *locally* (no Docker engine, no
   `psql`/`pg_ctl`/`initdb`/`postgres`, closed port 5432), so any Phase 3 E2E
   work must either run in CI or wait for a local server (KI-010).
2. Approval to add/install SQLAlchemy/Alembic/FastAPI/uvicorn/test
   dependencies. **Partially satisfied**: SQLAlchemy 2.0.58, Alembic 1.18.5,
   Mako 1.4.3, psycopg 3.3.9 and psycopg-binary 3.3.9 are installed and
   pinned for M1; FastAPI/uvicorn are not yet added. Transitive locking policy
   remains open (KI-020).
3. Then implement migrations, lifecycle rules, authentication and workspace
   authorization, with PostgreSQL-backed API and database E2E tests.
