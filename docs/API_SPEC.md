# API specification

## Implemented M2 slices

The FastAPI factory in `experimentlift.api.app` exposes these versioned routes:

| Method | Path | Permission | Result |
| --- | --- | --- | --- |
| POST | `/v1/workspaces/{workspace_id}/experiments` | workspace owner | 201 and experiment record |
| GET | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}` | workspace owner or member | 200 and experiment record |
| POST | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions` | workspace owner | 201 and draft revision |
| GET | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions/{revision_id}` | workspace owner or member | 200 and revision record |
| POST | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions/{revision_id}/activate` | workspace owner | 200 and active revision |
| POST | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions/{revision_id}/close` | workspace owner | 200 and closed revision |

POST accepts `{"experiment_key": "opaque-key"}`. The key must be a nonblank
string of at most 128 characters; unknown fields are rejected. Records have
`id`, `workspace_id`, `experiment_key`, and `created_at`. Responses use
`{"success": true, "data": ..., "error": null}` or
`{"success": false, "data": null, "error": {"code": ..., "message": ...}}`.
Error codes are `unauthorized` (401), `forbidden` (403), `not_found` (404),
`conflict` (409), and `validation_error` (422). Foreign or unknown workspaces
and experiment IDs return the same 404 response. A workspace member may read
but cannot create experiments.

Revision creation accepts `allocation` with exactly `control` and `treatment`
positive fractions summing to one with at most ten decimal places, finite
nonnegative `practical_threshold`, timezone
aware `started_at` and `ends_at` with the end later than the start, and optional
`analysis` settings. Unknown fields and invalid configurations return 422.
Revision numbers increase within each experiment. Only a draft can activate,
only an active revision can close, and at most one revision per experiment can
be active. Invalid or repeated transitions return 409. The complete revision
configuration and its SHA-256 hash remain available on reads; activated and
closed configuration cannot be edited. Each lifecycle change writes an audit
event in the same transaction. Owner and member authorization is checked before
workspace-scoped data access; foreign resources return 404.

Every `/v1/` request requires a bearer JWT signed with RS256. Verification
requires the configured issuer, audience, expiration, and subject. Deployment
must set `DATABASE_URL` (PostgreSQL with Psycopg 3),
`EXPERIMENTLIFT_OIDC_ISSUER`, `EXPERIMENTLIFT_OIDC_AUDIENCE`, and
`EXPERIMENTLIFT_OIDC_JWKS_URL` (HTTPS). The token subject must already map to
a `users.external_subject` row with a workspace membership; the first slice
does not provision users or memberships. Run with
`uvicorn experimentlift.api.app:create_app_from_env --factory` only after
migrating and seeding the intended database. The JWKS endpoint
must be operated or trusted by the deployment owner. Put the API behind a
gateway with request-size and rate limits until these controls are built in.

Assignment, event ingestion, analysis, reports, history, user provisioning, and
a frontend HTTP flow remain M2 work. Revision lifecycle is not evidence that
those later flows exist.
