# M2 — Metric library

## What was built

- `metrics/units.py` — `Unit` (rupees, thousand, lakh, million, crore) and a parser for the unit
  wording in filing headers. Everything inside is held in rupees as `Decimal`.
- `metrics/period.py` — `Period`: one reporting period for one issuer on one basis
  (standalone / consolidated). Stock items are period-end positions, flow items cover `months`.
  `annualised()` scales flows to 12 months; `trailing_twelve_months()` sums four consecutive
  quarters and takes the balance sheet from the latest.
- `metrics/library.py` — 17 named variants across debt, net debt, EBITDA, EBIT, debt service,
  net worth, TNW and asset quality, plus every raw line item as `<field>.reported`.
  `DEFAULTS` maps a bare term (`ebitda`) to the variant used when a document doesn't define it.

Ratios aren't metrics. `net_debt / ebitda` is written in the covenant, so the library only
needs the terms.

## Decisions

- **Missing ≠ zero.** A missing required item raises `MissingInput`. Only items that are
  genuinely absent for many issuers (deposits, subordinated debt, goodwill, other bank
  balances, exceptional items) are treated as zero when missing.
- **No rounding in the library.** Rounding only happens at the tie-out step, to the precision
  the issuer printed.
- **Annualise as `value * 12 / months`**, not `value * (12 / months)`: one division instead of
  two, so 9-month figures don't pick up an extra rounding step. A Hypothesis test found this.

## Tests

42 tests: a hand-worked expected value for every named variant (and a test that fails if a new
variant is added without one), unit parsing, TTM rules (consecutive quarters, same basis, any
missing quarter makes the sum missing), and property tests (net debt ≤ gross debt; TNW variants
ordered; annualisation is linear).

## Interview questions

**1. Why have several definitions of "debt" instead of one correct one?**
Because the bond document decides what "debt" means, and documents differ: some include lease
liabilities, some interest accrued, some exclude subordinated debt. If the code had one
definition, every difference would show up as an unexplained break.

**2. Why `Decimal` and not `float`?**
Money and ratios are compared against thresholds and against figures printed to two decimals.
Binary floats can't represent 0.1 exactly, so a ratio of exactly 4.00 could appear as
4.0000000001 and fail a "≤ 4.0" test.

**3. What's the difference between annualised and trailing-twelve-month EBITDA?**
Annualised takes one period and scales it (a quarter × 4), so seasonality distorts it. TTM adds
the actual last four quarters. Covenants specify which; using the wrong one is a common break.

**4. Why is a missing value an error rather than zero?**
Zero is a valid number and would give a confident wrong ratio. An explicit error lets the
engine say "can't test this covenant this quarter: lease liabilities not reported".

**5. How do you know the tests cover every metric?**
One test compares the set of named variants with the set of hand-checked expected values, so
adding a variant without a test fails CI.
