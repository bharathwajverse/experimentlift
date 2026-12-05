# API specification

## Implemented M2 first slice

The FastAPI factory in `experimentlift.api.app` exposes two versioned routes:

| Method | Path | Permission | Result |
| --- | --- | --- | --- |
| POST | `/v1/workspaces/{workspace_id}/experiments` | workspace owner | 201 and experiment record |
| GET | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}` | workspace owner or member | 200 and experiment record |

POST accepts `{"experiment_key": "opaque-key"}`. The key must be a nonblank
string of at most 128 characters; unknown fields are rejected. Records have
`id`, `workspace_id`, `experiment_key`, and `created_at`. Responses use
`{"success": true, "data": ..., "error": null}` or
`{"success": false, "data": null, "error": {"code": ..., "message": ...}}`.
Error codes are `unauthorized` (401), `forbidden` (403), `not_found` (404),
`conflict` (409), and `validation_error` (422). Foreign or unknown workspaces
and experiment IDs return the same 404 response. A workspace member may read
but cannot create experiments.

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

No revision lifecycle, activation, assignment, event ingestion, analysis,
reports, history, user provisioning, or frontend HTTP flow exists yet. These
remain M2 work and must not be inferred from the first slice.
