# Security and privacy

ExperimentLift has a workspace-scoped PostgreSQL API and Next.js interface.
Its only AI provider is a deterministic no-network demo. There is no email
sender, paid model integration or approved public deployment. Synthetic tests
and scans do not certify real customer-data processing.

## Trust boundaries

| Boundary | Implemented controls | Evidence and residual risk |
|---|---|---|
| Browser → BFF | Encrypted HttpOnly session; backend token stays server-side; same-origin writes and bounded JSON | Real Auth.js/OIDC and BFF regressions. HTTPS/secure cookies and correct origin configuration are deployment requirements |
| Caller → API | RS256 issuer/audience/expiry/subject verification, membership and owner-write checks, scoped record reads | PG authorization/revocation tests. Process-local rates do not replace shared ingress/unauthenticated connection limits |
| API → identity | Trusted HTTPS, total deadline, bounded JWKS/key material, singleflight and cooldown | Real HTTPS stall/trickle/cancel/recovery tests. Native DNS termination and arbitrary injected sync-verifier lifetime are not forcibly interruptible |
| API → PostgreSQL | Parameterized scoped queries, immutable records/hashes and transaction guards | PG16 migration/concurrency/provenance tests. Deployment still needs least-privilege credentials, private networking, backups and pool/query/lock budgets |
| Generated content → UI | Strict demo schemas, escaped rendering, explicit human approval; AI does not compute experiment results | Schema, role and EvidenceGuard regressions. External model providers and their prompt-injection behavior remain unverified |
| Dependencies → build | Isolated wheels, pinned direct versions, dependency audit and Python source scan | CI fails on findings or unavailable service. Advisory results are point-in-time; transitive hash locking remains KI-020 |

## M6 security review

The initial Python/dev audit found pytest 8.4.2 affected by the moderate Unix
temporary-directory advisory [GHSA-6w46-j5rx-g56g](https://github.com/advisories/GHSA-6w46-j5rx-g56g).
Both pins now use the listed fixed version, 9.0.3. The resolved local snapshot
then returned no known advisories. This does not eliminate unknown issues or
all shared-host temporary-directory risks.

Bandit 1.9.4 found no issues in the accepted source snapshot (2,897 lines, zero
suppressions); current-source scans are CI gates. Web auditing includes developer
dependencies. The installed-tree npm registry error was recorded as an error;
`npm audit --prefix web --package-lock-only --audit-level=moderate` succeeded
locally. CI audits its own resolved environment independently.
It exports all installed third-party/build/developer versions with `pip list`
before strict auditing; the local editable project is reviewed as source.
The first CI run exposed that `--strict --skip-editable` treats the editable
project as a collection error. That failed gate was corrected rather than
ignoring collection failures or disabling strict mode.
The expanded local export also exposed old pip 24.0/setuptools 65.5.0 build
tools, omitted by the earlier default `pip freeze` snapshot. They were upgraded
to pip 26.3/setuptools 84.2.1; CI explicitly installs those reviewed versions
and the build backend requires setuptools >=84.1. Build tools are included in
the exported audit rather than silently excluded.

Direct dependency license metadata was inspected locally; `psycopg` declares
`LGPL-3.0-only`. ExperimentLift itself is licensed under the [MIT License](../LICENSE)
(`Copyright (c) 2026 bharathwajverse`, resolving KI-021), while distribution
continues to preserve upstream dependency license notices. This is metadata
inventory, not a legal compatibility certification. See [GOVERNANCE.md](GOVERNANCE.md).

## Operation and data

Use synthetic IDs and disposable demo credentials. Never log bearer tokens,
client secrets, raw assignment salts or participant PII. A real deployment needs
documented minimization, retention/deletion, audit access and backup policies.
No consent, commercial email or compliance certification is demonstrated.

The M6 load fixture is bounded and synthetic, not a production capacity test.
No critical finding was identified in the scoped review. M7 health/readiness,
least-privilege deployment, packaging and rollback remain open gates.
