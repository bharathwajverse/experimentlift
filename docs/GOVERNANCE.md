# Governance, dependency policy, and GitHub activity

Updated: 2026-12-08.

## License (KI-021 — resolved)

ExperimentLift is licensed under the **MIT License** ([LICENSE](../LICENSE)), copyright (c) 2026 `bharathwajverse`.

- Third-party dependencies retain their own declared licenses (for example, `psycopg` declares `LGPL-3.0-only`).
- Distribution of wheelhouse or container artifacts must preserve third-party dependency license notices; MIT applies to the ExperimentLift source and packaged application code, not as a legal override of upstream dependency licenses.

## Dependency locking policy (KI-020 — policy documented; cross-OS lock deferred)

ExperimentLift separates official release runtime reproducibility from cross-platform developer installs:

1. **Official release runtime (Linux x86_64 / Python 3.12):** `scripts/package_release.py --runtime-wheelhouse` resolves and retains the exact binary wheel closure inside the pinned `python:3.12-slim-bookworm` base image and writes per-wheel SHA-256 checksums to `runtime-dependencies.json` inside `experimentlift-runtime-linux-py312-v0.2.0.zip`. `deploy/Dockerfile` verifies every wheel hash and installs offline with `--no-index`, asserting exact installed package versions.
2. **Development & cross-version CI (Python 3.11–3.14):** `pyproject.toml` pins core numerical/runtime libraries (`numpy==2.4.6`, `pydantic==2.14.4`, `scipy==1.17.1`, `statsmodels==0.15.0`) and dev/audit tools (`hypothesis==6.170.17`, `pytest==9.0.3`, `pytest-cov==7.1.0`), while bounding framework packages (`SQLAlchemy`, `alembic`, `psycopg`, `fastapi`, `PyJWT`, `uvicorn`, `httpx2`). Installs across Windows/Linux Python 3.11–3.14 resolve online without a universal cross-platform hash lockfile.
3. **Web frontend (`web/`):** `web/package-lock.json` locks exact npm dependency versions and integrity hashes; CI installs with `npm ci --prefix web --legacy-peer-deps --no-audit --no-fund` and runs `npm audit --prefix web --package-lock-only --audit-level=moderate`.

## Branch protection on `main` (KI-022)

Last authenticated GitHub API readback (2026-12-08, prior to local outbound network outage):

- **Enforced checks (7 contexts, pinned to GitHub Actions app ID `15368`):** the existing CI jobs from `.github/workflows/ci.yml` (`Dependency and source security`, `Next.js and browser workflows`, `PostgreSQL 16 integration`, and `Python 3.11`–`3.14`).
- **Branch rules:** strict up-to-date branch checks enabled, admin enforcement enabled, required pull request enabled, conversation resolution required, force-pushes and branch deletion disabled.
- **Human approval count:** `required_approving_review_count` is `0`. Zero enforced GitHub approvals means independent code/QA review is an explicit project workflow requirement rather than an API-enforced merge gate.
- **Pending M7 check context:** the new `Release readiness` reusable workflow job in `.github/workflows/ci.yml` awaits exact-head CI execution and observation before adding its observed check context to `main` branch protection.

## Dated GitHub achievement catalog (2026-12-08)

GitHub profile badges are **not** software acceptance criteria. Ordinary engineering work (real issues, reviewed PRs, verified releases, accurate documentation) is never altered or fabricated to trigger badges.

Dated baseline observation from earlier 2026-12-08 public metadata checks (live GitHub API re-verification currently blocked by local outbound connectivity timeout): observed profile awards **Pull Shark** and **YOLO**; earlier repository metadata showed **6 stars** on `experimentlift`.

| Achievement | Category / status (2026-12-08) | Official eligibility summary | Project applicability & policy |
|---|---|---|---|
| **Pull Shark** | Active profile badge (previously observed) | Open and merge pull requests | Earned naturally through PR workflow (#1, #3, #7, #9–#15, #18, #21–#22, #24, #27–#28, #30–#33; #35 pending) |
| **YOLO** | Active profile badge (previously observed) | Merge a PR without a formal GitHub approval review | Reflects `required_approving_review_count = 0` in KI-022; not a goal, as independent review remains mandatory process |
| **Quickdraw** | Active profile badge | Close an issue or PR within 5 minutes of opening | Applicable only to genuine rapid triage; never artificially open/close issues |
| **Pair Extraordinaire** | Active profile badge | Co-author a merged PR commit via `Co-authored-by:` trailer | Requires genuine collaboration and consenting human contributor email; **never** add AI or fabricated coauthors |
| **Galaxy Brain** | Active profile badge | Two or more accepted answers in GitHub Discussions | Not applicable unless repository Discussions Q&A is enabled and genuine questions are answered |
| **Starstruck** | Active profile badge (6 stars observed earlier) | Repository receives 16 / 128 / 512 / 4,096 stars | Externally awarded by community users; cannot be promised or manufactured |
| **Public Sponsor** | Active profile badge | Sponsor an open-source contributor via GitHub Sponsors | Personal external account action; outside project scope |
| **Heart On Your Sleeve / Open Sourcerer** | Unconfirmed / preview / non-standard | Historically discussed or restricted preview badges not consistently documented across standard public rollouts | Not verified active; do not target |
| **Arctic Code Vault / Mars 2020 Helicopter** | Retired historical snapshots | Contributed to archived 2020 snapshot or NASA Ingenuity dependencies | Historical only; no longer earnable |
