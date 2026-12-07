# API specification

## Direct API admission boundaries

Every `/v1/` request authenticates before parsing its body. JWT/JWKS verification
runs in a dedicated pool with at most eight active workers and no queued work
beyond those slots. Admission waits at most 50 ms; a caller waits at most three
seconds for verification. JWKS HTTPS requests have an explicit two-second
socket timeout per network operation, not a total JWKS transfer deadline.
Saturation/verification timeout returns generic `503` with
`Retry-After: 1`; invalid identity remains `401`. Client cancellation or timeout
does not free a slot until its actual worker finishes. Python cannot kill a
running native thread; shutdown cancels queued work and does not block the
event loop waiting for active calls. Active executor threads are still joined
by Python at process exit. A permanently stalled custom verifier or trickling
JWKS response can exhaust the finite worker **count** indefinitely, while
public routes remain responsive. A total-deadline async fetch or a tested
supervisor termination bound remains open before M6 recovery is complete.

Direct request bodies are buffered only up to **8,192 actual bytes** and must
complete within ten seconds. Missing or misleading `Content-Length` does not
bypass byte counting. Oversized/malformed length returns `413`; incomplete
body returns `408`, using the regular error envelope.

Verified subjects have a fixed-window limit of 3,000 requests per 60 seconds,
shared across their `/v1/` paths. `429` includes integer `Retry-After`. This
uses verified subject, not forwarded IP or raw bearer token. State is bounded
at 10,000 active subjects; a new subject at capacity gets `503` until entries
expire. `ApiLimits` allows positive finite limits to be injected for a
deployment/test; normal factory defaults apply otherwise.

These limits are **process-local**, multiply across worker processes, and do
not replace a shared gateway limit, connection/header limits or ingress
protection against unauthenticated floods. They do not claim distributed rate
enforcement or public deployment readiness. Non-versioned/public routes are
not subject to identity, body or per-subject limits.

## Implemented M2 and M4 API slices

The FastAPI factory in `experimentlift.api.app` exposes these versioned routes:

| Method | Path | Permission | Result |
| --- | --- | --- | --- |
| GET | `/v1/workspaces/{workspace_id}/membership` | workspace owner or member | 200 and scoped `{workspace_id, role}` |
| POST | `/v1/workspaces/{workspace_id}/experiments` | workspace owner | 201 and experiment record |
| GET | `/v1/workspaces/{workspace_id}/experiments?limit=20&cursor={uuid}` | workspace owner or member | 200 and ordered page with `pagination.next_cursor` |
| GET | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}` | workspace owner or member | 200 and experiment record |
| POST | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions` | workspace owner | 201 and draft revision |
| GET | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions?limit=20&cursor={number}` | workspace owner or member | 200 and numbered page with `pagination.next_cursor` |
| GET | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions/{revision_id}` | workspace owner or member | 200 and revision record |
| POST | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions/{revision_id}/activate` | workspace owner | 200 and active revision |
| POST | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions/{revision_id}/close` | workspace owner | 200 and closed revision |
| POST | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions/{revision_id}/assignments` | workspace owner | 200 and persisted assignment |
| POST | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions/{revision_id}/events` | workspace owner | 200 and persisted outcome event |
| POST | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions/{revision_id}/exposures` | workspace owner | 200 and persisted exposure |
| POST | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions/{revision_id}/analyses` | workspace owner | 201 and immutable analysis run |
| GET | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions/{revision_id}/analyses` | workspace owner or member | 200 and bounded run history |
| POST | `/v1/workspaces/{workspace_id}/sample-size-plans` | workspace owner or member | 200 and planning estimate (no saved state) |
| GET | `/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions/{revision_id}/analyses/{run_id}` | workspace owner or member | 200 and one run |

POST accepts `{"experiment_key": "opaque-key"}`. The key must be a nonblank
string of at most 128 characters; unknown fields are rejected. Records have
`id`, `workspace_id`, `experiment_key`, and `created_at`. Responses use
`{"success": true, "data": ..., "error": null}` or
`{"success": false, "data": null, "error": {"code": ..., "message": ...}}`.
Error codes are `unauthorized` (401), `forbidden` (403), `not_found` (404),
`conflict` (409), and `validation_error` (422). Foreign or unknown workspaces
and experiment IDs return the same 404 response. A workspace member may read
but cannot create experiments.

Experiment listing accepts `limit` from 1 through 100 (default 20) and an
optional UUID cursor from the previous page. Rows are ordered by `created_at`
then `id`; a page includes at most `limit` records and returns the last item ID
as `pagination.next_cursor` only when more rows exist. An unknown or foreign
cursor returns 404; invalid limit or UUID returns 422. Revision listing uses
the same 1–100 limit (default 20), with a positive revision-number cursor and
ascending number order; it returns an empty page if the experiment has no
revisions. It returns 404 for unknown or foreign experiments.
Both list routes require workspace membership; no bearer returns 401.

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

Assignment accepts `{"participant_id": "opaque-participant"}` with a nonblank
identifier of at most 256 characters. The revision must be active and within
its measurement window for new participants; otherwise the response is 409.
An existing participant can replay the same revision assignment after closure
or the measurement window to recover the original ID. A workspace- and
experiment-scoped HMAC key derives a revision-specific bucket that selects the
control or treatment arm from the frozen allocation.
Identical retries return the same persisted assignment and assignment ID;
an existing participant bound to another revision returns 409. The response
contains `id`, `workspace_id`, `experiment_id`, `revision_id`, `variant`,
`participant_id`, `assignment_id`, and `assigned_at`. Cross-workspace and
unknown IDs return 404. The endpoint is limited to workspace owners until a
separate rollout principal and permission model are implemented. The API does
not log the assignment salt or participant identifier.

Event ingestion accepts an assignment UUID, nonblank `idempotency_key` (up to
256 characters), `status` (`converted` or `not_converted`), nonblank `source`
(up to 128 characters), and timezone-aware `occurred_at`. Exposure ingestion
accepts an assignment UUID, nonblank `exposure_id` (up to 256 characters), and
timezone-aware `occurred_at`. Text identifiers reject NUL. Both require a
workspace-scoped assignment on the requested revision. New observations
require an active revision and a timestamp from assignment time through the
revision end and no later than the database clock. Identical replays recover
the original row even after closure. A reused key or exposure ID with changed
payload, contradictory terminal outcome, or new write to a closed revision
returns 409. Unknown or foreign assignment/revision IDs return 404. The
database holds a revision read lock and assignment write lock through the
insert to serialize closure and conflicting outcomes. Event and exposure rows
are append-only; no raw participant ID is stored in their payloads.

Analysis creation requires `{"data_source": "SYNTHETIC"}` or
`{"data_source": "OBSERVED"}` with no implicit default. This label is
**declared by the workspace owner**; the API does not independently establish
the real-world origin of submitted observations. A draft revision cannot be
analyzed (409). Creation locks the revision, reconstructs stored assignments,
events and exposures, verifies the configuration hash, calls the statistical
core, and saves an immutable versioned report and audit event in one
transaction. Run numbers increase within a revision. The report carries the
declared source, `report_version`, `configuration_hash`, analysis time, validity
issues and statistical results. Read routes return stable historical reports
in run order, including after restart. Each run includes a `report_hash`, the
lowercase SHA-256 of its canonical JSON `result` (sorted keys, compact separators,
ASCII escapes, no NaN). Reads verify this digest against the stored result.
Owners create runs; members may read;
unknown or foreign IDs return 404. An `INVALID` or `PROVISIONAL` result stays
visible and must not be described as an actionable conclusion.

Every `/v1/` request requires a bearer JWT signed with RS256. Verification
requires the configured issuer, audience, expiration, and subject. Deployment
must set `DATABASE_URL` (PostgreSQL with Psycopg 3),
`EXPERIMENTLIFT_OIDC_ISSUER`, `EXPERIMENTLIFT_OIDC_AUDIENCE`, and
`EXPERIMENTLIFT_OIDC_JWKS_URL` (HTTPS). The assignment endpoint additionally
requires `EXPERIMENTLIFT_ASSIGNMENT_SALT` (at least 32 UTF-8 bytes, managed as a
secret); without it, existing experiment/revision routes remain available and
assignment returns 503. Changing the salt after assignments exist can change deterministic
arm selection for new participants; retain it across restarts and rotate only
with an explicit migration plan. The token subject must already map to
a `users.external_subject` row with a workspace membership; the first slice
does not provision users or memberships. Run with
`uvicorn experimentlift.api.app:create_app_from_env --factory` only after
migrating and seeding the intended database. The JWKS endpoint
must be operated or trusted by the deployment owner. Put the API behind a
gateway with request-size and rate limits until these controls are built in.

## M3 synthetic AI proposals (verified PostgreSQL CI)

Set `EXPERIMENTLIFT_AI_PROVIDER=demo` to enable the deterministic, no-network
proposal routes. The default leaves them disabled; no paid model adapter is
configured. Owners may POST
`/v1/workspaces/{workspace_id}/experiments/{experiment_id}/ai-generations`
with an `idempotency_key` and a bounded `brief` (`campaign_goal`, `audience`,
optional `constraints`). Members may GET the list or an individual generation;
owners may POST `/{generation_id}/decision` with `approved` or `rejected`.
Every route uses the existing bearer and workspace membership checks.

A proposal contains one to three typed hypotheses and creatives, explicit
`SYNTHETIC` source, provider/model/prompt/schema versions, input/prompt/output
SHA-256 hashes, and a `pending_review` status until a human decision is stored.
Same-key/same-brief replays return the saved proposal; a changed brief or an
in-flight key returns 409. A failed key can be retried with the same brief;
an expired pending reservation can be reclaimed after 60 seconds. Provider failure returns 503 without an
approved proposal. Approval records are append-only. There is no automatic
creative activation and no AI write to statistical analysis results. A public
deployment still requires gateway request-size and rate limits.

Production user provisioning remains later work. Public exposure
requires gateway rate/request-size limits and a reviewed deployment plan.

## M5 planning and analysis history

`POST /v1/workspaces/{workspace_id}/sample-size-plans` accepts strict finite
JSON numbers: `baseline_conversion`, `treatment_conversion`, `power`, and
optional `alpha` (default 0.05). It requires workspace membership but not owner
write permission and persists nothing. Unknown/foreign workspaces return 404.
The response contains `inputs`, `sample_size_per_arm`, `total_sample_size`,
`method`, `version` and a planning-only `caveat`. It calls the existing
two-sided, equal-allocation two-proportion normal-approximation helper; it does
not estimate an observed effect or claim power for unequal allocation.

Supported HTTP policy: rates in [0.000001, 0.999999], absolute rate difference
at least 0.000001, power in [0.5, 0.999999], alpha in [0.000001, 0.5], and at
most 1,000,000,000 participants per arm. Out-of-range, nonfinite, string,
boolean, equal/nearly equal rates or oversized plans return 422. These are API
support limits, not universal statistical rules. The underlying helper remains
unchanged. The independent reference 0.10 → 0.13 at power 0.80/alpha 0.05 gives
1,774 per arm and 3,548 total.

Analysis history accepts `limit` (default 20, range 1–100) and optional positive
run-number `cursor`. Results remain in `data`, ordered by ascending run number;
`pagination.next_cursor` is the last returned number if another page exists,
otherwise null. A cursor is scoped to the requested revision; runs with numbers
greater than the cursor are returned. A number beyond the end returns an empty
page. Individual immutable run reads and report hash verification are unchanged.

## Production identity retrieval bounds

The environment factory verifies RS256 issuer/audience/subject/expiry using an
async HTTPS JWKS client and the runtime's trusted CA configuration (including
`SSL_CERT_FILE`). Redirects and non-identity content encodings are rejected.
Raw responses are limited to 64 KiB and 32 distinct key IDs; signing RSA keys
must be public and 2048–8192 bits. A two-second total deadline includes refresh
lock waiting and network streaming. API admission additionally caps concurrent
verification at eight with a 50 ms admission wait and three-second caller
deadline. Expired keys are not used after a failed refresh.

JWKS caching lasts five minutes. A singleflight refresh and global one-second
cooldown bound random unknown-key traffic; a newly rotated key may be rejected
until this cooldown expires. Lifespan shutdown closes the async client. Legacy
injected synchronous verifiers still use a bounded executor; their native
thread lifetime cannot be forcibly terminated (KI-030). These application
bounds do not replace shared ingress/connection controls or OS process limits.

## Bounded AI proposal history

`GET /v1/workspaces/{workspace_id}/experiments/{experiment_id}/ai-generations`
accepts `limit` (default 20, range 1–100) and optional UUID `cursor`. The
existing `data` array remains; `pagination.next_cursor` is the last returned
generation ID when another page exists, otherwise null. Ordering is ascending
`(created_at, id)`; the UUID breaks timestamp ties. A cursor must identify a
generation in the requested workspace and experiment, otherwise the API returns
404. Invalid page parameters return 422, and normal authentication/membership
checks still apply.

This is keyset pagination over append-only history, without a snapshot promise
across requests. Individual proposal reads and human-decision endpoints retain
their contracts. Page reads join optional decisions and actors in one query
(two with cursor resolution) and verify every returned brief/output hash.
