# M3 (part 1) — Covenant rule language and evaluator

Extraction from offer documents is the second half of M3 and needs real documents. This part is
the target format the extractor will produce, and the code that tests it.

## What was built

- `covenants/expression.py` — a whitelist arithmetic language over metric names
  (`net_debt / ebitda`, `debt.incl_lease_liabilities / tnw`). Parsed with `ast`, but only
  numbers, dotted names, `+ - * /`, unary minus and brackets are accepted, so text from a
  document or a model can't run code.
- `covenants/model.py` — `Covenant`: type (SEBI Annex-VIA categories), formula, comparator,
  threshold (ratio, percent or amount with a unit), basis, measurement (as reported /
  annualised / TTM), frequency, term → metric-variant bindings, first test date, cure period,
  consequence, and the source (document, page, quote).
- `covenants/evaluate.py` — `check_covenant(covenant, history, as_of)` returns a
  `CovenantTest` with status, value, threshold, headroom, the value and variant of every term,
  and which variants were assumed.

## Statuses

| Status | Meaning |
|---|---|
| `pass` | Within the limit |
| `potential_breach` | Outside the limit — requires trustee review |
| `not_meaningful` | A denominator was zero or negative (e.g. negative EBITDA) |
| `cannot_test` | Missing input, missing quarters for TTM, or no figures on the required basis |
| `not_due` | Before the first test date, or not a test date for this frequency |
| `not_auto_tested` | Rating, reserve, negative and other non-financial covenants (listed only) |

The last three statuses that need a person (`potential_breach`, `not_meaningful`,
`cannot_test`) are all flagged with `needs_review`.

## Things the tests show

- **Definitions decide outcomes.** The same quarter passes a 4.35x Debt/TNW covenant with the
  default definitions (4.33x) and fails it when lease liabilities are added and deferred tax
  assets are deducted (4.40x).
- **Annualised vs TTM decides outcomes.** With one weak quarter in the last four, Net
  Debt/EBITDA is 2.73x annualised (pass) and 3.00x on TTM (breach of 2.8x).
- **Negative EBITDA doesn't pass.** Naively, −₹1,060 crore EBITDA gives a negative ratio that
  is "≤ 3.5x". The evaluator returns `not_meaningful` instead.

## Interview questions

**1. Why write your own expression language instead of using `eval`?**
The formula comes from a document via a language model. `eval` would run whatever text arrives.
A whitelist over the AST makes it impossible to express anything except arithmetic on known
metrics.

**2. What's the trap with Debt/EBITDA covenants?**
If EBITDA turns negative the ratio turns negative and looks comfortably under the ceiling,
exactly when the company is weakest. Any division by a non-positive number is treated as not
meaningful and sent for review.

**3. Why record whether a definition was assumed?**
Because a pass or breach based on an assumed definition is a weaker conclusion. The reviewer
needs to see "debt = debt.gross (assumed)" next to the result, not discover it later.

**4. Why does frequency matter if you have the figures every quarter anyway?**
An annual covenant tested on a September quarter can produce a "breach" the bond terms don't
recognise. False alarms cost a trustee as much credibility as missed breaches.

**5. How would you add a new covenant type, say Debt to Value?**
Add the metric(s) to the library with hand-checked tests, then write the covenant formula with
them. The rule language itself doesn't change.
