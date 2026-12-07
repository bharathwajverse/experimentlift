# ExperimentLift web shell

This Next.js 16 App Router shell uses the existing FastAPI routes through
same-origin server route handlers. It offers experiment list/detail, a fixed
balanced two-arm draft template, and an explicit activation action. Backend
membership is authoritative: members see read-only controls, owners may write.
Every API request is reauthorized by FastAPI.

## Identity and deployment

Copy `.env.example` to a local ignored `.env.local` and configure a real OIDC
issuer, client ID/secret, an `AUTH_SECRET` with at least 32 random bytes, the
public application origin, matching fixed `AUTH_URL`, and the HTTPS API origin. For example, generate a
secret with `openssl rand -base64 48`. The issuer must return an access token
whose issuer, audience, subject and RS256 signature match FastAPI's configured
`OidcJwtVerifier`; identity users and workspace memberships must be provisioned
in PostgreSQL. No issuer or production user provisioning is configured here,
so live sign-in remains unverified. Auth.js v5 is pinned to a beta release.

For this pinned beta, set `NEXTAUTH_URL` and `NEXTAUTH_URL_INTERNAL` to the
same fixed origin as `AUTH_URL` and `EXPERIMENTLIFT_APP_ORIGIN`; the React
compatibility layer still reads the older names. Next.js 16 normalizes
loopback IPs in `NextRequest` URLs to `localhost`, so local real sign-in must
use `http://localhost:3000` consistently, including the registered callback.
Mixing a browser on `127.0.0.1` with a generated form on `localhost` loses
the CSRF cookie; CSRF checks must remain enabled.

The OIDC access token is stored only in Auth.js's encrypted HttpOnly session
cookie. `/api/auth/session` returns name/email only. Server routes check the
session expiry, enforce same-Origin writes, validate IDs and bounded JSON, then
forward the token to FastAPI. Run this app behind HTTPS with a fixed
`EXPERIMENTLIFT_APP_ORIGIN`; do not expose loopback HTTP in production.

CI uses a disposable test-only cookie and a PostgreSQL-backed FastAPI fixture
that accepts `owner`/`member` synthetic tokens. That fixture is under `tests/`
and has no app route or production bypass. Browser tests verify actual API
create/list/detail/draft/activate flows, member and foreign-workspace behavior,
responsive widths, and automated accessibility. They do not verify a real OIDC
provider or production deployment.

## Local checks

Use Node 24 and `npm ci --legacy-peer-deps`. Run `npm test`, `npm run
typecheck`, and `npm run build` in `web/`. Browser tests additionally need a
disposable PostgreSQL 16 database and the CI environment shown in the workflow.

## Disposable OIDC integration test

`python tests/m4_oidc_fixture.py --prepare` (from the repository root) creates
a short-lived loopback TLS certificate and RSA signing key under ignored
`.oidc-runtime/`. Then `npx playwright test --config playwright.oidc.config.ts`
in `web/` starts the HTTPS issuer, PostgreSQL-backed test API and Next.js app.
It clicks through Auth.js sign-in and a synthetic issuer consent screen;
no session cookie is created by the test. The issuer enforces S256 PKCE,
one-use expiring authorization codes and a fixed callback URI. The API uses
the production `OidcJwtVerifier`, not the shorthand owner/member verifier.

Only this test configuration trusts the generated CA via `NODE_EXTRA_CA_CERTS`
and `SSL_CERT_FILE`; Chromium ignores the disposable issuer certificate error.
Production TLS verification is unchanged. Tests check session JSON privacy,
HttpOnly cookies, real workspace access, invalid token denial and logout.
This demonstrates a disposable OIDC exchange, not compatibility with a
configured external production identity provider.

## EvidenceGuard setup and reports

Owners explicitly review allocation, practical threshold, timezone-aware
measurement window and analysis alpha before storing a draft. Activation and
closure are separate actions. The equal-allocation sample-size preview calls
the planning API and is not saved as an enrollment target or evidence of an
effect. Members remain read-only.

Reports are read from immutable API runs, with strict version/source/hash
contracts. The UI shows assigned-population denominators, conversions,
completeness, absolute lift in percentage points, relative lift in percent,
full Newcombe uncertainty, test/SRM/exposure diagnostics and provenance.
Critical or contradictory evidence blocks recommendations; provisional reports
cannot support action. Only completed valid backend verdicts can be displayed
as wins or losses. A null relative lift is “Not estimable”. OBSERVED remains a
caller-declared label, not independent provenance attestation.

M5 browser fixtures seed historical synthetic assignment/outcome rows directly
into disposable PostgreSQL so completed windows need no timestamp mutation.
Revision lifecycle and report generation still use the actual repository/API;
browser tests independently check 20/100 versus 30/100 and sparse Fisher values,
guard states, source labels and persisted reads after page reload.

## Packaged runtime

M7 builds a standalone artifact with `node start-web.mjs` as its validating
entry point. Use the consolidated [deployment contract](../docs/DEPLOYMENT.md)
for runtime-only secrets, fixed origins, artifact checksums, nonroot containers
and rollback. Candidate packaging does not establish a public deployment.
