# ExperimentLift

[![CI](https://github.com/bharathwajverse/experimentlift/actions/workflows/ci.yml/badge.svg)](https://github.com/bharathwajverse/experimentlift/actions/workflows/ci.yml)

ExperimentLift is an evidence-first toolkit for **fixed-horizon, two-arm marketing experiments**. Today it provides a reproducible synthetic demo, deterministic assignment, guarded conversion analysis, and a PostgreSQL persistence foundation. It is an early research build, not a hosted marketing platform.

## Run the synthetic demo

Requires Python 3.11 or newer. On Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m experimentlift.cli run --scenario ab_known_effect --format markdown
```

The fixed-seed demo reports `COMPLETE`, `VALID`, and a `win` verdict with a 3.06% absolute conversion difference. **This is synthetic data, not evidence of a real campaign result.** JSON output is available with `--format json`. Read the [statistical design](docs/STATISTICAL_DESIGN.md) before interpreting any result.

## What exists today

| Capability | Current implementation | Evidence |
| --- | --- | --- |
| Experiment core | Frozen typed configuration, revision-bound deterministic assignment, event deduplication, fixed-horizon intention-to-treat analysis | [Verification matrix](docs/VERIFICATION_MATRIX.md), [tests](tests) |
| Validity checks | Sample-ratio mismatch and missing-outcome gates, score or Fisher test, Newcombe confidence interval, seeded simulation checks | [Statistical design](docs/STATISTICAL_DESIGN.md), [test strategy](docs/TEST_STRATEGY.md) |
| Persistence foundation | PostgreSQL 16 schema, frozen initial migration, assignment and event transaction helpers | [M1 evidence](docs/PROGRESS.md), [database schema](docs/DATABASE_SCHEMA.md) |
| API first slice | OIDC bearer verification and workspace-scoped experiment create/read with PostgreSQL persistence | [API contract](docs/API_SPEC.md), [M2 evidence](docs/PROGRESS.md) |

The CLI uses local synthetic data and in-process assignment state; it does not yet run through the API or database. The M1 migration and integration tests, and the first M2 API persistence tests, passed against a disposable PostgreSQL 16 service in CI. A local run without that service reports 80 passed and 14 PostgreSQL tests skipped; it does not verify the database paths locally. Run migration tests only against an explicitly disposable database: `alembic downgrade base` destroys M1 data.

## Project status

M0 and M1 are complete. [M2](docs/MASTER_ROADMAP.md) is in progress: its first authenticated create/read API slice is merged and verified in post-merge CI, while the rest of the durable lifecycle remains open. There is **no frontend, AI provider, email integration, production deployment, or real customer data processing** today. See [progress](docs/PROGRESS.md), the [verification matrix](docs/VERIFICATION_MATRIX.md), and [known issues](docs/KNOWN_ISSUES.md) for demonstrated results and open gates.

To help improve the project, read [Contributing](CONTRIBUTING.md) and propose a focused, tested change.

The repository is public but does not yet declare a software license; see [KI-021](docs/KNOWN_ISSUES.md). Public visibility alone does not grant reuse rights.
