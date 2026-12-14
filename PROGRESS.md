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

- M4 core: Annex-VA certificate model, cover formulas (read from the circular's p.59 images),
  certificate arithmetic checks, tie-out at printed precision.
- M5: seeded error-injection environment and playbook investigator. First evaluation came out
  at 100% on everything, which only meant the cases were too easy. Added benign rounding cases
  and compound (two-change) errors; exact tie-out now shows its real trade-off (it flags benign
  rounding, which the playbook then explains). Eval gate in CI.

- Downloaded Muthoot Finance: 8 quarterly results (Dec 2024 - Sep 2026) from the company site and
  the Mar 2024 draft shelf prospectus from SEBI. Muthoot's public NCDs have one quantitative
  covenant: 100% security cover.
- Annex-VA reader: finds the table by its ruled grid, picks the rotation under which the Annex-VA
  words are readable (Tesseract's own orientation guess turned one page upside down), OCRs each
  cell, maps labels to SEBI's row names, and repairs common OCR slips only where the
  certificate's own totals confirm the repair.
- The real table showed two mistakes in my model: column E is a Yes/No flag, and column H is two
  columns. Fixed.
- First real tie-out: 30 Sep 2026 reads cleanly and adds up; SEBI-formula cover 1.0785x vs printed
  "1.00/1.25" (open question 1). Other quarters documented in docs/open_questions.md.

Next: download offer documents, results and certificates for 3 issuers; then covenant
extraction (M3 part 2) and certificate parsing (M4).
