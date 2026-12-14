# M4 (core) and M5 — Certificate, tie-out, error injection, playbook

Parsing real certificate PDFs is the rest of M4 and waits for downloaded files. Everything here
works on typed data and is tested without the network.

## What was built

- `certificate/model.py` — the Annex-VA certificate: rows (assets, liabilities, the covered debt,
  other pari-passu debt, interest accrued, printed totals) and columns C-O.
- `certificate/cover.py` — security cover as defined in Chapter V §3 of the circular (p.59):
  assets having the charge ÷ (corresponding debt + interest accrued). Exclusive uses column C,
  pari-passu column F; market cover uses K+L or M+N. Plus the certificate's own arithmetic:
  row totals (J, O) and section totals.
- `recon/tieout.py` — compares our figure with the issuer's at the precision the issuer printed.
- `recon/playbook.py` — explains a break by recomputation (see below).
- `env/synthetic.py` — seeded synthetic issuers (standalone and consolidated, 8 quarters,
  four covenant types) with one planted case per run and a ground-truth label.
- `scripts/eval_playbook.py` → `results/leaderboard.md`, `results/playbook_eval.json`.
- `scripts/eval_gate.py` + `results/eval_baseline.json` — CI fails if a score drops.

## The playbook

| Cause | Kind | Must reproduce |
|---|---|---|
| Different definition of one term (e.g. debt incl. lease liabilities) | systematic | every reported quarter |
| TTM vs annualised vs as reported | systematic | every reported quarter |
| Standalone vs consolidated | systematic | every reported quarter |
| Computed from amounts rounded to whole crore (benign) | systematic | every reported quarter |
| One term entered ×100 or ÷100 (lakh/crore slip) | one-off | the broken quarter |
| Previous quarter's figure carried forward | one-off | the broken quarter |

One change at a time. Two simultaneous changes stay unexplained on purpose.

## What the evaluation says

See `results/leaderboard.md`. The interesting part is the detection table:

- Exact tie-out at printed precision catches every planted error, but also flags the benign
  rounding cases.
- The playbook then labels those as rounding, so what is left for a person to review is
  exactly the real errors.
- The "within 1%" baseline looks tidy but misses small real errors.

The explanation scores are high because the synthetic cases contain only error types the
playbook knows. That shows the mechanism works; it doesn't predict real-world performance. In
TapeRecon, the hand-written playbook explained 4 of 20 real breaks.

## Hardest bug

`model_copy(update=...)` in Pydantic doesn't validate. Passing the string `"quarterly"` instead
of `Frequency.QUARTERLY` produced a model whose field was a plain string, and it failed later
with `'str' object has no attribute 'due_on'`. Rule now: only pass enum members to
`model_copy`.

## Real certificates (added after downloading Muthoot Finance)

The real Annexure A pages are scans printed sideways, with seals and signatures over the table.
`ingest/annex_va_ocr.py` reads them by detecting the ruled grid, choosing the rotation by
keyword score, OCRing each cell and mapping labels to SEBI's fixed row names. Repairs (decimal
point read as a comma or dropped; a stamp read as digits) are only made where the row's printed
total confirms them, and every repair is logged. A certificate whose totals still don't add up
is reported as unreadable, not guessed.

Result so far: 1 of 8 quarters fully verified; see `results/recon_muthoot.md` and
`docs/open_questions.md`.

## Interview questions

**1. Why compare at printed precision instead of using a tolerance?**
A tolerance is either too loose (hides real errors on small ratios) or too tight (flags
rounding). The issuer printed 2 decimals, so equality at 2 decimals is the exact claim they
made. Rounding is then handled as an explicit, explained cause instead of being hidden.

**2. Why must a systematic cause match every quarter?**
A definition choice applies to every quarter. If "debt includes leases" only reproduces one
quarter, it's a coincidence, not the cause. Requiring all quarters removes most coincidental
matches.

**3. Why only one change at a time?**
With many candidate changes, combinations multiply quickly and some combination will match by
luck. A wrong but confident explanation is worse for a trustee than "unexplained, please
review".

**4. Your playbook scores 100%. Why shouldn't I be impressed?**
Because the test cases only contain errors the playbook was built to find. The useful results
are the trade-off in the detection table and the zero wrong-explanation rate. Real filings will
have breaks it can't explain, and the right outcome for those is to say so.

**6. How do you stop OCR errors becoming wrong results?**
The certificate's own totals act as a checksum. Repairs are only accepted when a total confirms
them, and a certificate that still doesn't add up is marked unreadable instead of reported.

**5. How is the certificate's own arithmetic useful if you recompute everything anyway?**
It catches a different problem: a certificate that doesn't add up in its own printed figures
(e.g. one line entered in lakh while the rest are in crore). That's an issue to raise with the
issuer before any ratio is worth comparing.
