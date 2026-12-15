# CovenantDesk

**Live read-only snapshot: https://kingdarklord15.github.io/CovenantDesk/**

Quarterly covenant and security-cover monitoring for Indian listed bonds (NCDs), built around
the debenture trustee's workflow.

Every quarter a debenture trustee has to check each issuer's financial covenants and security
cover: read the covenants in the offer document, rebuild the ratios from the issuer's results,
compare them with what the issuer certified, chase every difference, and sign off. CovenantDesk
does that on public filings.

Same rule as [TapeRecon](https://github.com/Kingdarklord15/taperecon): **models read, code
computes.** A language model may find a covenant or suggest why a figure differs, but every
number is recomputed in code, every quote is checked against the PDF, and nothing is final
until a person signs off.

## What it found on real filings

**Muthoot Finance - security cover, 8 quarters.** The issuer's Annex-VA certificates are
sideways scans; the trustee's (IDBI Trusteeship) copies are digital. Cover recomputed with
SEBI's formula ties to the trustee's stated cover in **all 8 quarters** that have one (6 fully
confirmed by column totals, 2 on totals only). Sep 2026 is 1.0785x on the issuer's certificate.
- For Jun 2026 the trustee's copy carries **₹2,413 crore less** pari-passu debt than the
  issuer's own certificate, with the same total liabilities. A row check finds why: one line
  in the trustee's copy has a total that exceeds its own parts by ₹2,409.51 crore. With the
  full debt, as the covenant requires ("100% ... including interest"), cover is 1.0788x, not
  1.0972x. Both still round to the trustee's stated 1.1.
[results/recon_muthoot.md](results/recon_muthoot.md)

**Navi Finserv - nine ratio covenants from the IM, 5 quarters.**
[results/recon_navi.md](results/recon_navi.md)
- CRAR, GNPA, NNPA and minimum net worth pass with wide headroom.
- The published **debt-equity** ratio doesn't follow its own footnote: the footnote leaves out
  ₹500m of CCPS, the number includes them. The playbook found this unaided.
- **Net worth was restated**: Sep 2025 is 30,427.32 (₹m) in its own filing and 31,298.76 a year
  later. The gap equals that quarter's deferred tax assets exactly - the definition changed.
- **Debt / tangible net worth can't be tested** from public filings (the IM deducts equity
  investments and FLDG, which results don't show). The engine says *cannot test* and drafts the
  question for the issuer instead of guessing; a labelled proxy shows 3.28x against 4x.
- Navi's **own compliance statement** for the same ISIN lists net NPA "less than 4%" (the IM
  says 3%) and doesn't mention six of the IM's covenants. Our IM copy is a draft key
  information document, so this is a question for the issuer, not a conclusion.

**UGRO Capital - a new issue, tested pro forma.** INE583D07687 was allotted on 30 Sep 2026;
its six covenants are tested on the **consolidated** balance sheet from 31 Dec 2026, so the
engine says *not due* and shows what they would have read.
[results/recon_ugro.md](results/recon_ugro.md)
- Consolidated debt-equity recomputed from the balance sheet ties (3.71, 3.62); debt to net
  worth is 3.62x against 5.5x.
- Capital adequacy and NPA covenants are on a consolidated basis and NPAs are a share of
  **AUM**; the filings give them standalone and as a share of loans. They can't be tested
  from public data, and standalone CRAR has fallen from 21.17% to 18.76% (limit 15%) - the
  thing to ask about before the first test.

Things it couldn't explain are listed in [docs/open_questions.md](docs/open_questions.md).

## Evaluations

| What | Result | File |
|---|---|---|
| Break detection, synthetic (450 seeded cases) | tie-out at printed precision + rounding check: P 1.00 / R 1.00; 1% rule misses 4% | [leaderboard](results/leaderboard.md) |
| Explaining breaks, playbook | 100% correct, 0% wrong explanation (with honest caveats) | [leaderboard](results/leaderboard.md) |
| Covenant extraction, Navi IM (11 covenants) | Qwen2.5-3B: precision **1.00**, recall 0.64; Qwen2.5-7B: precision 0.89, recall 0.73; every threshold exact for both; regex: precision 0.57-0.70 | [extraction](results/extraction.md) |
| Hard negative: Muthoot 1,071-page prospectus | 3B: **0** false covenants; 7B: 1; regex: 30 | [extraction](results/extraction.md) |
| Explaining breaks (24 cases): playbook vs 3B LLM one-shot vs 3B LLM with tools + verifier | playbook 100%; one-shot LLM **wrong on 88%**; tools + verifier: never wrong, right on 29%, gives up on the rest | [investigator](results/investigator_qwen2.5-3b.md) |
| Next-quarter breach probability | isotonic calibration: ECE 0.020 → 0.008 | [calibration](results/calibration.md) |

LLM results use **Qwen2.5-3B and 7B (Instruct, Q4) on 2 CPU cores** through a local llama.cpp
server - no API keys. The 7B model ran out of memory on this 8 GB machine in multi-turn tool use,
so only the 3B investigator is reported. The bigger model reads more covenants but is less
strict about what counts as one. CI reruns the deterministic evals and fails if a score drops below
[results/eval_baseline.json](results/eval_baseline.json).

## How it works

```
offer document ──► retrieve pages ──► LLM drafts covenants ──► quotes verified ──► person reviews
                                       (numbers read by rule)        │
results / certificates ──► OCR / table readers ──► Period figures    ▼
                                │                         covenant engine (Decimal)
             printed twice? must agree                          │
                                                tie-out at the issuer's printed precision
                                                                │ break
                                            playbook / LLM investigator (verified causes)
                                                                │
                      watchlist (headroom, trend, calibrated P) ─► sign-off (LangGraph, waits
                                                                   for a person) ─► audit log
                                                                   + Excel / PDF pack
```

| Package | Does |
|---|---|
| `metrics` | line items, units, 22 named definition variants (debt, EBITDA, net worth, TNW...) |
| `covenants` | covenant model, safe expression language, evaluator with statuses and headroom |
| `certificate` | SEBI Annex-VA security cover certificate and cover formulas |
| `ingest` | Annex-VA OCR, trustee certificates, results tables from word positions |
| `recon` | tie-out, playbook, LLM investigator |
| `extract` | page retrieval, regex baseline, LLM extraction with quote verification |
| `monitor` | projection, isotonic calibration, simulated histories |
| `workflow`, `audit`, `report` | sign-off graph, hash-chained audit log, Excel/PDF pack |
| `app` | FastAPI pages |

Notes with interview questions for each stage are in [docs/notes](docs/notes).

## Run it

```
uv sync --all-groups --all-extras        # OCR also needs the tesseract binary
uv run pytest
uv run python scripts/eval_playbook.py
uv run python scripts/recon_navi.py       # needs the raw filings (see data/manifest.csv)
uv run python scripts/recon_ugro.py
uv run python scripts/build_site.py       # static snapshot in site/
uv run python scripts/watchlist.py
uv run python scripts/signoff.py navi     # pauses for your decision
uv run uvicorn covenantdesk.app.main:app  # http://127.0.0.1:8000
```

LLM evals need a model server, for example Ollama on a laptop:

```
ollama pull qwen2.5:3b
COVENANTDESK_LLM=ollama:qwen2.5:3b uv run python scripts/eval_extraction.py
```

Docker: `docker build -t covenantdesk . && docker run -p 8000:8000 covenantdesk`.

Raw filings are not in git; `data/manifest.csv` lists every file with its source URL and SHA-256.

## Note

A monitoring and analysis tool. It reports a *potential breach that requires trustee review*,
never a default. Reference for the rules: SEBI Master Circular for Debenture Trustees,
28 September 2026.
