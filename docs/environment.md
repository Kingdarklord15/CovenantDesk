# The synthetic environment

Real filings give a handful of breaks; you can't measure a break investigator on a handful.
`covenantdesk.env.synthetic` generates covenant histories with a known error planted in them,
so every method can be scored against the truth. It is seeded: the same seed gives the same
case, bit for bit.

## A case

`make_case(seed, planted)` returns:

- a covenant (a ratio such as debt / net worth, with named definition variants);
- six quarters of standalone and consolidated `Period`s with realistic NBFC balance sheets;
- the issuer's **reported** figure for each quarter, printed at 2 decimals;
- the label: what was planted, and in which quarters.

| Planted | What the "issuer" did | Right answer |
|---|---|---|
| `clean` | nothing | no break |
| `definition` | used another variant of one term, every quarter | `definition` |
| `measurement` | annualised or trailing-twelve-month flows instead of as reported | `measurement` |
| `basis` | consolidated instead of standalone figures | `basis` |
| `unit_slip` | one amount in lakh instead of crore (or the reverse), one quarter | `unit_slip` |
| `stale_quarter` | reprinted last quarter's figure | `stale_quarter` |
| `rounding` | computed from amounts rounded to whole crore (benign) | `rounding` |
| `typo` | an arbitrary wrong number | detected, **unexplained** |
| `compound` | two systematic changes at once | detected, **unexplained** |

`typo` and `compound` are there on purpose: a method that "explains" them is guessing.

## Tasks and scores

| Task | Script | Score |
|---|---|---|
| Detect breaks | `scripts/eval_playbook.py` | precision / recall / F1 against planted, with `rounding` as a negative |
| Explain breaks (playbook) | `scripts/eval_playbook.py` | correct, ambiguous, **wrong explanation** (the costly error) |
| Explain breaks (LLM) | `scripts/eval_investigator.py` | the same, plus model calls, tokens, conclusions the verifier rejected, budget exhausted |
| Calibrate breach risk | `scripts/eval_calibration.py` | ECE and Brier, raw vs isotonic; same-budget comparison with a headroom rule |

The investigator's interface is already environment-shaped: `Workbench` holds the state, each
tool call is an action with a typed result, `conclude` ends the episode, and the verifier
decides whether the conclusion is accepted. A reward for RL would be +1 for the right label,
0 for `unexplained`, a large negative for a wrong label, minus a small cost per call - which
is exactly the trade-off the eval tables report.

## CI gate

`scripts/eval_gate.py` reruns the deterministic evals and fails the build if any score drops
below `results/eval_baseline.json`. LLM evals aren't in CI (no model there); their last runs are
kept in `results/` with the model name.
