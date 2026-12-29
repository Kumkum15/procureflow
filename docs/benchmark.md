# Supplier list: cache off and on

Measured on 29 December 2026 with `k6/benchmark.ps1` on one Windows 11 laptop, using Docker Desktop,
the production image and one Uvicorn process. Load: 20 virtual users for 15 seconds, 500 suppliers,
100 per page. The order was off, on, off, on.

| Cache | Run | Requests/s | Average | Median | p95 |
|---|---|---|---|---|---|
| off | 1 | 65.9 | 298 ms | 280 ms | 508 ms |
| off | 2 | 71.5 | 273 ms | 257 ms | 471 ms |
| on | 1 | 92.2 | 213 ms | 200 ms | 324 ms |
| on | 2 | 85.1 | 231 ms | 218 ms | 355 ms |

Averaged over the two runs, the cache gave about 29% more requests per second and about 31% lower
p95 latency. All requests succeeded.

The gain is modest because the cache only replaces the supplier queries. Every request still
verifies the login token and loads the user from PostgreSQL. k6, the app and the database also
shared one laptop, so these numbers compare the two settings and do not predict production speed.

Full output: `k6-cache-off-run1.txt`, `k6-cache-on-run1.txt`, `k6-cache-off-run2.txt`,
`k6-cache-on-run2.txt`.
