# ExperimentLift

[![CI](https://github.com/bharathwajverse/experimentlift/actions/workflows/ci.yml/badge.svg)](https://github.com/bharathwajverse/experimentlift/actions/workflows/ci.yml)

ExperimentLift helps teams design fixed-horizon, two-arm marketing experiments and interpret evidence without turning uncertain results into confident claims. It combines a Python statistical core, authenticated PostgreSQL API, accessible Next.js application and review-gated AI proposal workflow.

All demonstrations are **synthetic**. No public deployment, paid AI integration, external production identity provider or real customer-data operation is verified.

## Run a synthetic analysis

Python 3.11+:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m experimentlift.cli run --scenario ab_known_effect --format markdown
```

The fixed-seed fixture produces `COMPLETE`, `VALID`, `win` and a 3.06 percentage point absolute conversion difference. This is a synthetic example, not a campaign result. JSON is available with `--format json`. The CLI needs no database, identity provider or API key.

## What is implemented

| Capability | Behavior | Evidence |
|---|---|---|
| Statistical core | Frozen revision configuration; deterministic assignment; deduplicated evidence; fixed-horizon intention-to-treat analysis; SRM/missing-outcome gates; score/Fisher tests and Newcombe intervals | [Statistical design](docs/STATISTICAL_DESIGN.md), independent reference tests |
| Durable API | PostgreSQL 16 migrations; OIDC identity and workspace membership; owner/member controls; revision lifecycle; idempotent assignment/ingestion; immutable report hashes/history | [API contract](docs/API_SPEC.md), [schema](docs/DATABASE_SCHEMA.md) |
| AI assistance | Provider-neutral bounded brief/hypothesis/creative proposals, durable provenance, explicit human approval/rejection and failure isolation; deterministic demo adapter | [Verification matrix](docs/VERIFICATION_MATRIX.md); no paid provider claimed |
| Web application | Responsive Next.js workspace views, reviewed draft setup, planning preview, explicit activation/closure, paged report history and accessible uncertainty/validity explanations | [Web setup](web/README.md), PostgreSQL browser/disposable OIDC tests |
| EvidenceGuard | Provisional, contradictory or invalid evidence cannot become an actionable win; uncertainty, diagnostics, provenance and assigned denominators remain visible | [Test strategy](docs/TEST_STRATEGY.md), M5 evidence |
| Reliability | Bounded identity/body/rate/history work, cancellation/recovery tests, actual synthetic API/page measurements, dependency/SAST CI | [Measurements](docs/RELIABILITY.md), [security](docs/SECURITY_PRIVACY.md) |
| Release candidate | v0.2.0 source/wheel/standalone-web packaging, checksums/build metadata, configuration validation, DB/schema readiness, nonroot containers and private deployment/rollback rehearsal | [Deployment runbook](docs/DEPLOYMENT.md); M7 acceptance pending CI/release verification |

M0-M6 are accepted. M6 PR #33 exact-head CI `47891174790` and post-merge `47892337303` passed all seven jobs: 199 PostgreSQL tests plus two migration checks, 94.30% package coverage, 47 web unit tests, 25 browser passes/two explicit viewport skips and a real disposable OIDC exchange. Measurements describe synthetic fixtures, not production capacity.

## Application and release setup

The [deployment runbook](docs/DEPLOYMENT.md) documents environment keys, separate migration/runtime privileges, verified artifacts, private startup, readiness and rollback. [Web instructions](web/README.md) cover OIDC callbacks and local checks. Start with the empty-secret [.env.example](.env.example).

Migration tests/rehearsals require disposable PostgreSQL 16. Local Docker Desktop on Windows provides a disposable `postgres:16` instance for native Windows regression and migration tests, while official Linux x86_64/Python 3.12 runtime closures, Node 24 web checks, container builds, and Trivy scans require a Linux Docker/CI environment. The CLI is separate from the API-to-database workflow. API `SYNTHETIC`/`OBSERVED` labels are caller declarations, not independent attestation. Public ingress, distributed rate limiting, external identity provisioning, backups and operations require separate deployment review.

## Project and evidence

Read the [roadmap](docs/MASTER_ROADMAP.md), [verification matrix](docs/VERIFICATION_MATRIX.md), [progress](docs/PROGRESS.md), [known issues](docs/KNOWN_ISSUES.md), [governance policy](docs/GOVERNANCE.md) and [contributing guide](CONTRIBUTING.md). Official Linux/Python 3.12 release runtimes use a SHA-256-verified retained wheelhouse, whereas cross-platform developer installs resolve online without a universal cross-OS hash lock (KI-020). Main requires the seven accepted CI contexts and an up-to-date pull request, including admins; approval count is zero, so independent review is project process rather than an enforced human-approval requirement. New M7 check enforcement awaits successful observation.

ExperimentLift is licensed under the [MIT License](LICENSE) (`Copyright (c) 2026 bharathwajverse`); third-party dependencies retain their own declared licenses.
