# Progress

## 14 Dec 2026

- Set up the project (uv, ruff, mypy strict, pytest, CI).
- M0: read the 28 Sep 2026 DT master circular. Domain notes, feasibility table, ADR 0001.
  Deadline correction: the trustee's quarterly security cover certificate is due within 75 days
  (90 for the last quarter), not 60/75 as in older circulars.
  NSE is unreachable from my build machine and BSE's API refuses scripted requests, so the first
  filings are downloaded by hand.
- M2: metric library — 17 named variants + every line item as `.reported`, units, annualised and
  TTM periods. 42 tests.
- M3 part 1: covenant rule language, safe expression parser, evaluator with statuses and
  headroom. 83 tests in total.

Next: download offer documents, results and certificates for 3 issuers; then covenant
extraction (M3 part 2) and certificate parsing (M4).
