<div align="center">

# CovenantDesk

**An AI-assisted desk that checks Indian listed bonds' covenants every quarter, explains every
mismatch, and waits for a person to sign off.**

Built on real public filings for three issuers: Muthoot Finance, Navi Finserv and UGRO Capital.

[![CI](https://github.com/Kingdarklord15/CovenantDesk/actions/workflows/ci.yml/badge.svg)](https://github.com/Kingdarklord15/CovenantDesk/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Tests](https://img.shields.io/badge/tests-243%20passing-brightgreen)
![LangGraph](https://img.shields.io/badge/orchestration-LangGraph-1C3054)
![Local LLM](https://img.shields.io/badge/LLM-Qwen2.5%20via%20llama.cpp-555)

**[Live demo](https://kingdarklord15.github.io/CovenantDesk/)** ·
[What it does](#what-it-does) · [Results](#results-at-a-glance) ·
[How the AI is kept honest](#how-the-ai-is-kept-honest) · [Quick start](#quick-start) ·
[Tour](#a-tour-of-the-app) · [Limitations](#limitations)

</div>

![CovenantDesk watchlist: every covenant on every issuer, with headroom and breach probability](docs/img/overview.png)

---

## The problem

When an Indian company issues listed bonds (non-convertible debentures, NCDs), it promises its
bondholders to stay within limits: capital adequacy above 20%, bad loans below 5%, debt below
four times net worth, enough assets pledged to cover the debt. A **debenture trustee** watches
those promises for the bondholders. Every quarter, for every issuer, an analyst has to:

1. read the covenants in a 100-1,000 page offer document;
2. rebuild each ratio from the issuer's results - often scanned PDFs;
3. compare them with what the issuer and the trustee's own copies certify;
4. chase every difference to a cause;
5. sign off, or escalate a potential breach, with an audit trail.

It's slow, manual and error-prone, and SEBI gives the trustee a deadline (75 days after the
quarter). CovenantDesk does the whole workflow on real public filings and measures how well
each part works.

> **Core principle: AI reads, code computes.** Language models may find a covenant in a
> document or propose why a figure differs. Every number is computed by tested Python over
> `Decimal`, every quote is checked against the PDF, every proposed cause is verified by
> recomputation, and nothing is final until a person signs off.

## What it does

| Step | What happens | Result on the real filings |
|---|---|---|
| **1. Read the covenants** | BM25 finds the covenant pages; an LLM picks clauses and metrics; code checks each quote is on its page and reads the numbers from it. Reviewed into `data/covenants/`. | 18 covenants across 3 issuers, each with page and verbatim quote, re-checked against the PDF by tests |
| **2. Read the figures** | Scanned results read from Tesseract word positions, with column dates from SEBI's standard layout; sideways scanned cover certificates by OpenCV grid + per-cell OCR, repaired only when the certificate's own totals confirm it. A figure printed in two filings must agree. | Every source file listed in `data/manifest.csv` with URL and SHA-256; ambiguous reads left as *cannot test*, never guessed |
| **3. Tie out** | Recompute each ratio and compare at the precision the issuer printed. | Muthoot cover ties to the trustee in **8 of 8** quarters; UGRO debt-equity ties; Navi breaks in 2 quarters |
| **4. Test covenants** | Safe expression language over named definition variants; missing inputs raise, never default to zero. | 3 untestable Navi covenants and 3 UGRO ones flagged with the figure each needs |
| **5. Investigate breaks** | Playbook tries every cause; an LLM agent with read-only tools and a verifier is compared on the same breaks. | Navi's ratio uses total equity incl. ₹500m of CCPS, not its footnote's formula - found by the playbook |
| **6. Watch** | Headroom, trend, and a next-quarter breach probability calibrated with isotonic regression. | 3 red, 5 amber, 5 green; [watchlist](results/watchlist.md) |
| **7. Sign off** | LangGraph pauses for a reviewer; approving red items needs a note; hash-chained audit log; Postgres/SQLite history; Excel + PDF pack with a clarification letter. | Packs for all 3 issuers in `results/reports/` |

### What it found that a person would want to know

- **Muthoot:** the trustee's own copy for Jun 2026 carries **₹2,413 crore less debt** than the
  issuer's certificate with the same total liabilities - one of its lines exceeds its own parts
  by ₹2,409.51 crore. With the full debt, as the covenant requires ("100% ... including
  interest"), cover is 1.0788x, not 1.0972x. [recon](results/recon_muthoot.md)
- **Navi:** the printed debt-equity ratio doesn't follow its own footnote; Sep 2025 net worth
  was restated a year later by **exactly** that quarter's deferred tax assets; the issuer's
  compliance statement lists net NPA "< 4%" where the offer document says 3%.
  [recon](results/recon_navi.md)
- **UGRO:** a new issue, first test 31 Dec 2026. Debt to net worth 3.62x against 5.5x, but its
  capital and NPA covenants are on a consolidated / %-of-AUM basis the filings don't disclose,
  and standalone CRAR fell from 21.17% to 18.76% against 15%. [recon](results/recon_ugro.md)

What it couldn't explain is in [docs/open_questions.md](docs/open_questions.md).

## Results at a glance

Every number below is produced by a script in this repo. None is typed in by hand.

| What was measured | Result | Source |
|---|---|---|
| Detect planted breaks (450 seeded cases) | **F1 1.000** with the rounding check (tie-out alone 0.933; "flag if >1% off" misses 5%) | [`results/leaderboard.md`](results/leaderboard.md) |
| Explain planted breaks, playbook | **100%** correct, **0%** wrong explanations, typos and compound errors left unexplained | [`results/leaderboard.md`](results/leaderboard.md) |
| Extract covenants from an 11-covenant IM | precision **1.00**, recall 0.64, every threshold exact (Qwen2.5-3B); 7B: 0.89 / 0.73; regex: 0.57 | [`results/extraction.md`](results/extraction.md) |
| False covenants in a 1,071-page prospectus with none of its own | **0** (3B), 1 (7B), 30 (regex) | [`results/extraction.md`](results/extraction.md) |
| LLM investigator on 24 synthetic breaks | one-shot: **wrong on 88%**; tools + verifier: **never wrong**, right on 29% | [`results/investigator_qwen2.5-3b.md`](results/investigator_qwen2.5-3b.md) |
| LLM investigator on the real Navi break | one-shot: right category, wrong mechanism, unchecked; tools + verifier: "unexplained" after 2 tests | [`results/investigator_real.md`](results/investigator_real.md) |
| Breach-probability calibration error (ECE) | **0.020 → 0.008** after isotonic calibration | [`results/calibration.md`](results/calibration.md) |

## How the AI is kept honest

| # | Gate | What it stops |
|---|---|---|
| 1 | **Quote on the page** | A covenant whose quote isn't in the PDF page text is dropped (small OCR typos are repaired to the page's own text). |
| 2 | **Threshold in the quote** | The number must be written in the quote; then rules, not the model, read the comparator, threshold and unit. |
| 3 | **Totals confirm OCR** | An OCR repair (a dropped decimal, a misread digit) is accepted only if the certificate's own column totals then add up. |
| 4 | **Printed twice, must agree** | A figure from two filings is used only if both printings agree; otherwise *cannot test*. |
| 5 | **Read-only tools, constrained JSON** | The investigator can only call typed tools that recompute with the engine's code; at most 12 calls. |
| 6 | **Verifier** | A conclusion counts only if a tool result in that session reproduced the issuer's figure - in every quarter for a definition change. |
| 7 | **Human sign-off** | Nothing is final until a person decides; approving red items needs a written note; every step is in a hash-chained log. |

### The LLM agent on the real break

| Investigator | Answer on Navi's debt-equity break | Checked by code? |
|---|---|---|
| Playbook (every hypothesis) | the ratio uses total equity, incl. ₹500m of CCPS | yes, every quarter |
| LLM, one shot | "definition" - but blames subordinated debt / accrued interest | no |
| LLM, tools + verifier | tested two wrong variants, then "unexplained" | yes |

A small local model can't run this search, so the playbook stays the production path. The
verifier is why the agent says "I don't know" instead of a plausible wrong answer.

## Quick start

```bash
uv sync --all-groups --all-extras          # Python 3.12; OCR also needs the tesseract binary
uv run pytest                              # 243 tests, no network, no model
uv run uvicorn covenantdesk.app.main:app   # http://127.0.0.1:8000 - serves the committed results
docker compose up --build                  # the same app with Postgres
```

Rebuild results from the raw filings (listed with URLs and SHA-256 in `data/manifest.csv`):

```bash
uv run python scripts/recon_muthoot.py && uv run python scripts/recon_navi.py \
  && uv run python scripts/recon_ugro.py && uv run python scripts/watchlist.py
uv run python scripts/signoff.py navi      # pauses for your decision
```

LLM evals need any OpenAI-compatible model server - for example Ollama:

```bash
ollama pull qwen2.5:3b
COVENANTDESK_LLM=ollama:qwen2.5:3b uv run python scripts/eval_extraction.py
```

## A tour of the app

| | |
|---|---|
| **Covenants read:** each with its quote, page and how it's computed. ![Covenants](docs/img/covenants.png) | **Tie-out:** our figure next to the issuer's, at its printed precision. ![Tie-out](docs/img/tieout.png) |
| **Covenant tests:** every quarter, with *cannot test* where a figure is missing. ![Tests](docs/img/tests.png) | **Break investigation:** playbook vs LLM, with the agent's trace. ![Breaks](docs/img/breaks.png) |
| **Sign-off:** the run waits for a person; red items need a note. ![Sign-off](docs/img/signoff.png) | **Audit trail:** hash-chained, with a live integrity check. ![Audit](docs/img/audit.png) |

## Repository layout

| Package | Does |
|---|---|
| `metrics` | line items, units, 22 named definition variants ([data dictionary](docs/data_dictionary.md)) |
| `covenants` | covenant model, safe expression language, evaluator with statuses and headroom |
| `certificate` | SEBI Annex-VA security cover certificate and cover formulas |
| `ingest` | Annex-VA OCR, trustee copies, results tables from word positions |
| `extract` | page retrieval, regex baseline, LLM extraction with quote verification |
| `recon` | tie-out, playbook, LLM investigator with verifier |
| `env` | seeded synthetic environment with planted errors ([docs](docs/environment.md)) |
| `monitor` | projection, isotonic calibration, simulated histories |
| `llm` | one client for Ollama / llama.cpp / OpenAI / Anthropic, with a reply cache |
| `workflow`, `audit`, `store`, `report` | sign-off graph, hash-chained log, SQLAlchemy + Alembic, Excel/PDF |
| `app` | FastAPI app; `scripts/build_site.py` publishes the read-only snapshot |

Design: [docs/architecture.md](docs/architecture.md). Notes with interview questions for each
stage: [docs/notes](docs/notes). Demo script: [docs/demo_script.md](docs/demo_script.md).

## Limitations

- **Three issuers, public data only.** A trustee gets ALM statements, borrower concentrations
  and loan-level data; these covenants are reported as *not in filings* here.
- **Our copy of Navi's IM is a draft** key information document; the executed terms could differ.
- **Small local models.** The LLM results are Qwen2.5-3B and 7B on 2 CPU cores. The 7B model
  ran out of memory in multi-turn tool use on an 8 GB machine, so its investigator isn't reported.
- **Synthetic evals prove the method, not the numbers.** Break detection and calibration are
  measured on seeded synthetic histories; real-world rates need more issuers.
- **One real break.** The real-break comparison is a single case; it's a demonstration, not a
  benchmark.

## Note

A monitoring and analysis tool. It reports a *potential breach that requires trustee review*,
never a default. Reference for the rules: SEBI Master Circular for Debenture Trustees,
28 September 2026.
