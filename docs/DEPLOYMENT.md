# Release and private deployment runbook

M7 is a release candidate until exact-SHA CI, independent rehearsal and published
asset verification are recorded in the [verification matrix](VERIFICATION_MATRIX.md).
No public deployment or real-data use is authorized. Local Docker Desktop on Windows
now runs a disposable `postgres:16` instance for native Windows PostgreSQL and
migration testing (`127.0.0.1:15432`, `experimentlift_test`), while official Linux
x86_64/Python 3.12 runtime wheelhouse, Node 24 web, nonroot container and Trivy
image-scan evidence requires a Linux Docker/CI environment with registry access.
Never use port 8000 on the shared development machine: Browser Assistant owns it.
Rehearsals use loopback 18080/18081/8443.

## Environment contract

The consolidated [.env.example](../.env.example) contains empty secrets; nothing
automatically loads it. Supply values through environment or a secret manager,
never build arguments, source control or browser JavaScript. API settings are
validated before engine construction; the shipped web entry point validates
runtime configuration before importing the server. Errors omit secret values.

| Key | Validation/behavior | Recipient |
|---|---|---|
| `DATABASE_URL` | PostgreSQL Psycopg 3 URL with host/database; runtime role only | API |
| `MIGRATION_DATABASE_URL` | Separate schema-owner URL; never inject into API/web | One-shot migrator |
| `EXPERIMENTLIFT_OIDC_ISSUER` | Absolute HTTPS without URL credentials/fragment | API/web |
| `EXPERIMENTLIFT_OIDC_AUDIENCE` | Nonblank expected access-token audience | API |
| `EXPERIMENTLIFT_OIDC_JWKS_URL` | Absolute HTTPS without URL credentials/fragment | API |
| `EXPERIMENTLIFT_ASSIGNMENT_SALT` | Optional; if supplied >=32 UTF-8 bytes. Missing preserves reads; assignment returns 503 | API |
| `EXPERIMENTLIFT_AI_PROVIDER` | Empty disables generation; `demo` enables deterministic synthetic proposals | API |
| `EXPERIMENTLIFT_BUILD_SHA` | Full lowercase Git SHA; defaults to embedded wheel metadata, `unknown` for development | API |
| `EXPERIMENTLIFT_OIDC_CLIENT_ID`, `EXPERIMENTLIFT_OIDC_CLIENT_SECRET` | Nonblank OIDC client credentials | Web server |
| `AUTH_SECRET` | >=32 bytes; generate randomly, never reuse fixture values | Web server |
| `EXPERIMENTLIFT_APP_ORIGIN`, `AUTH_URL`, `NEXTAUTH_URL`, `NEXTAUTH_URL_INTERNAL` | Identical fixed origin; HTTPS, or HTTP loopback for private CI | Web server |
| `EXPERIMENTLIFT_API_URL` | Fixed HTTPS origin, or HTTP loopback for private CI | Web server |

OIDC issuer, audience, callback and CA trust must agree. No production IdP is
configured. The CI issuer's short-lived CA/keys are test-only; production TLS
verification remains enabled. API tokens stay in encrypted HttpOnly sessions.

## Build and verify artifacts

Use Node 24, Linux x86_64/Python 3.12 and Docker for official runtime artifacts. Windows development can omit `--runtime-wheelhouse` to build source/wheel/web only. From a reviewed clean checkout:

For a native Windows API, set the environment variables below, migrate the disposable/development database separately, then run `python -m experimentlift.api.runtime --host 127.0.0.1 --port 8080` (or the installed `experimentlift-api` command). This launcher uses a Windows Selector event loop because Psycopg async does not support the default Proactor loop. It does not replace the global event-loop policy. The Linux container command below is unchanged; a direct default-loop Uvicorn invocation on Windows is unsupported for readiness.

```sh
python -m pip install --upgrade pip==26.3 setuptools==84.2.1 wheel==0.48.0
python -m pip install -e '.[dev]'
npm ci --prefix web --legacy-peer-deps --no-audit --no-fund
npm run build --prefix web
python scripts/package_release.py --runtime-wheelhouse
python scripts/verify_release.py dist --sha "$(git rev-parse HEAD)" --require-clean
```

Six outputs: `experimentlift-0.2.0-*.whl`, `experimentlift-source-v0.2.0.zip`,
`experimentlift-web-v0.2.0.zip`, `experimentlift-runtime-linux-py312-v0.2.0.zip`,
`release-manifest.json`, `SHA256SUMS`.
Source includes tests, runbooks, migrations and deployment scripts. The wheel
embeds `_build.json`; standalone web embeds `build-metadata.json` and validating
`start-web.mjs`. Version/SHA and dirty state are explicit. ZIP order, timestamps
and modes are fixed; CI compares repeated source ZIPs/wheels from identical
inputs. Web compiler/build-ID differences and online dependency resolution are
not claimed bit-for-bit reproducible. KI-020 remains open: Python source dependencies are not hash-locked across supported platforms.
The supported Linux/Python 3.12 deployment instead retains its complete wheel
closure, including pip/setuptools, with names/versions/SHA-256 per wheel.
Resolution runs inside the pinned Debian/Python base, avoiding Ubuntu-host glibc
selection. API containers verify wheel hashes, install offline with `--no-index`,
and assert installed versions match the published runtime manifest. Repeated
packaging reuses that closure. Retain it rather than resolving again for rollback.

Download all assets into an empty directory and run the verifier before install.
It checks manifest/checksum agreement, expected SHA and archive paths/integrity.
Checksums establish consistency, not independent signing/provenance attestation.
Extract the verified source and place the verified wheel/web ZIP under `dist/`.
Extract the runtime ZIP into `dist/runtime-wheelhouse/` before building:

```sh
docker build -f deploy/Dockerfile --target api --build-arg BUILD_SHA="$RELEASE_SHA" -t experimentlift-api:0.2.0 .
docker build -f deploy/Dockerfile --target migrate --build-arg BUILD_SHA="$RELEASE_SHA" -t experimentlift-migrate:0.2.0 .
docker build -f deploy/Dockerfile --target web --build-arg BUILD_SHA="$RELEASE_SHA" -t experimentlift-web:0.2.0 .
```

Official base manifest digests were resolved on 2026-12-08. API/migrate build and
verify wheels inside `python:3.12-slim-bookworm`, uninstall `pip`/`setuptools`,
and copy the verified Python runtime into minimal `gcr.io/distroless/cc-debian13`
at UID/GID 10001; `web` unpacks into minimal `node:24-alpine` at UID/GID 10001
with `npm`/`npx`/`corepack` removed. No runtime image receives migration
credentials or migrates on startup.
The migrator adds migration files but uses a separate command/database identity.
Pinned Trivy 0.77.0 scans actual API/web images: all severities are retained;
HIGH/CRITICAL findings and scanner errors fail, including unfixed findings.
Python/dev/npm audits and Bandit remain separate gates. Scanners cannot establish
absence of unknown vulnerabilities.

## Separate migration and runtime privileges

Provision a schema owner/migrator outside runtime. Do not share that URL with
the application. Serialize release migrations in the orchestrator, never per
API replica. The wrapper additionally holds a PostgreSQL session advisory lock
(key 7057001) through the separate Alembic process and fails on concurrent use. Back up and test restore procedures before changing existing data.

An administrator provisions the migrator once (set its password privately):

```sql
CREATE ROLE experimentlift_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
GRANT USAGE, CREATE ON SCHEMA public TO experimentlift_migrator;
```

Objects created by migrations belong to this role. CI uses its own distinct
migrator credential, checks non-superuser flags and verifies table ownership;
bootstrap credentials are used only for disposable test administration.

```sh
docker run --rm --network YOUR_PRIVATE_NETWORK --read-only --cap-drop ALL \
  --security-opt no-new-privileges --env MIGRATION_DATABASE_URL experimentlift-migrate:0.2.0
```

M7 introduces no schema change; head remains `0003_ai_generations`. After the
separate upgrade, an administrator provisions/grants the runtime role:

```sql
CREATE ROLE experimentlift_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
GRANT USAGE ON SCHEMA public TO experimentlift_runtime;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO experimentlift_runtime;
GRANT INSERT ON experiments, experiment_revisions, variants, assignments,
  exposures, events, metrics, analysis_runs, ai_generation_requests,
  ai_generations, ai_decisions, audit_events TO experimentlift_runtime;
GRANT UPDATE(id) ON workspace_memberships, experiments, assignments,
  ai_generations TO experimentlift_runtime;
GRANT UPDATE ON experiment_revisions, ai_generation_requests TO experimentlift_runtime;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO experimentlift_runtime;
```

Set its password privately through your secret manager. Do not grant schema
CREATE, ownership or superuser. Future migrations must grant access to new
objects explicitly. Existing append-only triggers and authorization remain
active. UPDATE(id) grants support PostgreSQL row locks without allowing role
changes in membership records. Identity/membership provisioning remains a
separate controlled operation.

## Start privately and inspect health

Use a private network or loopback, read-only root filesystem, no capabilities
and no privilege escalation. Linux host-network example:

```sh
docker run --name experimentlift-api --network host --read-only --cap-drop ALL \
  --security-opt no-new-privileges --tmpfs /tmp:rw,noexec,nosuid,size=16m \
  --env DATABASE_URL --env EXPERIMENTLIFT_OIDC_ISSUER --env EXPERIMENTLIFT_OIDC_AUDIENCE \
  --env EXPERIMENTLIFT_OIDC_JWKS_URL --env EXPERIMENTLIFT_ASSIGNMENT_SALT \
  experimentlift-api:0.2.0 python -m uvicorn experimentlift.api.app:create_app_from_env \
  --factory --host 127.0.0.1 --port 18080 --no-access-log
```

`GET /health/live` returns liveness/version/build SHA without DB or IdP calls.
`GET /health/ready` returns 200 only when PostgreSQL can read the expected
migration marker and all 15 required relations; otherwise generic 503. One probe
runs per process, with a two-second total async deadline, one-second connect
timeout and 500 ms statement/lock timeouts. Transactions are read-only. Concurrent
probes fail closed instead of queuing. This is a schema compatibility/read-access
probe, not a full drift audit, IdP check, backup test or guarantee every API write
will succeed. Probes never repair or migrate anything.

Extracted web runs with `node start-web.mjs`. Its container supports read-only
root with `/tmp` and `.next/cache` ephemeral tmpfs owned by UID 10001. Set
`HOSTNAME=127.0.0.1`, `PORT=18081` for private host-network CI. Actual browser/auth
workflows remain separately tested by existing CI. Public ingress, distributed
rate limits, backups and production identity provisioning require further review.

## Synthetic rehearsal and actual rollback

Release CI builds a genuine previous wheel from accepted M6 commit
`61468c56ea8045a54f64afc9c06401c23554ac82`, version 0.1.0. It builds an image,
saves/checksums its archive, removes the image, deploys the new API, then loads
and runs the retained old image. The new image is never relabelled as old.
A real signed synthetic identity exercises PostgreSQL with restricted runtime
credentials. The fixture creates a completed experiment, checks 20%/30% rates
and report hash, breaks/restores schema visibility, then verifies the old API
reads the same saved report and the DB revision remains unchanged. No downgrade
is executed. CI preserves the previous image and rehearsal evidence for seven
days; operators must retain previous approved artifacts for their own policy.

Operational rollback: stop the candidate, load/select the retained previous
image digest and restart with the same approved configuration. Restore the
matching previous web artifact. Check its documented endpoint (M6 has
`/openapi.json`, not M7 health routes), authentication and saved report hash.
Never run `alembic downgrade` as application rollback. Future incompatible
schema changes require a separately reviewed backup/restore plan. M7 demonstrates
only unchanged-schema compatibility with the genuine previous M6 API artifact.

Independent demo rehearsal installs the wheel separately and runs
`scripts/rehearse_demo.py` with isolated imports. It checks synthetic labels and
effect arithmetic without importing statistical helpers. This does not replace
independent human/agent rehearsal or actual container/DB evidence. Release
workflow requires a matching tag on main history and successful exact-SHA CI,
reruns readiness checks, publishes six assets and downloads/verifies them.
ExperimentLift is licensed under the [MIT License](../LICENSE) (`bharathwajverse`),
with third-party dependencies retaining their own declared licenses.
