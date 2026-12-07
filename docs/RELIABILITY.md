# Reliability measurements

These are synthetic observations on shared GitHub Linux CI, Python 3.12,
PostgreSQL 16 and production-built Next.js/Chromium. Emitted JSON includes
actual versions/platform. They are not service-level or capacity commitments.

## Dataset and targets set before measurement

| Scenario | Dataset/samples | Review target |
|---|---|---|
| Report creation | 1,000 assignments/outcomes/exposures; 500 per arm; 100/150 conversions; 20 actual API POSTs | p95 < 2,000 ms |
| Immutable report read | Same saved report; 20 actual member API GETs | p95 < 500 ms; three SELECTs/request |
| Concurrent read | Four workers, 20 total reads | Correct unchanged responses, 60 SELECTs, no connection leak after failure/recovery |
| Workspace page | Five desktop navigations; real Next.js/PG fixture | Visible-data readiness p95 < 5,000 ms |
| AI history | 1,000 generations/500 decisions; 100-row pages; 20 warm reads | Bounded pages; one first-page/two cursor SELECTs |

`tests/test_m6_api_measurements.py` emits `M6_API_MEASUREMENT`; the browser
emits `M6_PAGE_MEASUREMENT`. Budgets are review gates, not brittle unit timing
assertions: overruns remain unresolved until investigated and recorded.
Percentiles use nearest rank (with five page samples, p95 is the maximum).
Browser readiness is observed after the seeded
experiment link is visible; load-event time is separate. Five same-context
navigations mix cold first-navigation assets and later cached assets, and
include test observation overhead.

The API fixture independently checks 20%/30% rates, +10 percentage points risk
difference, source and hashes. It injects one read failure, checks a redacted
error, then a successful unchanged report and zero checked-out connections.
EXPLAIN records are separate evidence-table filter probes, not complete report
transaction plans. API timings include DB/calculation/serialization and test
HTTP overhead with a synthetic verifier, not external OIDC latency.

## Accepted history evidence

PR #32 exact-head `47825858444` and post-merge `47827530276` proved history
bounds/query reduction. Python 3.12.16/PostgreSQL 16.16 Linux: the former
all-history shape used 1,501 SELECTs and 1,093.099 ms for 1,000 records. The
new first page used one SELECT, cursor page two. Twenty warm 100-row repository
reads: p50 10.064 ms/p95 14.641 ms. Different returned row counts mean this is
not an equal-work end-to-end speedup comparison. The joined-page EXPLAIN is
in that CI log; no speculative index migration was added.

## Accepted report, page and recovery evidence

PR #33 exact-head `47891174790` and post-merge `47892337303` passed all seven
jobs (199 PostgreSQL tests plus two migration checks; 94.30% package coverage;
47 web unit tests, 25 browser passes/two explicit viewport skips, real OIDC).
Final exact-head report POST p50/p95: 130.106/268.062 ms; GET: 10.898/11.941 ms.
POST/GET used eight/three SELECTs. Four workers completed 20 reads in 216.663 ms;
injected failure returned redacted HTTP 500, then unchanged HTTP 200, without
connection leakage. Visible page readiness p50/p95: 199.5/424.9 ms. All review
targets were met. Dependency/SAST jobs passed. These measurements establish
only the synthetic scenarios above, not production capacity or public readiness.
