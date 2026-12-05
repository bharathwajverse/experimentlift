# Architecture

Phase 2 is an importable Python modular core:

`models -> assignment -> event inputs -> analysis -> report/CLI`

The core has no HTTP, database, frontend or model-provider dependency.
M1 introduced the `experimentlift.db` SQLAlchemy/Psycopg boundary and frozen
migration. M2 adds `experimentlift.api`: OIDC JWT verification, workspace
authorization in `ExperimentService`, and a SQLAlchemy repository for
experiment/revision lifecycle, durable assignments, event/exposure ingestion,
and versioned analysis runs. PostgreSQL 16 CI verifies migration, triggers,
concurrency and the complete synthetic API-to-database flow. The CLI's
`AssignmentStore` still preserves assignments only in memory for its separate
demo. API analysis consumes frozen Pydantic configuration with a SHA-256 hash.

Planned system boundary:

`Next.js -> FastAPI application services -> repository ports -> PostgreSQL`

The existing statistical core remains independently testable and receives
immutable domain records rather than database sessions or HTTP objects.
SQLAlchemy/Alembic implement persistence without duplicating statistical logic.
Provider-neutral AI adapters can propose typed briefs and creative alternatives
but cannot alter assignments, events, computed statistics or verdicts.

Workspace authorization is enforced in backend service/repository boundaries.
Activated experiment revisions are immutable. Assignment and event idempotency
are transactional database constraints, not application-only checks. Analysis
results are append-only versioned snapshots bound to configuration hashes
and caller-declared `SYNTHETIC`/`OBSERVED` source labels. The API does not
independently verify source provenance. A public deployment must provide
request-size and rate limits at its gateway; no public service is deployed.

See `MASTER_ROADMAP.md` for milestone boundaries, failure modes and gates.
