# ExperimentLift

[![CI](https://github.com/bharathwajverse/experimentlift/actions/workflows/ci.yml/badge.svg)](https://github.com/bharathwajverse/experimentlift/actions/workflows/ci.yml)

ExperimentLift is an evidence-first toolkit for **fixed-horizon, two-arm marketing experiments**. It provides a reproducible synthetic demo and an authenticated PostgreSQL-backed API for revision lifecycle, assignment, evidence ingestion, and versioned analysis reports. It is an early research build, not a hosted marketing platform.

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
| Experiment API | OIDC bearer verification; workspace-scoped experiment and revision lifecycle; deterministic durable assignment; idempotent event and exposure ingestion; immutable versioned analysis history | [API contract](docs/API_SPEC.md), [M2 evidence](docs/VERIFICATION_MATRIX.md) |

The CLI remains a separate local synthetic demo. The API-to-database path has a two-arm completed-window synthetic end-to-end test against disposable PostgreSQL 16 in CI. Local tests without PostgreSQL skip those database cases; the [verification matrix](docs/VERIFICATION_MATRIX.md) records exact CI evidence. Run migration tests only against an explicitly disposable database: `alembic downgrade base` destroys M1 data. API callers must declare whether source data is `SYNTHETIC` or `OBSERVED`; the API does not independently attest that declaration.

## Project status

M0 and M1 are complete. [M2](docs/MASTER_ROADMAP.md) has its authenticated backend, synthetic end-to-end evidence, report integrity and measured coverage verified in PostgreSQL 16 CI; the final merge and post-merge status are tracked in the [verification matrix](docs/VERIFICATION_MATRIX.md). There is **no frontend, AI provider, email integration, production deployment, or verified real customer data processing** today. External request-size and rate limits are required before public exposure. See [progress](docs/PROGRESS.md) and [known issues](docs/KNOWN_ISSUES.md) for evidence and open gates.

To help improve the project, read [Contributing](CONTRIBUTING.md) and propose a focused, tested change.

The repository is public but does not yet declare a software license; see [KI-021](docs/KNOWN_ISSUES.md). Public visibility alone does not grant reuse rights.
