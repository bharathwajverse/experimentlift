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
