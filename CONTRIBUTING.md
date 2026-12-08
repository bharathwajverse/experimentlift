# Contributing to ExperimentLift

ExperimentLift is an early research build. The accepted M0-M6 deliverable includes synthetic fixed-horizon analysis, authenticated PostgreSQL APIs, review-gated AI demo proposals, a responsive Next.js application and EvidenceGuard reporting. M7 release/deployment acceptance is tracked separately. Check the [roadmap](docs/MASTER_ROADMAP.md), [verification matrix](docs/VERIFICATION_MATRIX.md), and [known issues](docs/KNOWN_ISSUES.md) before proposing a change.

## Prepare a change

1. Open a focused issue or pull request that states the user problem and acceptance evidence.
2. Work on a branch from `main`. Keep statistical code independent from API or storage code.
3. Add a failing regression test for each behavior change or confirmed defect, then implement the fix.
4. Run the focused test and the complete suite with `python -m pytest -q`. PostgreSQL tests require a disposable PostgreSQL 16 database; a local skip is not database verification.
5. Update the verification matrix before implementation and record demonstrated results in progress notes. Disclose any blocked check.

Use synthetic data in examples and tests. Do not commit real participant records, credentials, assignment salts, or provider tokens. See the [security and privacy design](docs/SECURITY_PRIVACY.md).

## Collaborate and review

Explain what changed, why, how it was tested, and what remains unverified in the pull request. Review the actual diff and passing CI before merging. The repository's [agent instructions](AGENTS.md) describe its full execution loop.

If two people genuinely author a commit together, GitHub supports a `Co-authored-by: Name <email>` trailer. Add it only with the other contributor's consent and their chosen GitHub-associated email address. Do not add a co-author merely to earn a profile achievement. See [GitHub's co-author guidance](https://docs.github.com/en/pull-requests/how-tos/commit-changes/creating-a-commit-with-multiple-authors).

ExperimentLift is licensed under the [MIT License](LICENSE). See [governance](docs/GOVERNANCE.md) and [KI-020/KI-021/KI-022](docs/KNOWN_ISSUES.md) for dependency-locking and branch-protection details.
