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

- Found Muthoot's standalone security cover filings on NSE (Dec 2025, Mar 2026, Jun 2026) and the
  debenture trustee's own certificates (IDBI Trusteeship, 8 quarters, text layer). The trustee's
  stated cover becomes the benchmark.
- Reader fixes found on real scans: a label under a seal inferred from row order, OCR slips in
  "LIABILITIES", an unlabelled Total row, one-digit misreads repaired only where the parts or the
  book value confirm them, and Tesseract's orientation guess replaced by keyword scoring.
- Trust is now per figure: a cover is reported when the columns it uses match the printed column
  totals, even if an unrelated cell was misread.
- Result: 30 Jun 2026 cover 1.0788x (book) / 1.0789x (market) ties to the trustee's 1.1 / 1.1.

- The trustee's certificates carry the issuer's Annex-VA statement as a digital table (in crore).
  Reader for it: PyMuPDF table extraction, or for plain-text layouts, number lines as rows with
  labels taken from the midpoint bands and fragments ("1 31 804 74") joined. Columns found by
  header text; for the plain-text layout, by the two known letter layouts (A-O, A-P).
- Arithmetic check now allows one unit in the last place per summed item for copies re-expressed
  in a larger unit (crore), and nothing more.
- Result: all 8 quarters with a trustee figure tie (6 fully confirmed, 2 on totals only).

Next: download offer documents, results and certificates for 3 issuers; then covenant
extraction (M3 part 2) and certificate parsing (M4).

## 14 Dec 2026 (evening)

- Issuer #2, Navi Finserv: IM for INE342T07627 (nine financial covenants, hand-encoded with
  quotes) and four quarterly results filings. New reader for the Reg 52(4) ratio table and the
  balance sheet from Tesseract word positions, with column dates taken from the SEBI layout.
  A figure printed in two filings must agree.
- Findings: Navi's debt-equity footnote omits CCPS that the printed ratio includes; net worth
  for Sep 2025 was restated by exactly its deferred tax assets. Debt/TNW is untestable from
  public filings; reported as such with a labelled proxy.
- Covenant extraction: BM25 retrieval, regex baseline, LLM extractor with verified quotes and
  rule-read numbers. Muthoot's shelf prospectus as a hard negative.
- Provider-agnostic LLM client (OpenAI-compatible / Anthropic / fake) with a reply cache. Ran
  Qwen2.5-3B locally on CPU via llama.cpp.
- LLM investigator with read-only tools and a verifier; three-way comparison with the playbook.
- Monitoring: damped-trend projection, isotonic calibration (ECE), watchlist.
- Sign-off as a LangGraph graph that waits for a reviewer; hash-chained audit log; Excel and
  PDF pack; FastAPI app; Dockerfile.

## 15 Dec 2026

- Third issuer, UGRO Capital: KID for INE583D07687 (allotted 30 Sep 2026, first test
  31 Dec 2026), five results filings from the company's investor page. Pro forma tests;
  consolidated debt-equity ties; covenants on a consolidated / %-of-AUM basis can't be tested
  from public filings. Table reader: month-first and misspelt dates, footnote marks,
  Reviewed/Audited header rows, and a guard that skips a table with a missing column.
- Muthoot: tranche prospectus confirms the 100% cover includes interest. A row check shows the
  trustee's Jun 2026 copy moved Rs 2,409.51 crore out of the debt columns; the issuer's
  figure (1.0788x) is the right base.
- Navi: encoded the issuer's own compliance statement; it lists NNPA < 4% against the IM's 3%.
- Evals: Qwen2.5-7B for extraction; 3B investigator on 24 cases; found and fixed a tool
  that rejected variant names without their prefix. 7B tool use ran out of memory on 8 GB.
- Public read-only snapshot on GitHub Pages (`scripts/build_site.py`, gh-pages branch).
