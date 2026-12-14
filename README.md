# CovenantDesk

Quarterly covenant and security-cover monitoring for Indian listed bonds (NCDs).

Every quarter, a debenture trustee has to check each bond issuer's financial covenants and security cover certificate: read the covenants in the offer document, rebuild the ratios from the issuer's results, compare them with what the issuer certified, chase every difference, and get sign-off. CovenantDesk automates that workflow on public data from NSE/BSE.

Same idea as [TapeRecon](https://github.com/Kingdarklord15/taperecon): language models read the documents, but every number is computed and checked in code, and nothing is final until a person signs off.

## Status

| Part | State |
|---|---|
| Domain notes and feasibility ([docs/notes/M0_domain.md](docs/notes/M0_domain.md), [docs/feasibility.md](docs/feasibility.md)) | done |
| Metric library with named definition variants | done |
| Covenant rule language and evaluator | done |
| Security cover certificate model and cover formulas (Annex-VA) | done |
| Tie-out at printed precision | done |
| Error injection and playbook investigator, with evaluation | done |
| Real filings for the first issuers | downloading by hand |
| Covenant extraction and certificate PDF parsing | next |

## Results so far

On seeded synthetic cases only: see [results/leaderboard.md](results/leaderboard.md), generated
by `scripts/eval_playbook.py`. CI runs `scripts/eval_gate.py` and fails if a score drops below
[results/eval_baseline.json](results/eval_baseline.json). Results on real filings will be added
once they are downloaded.

Reference for the rules: SEBI Master Circular for Debenture Trustees, 28 September 2026.

## Run it

```
uv sync --all-groups
uv run pytest
uv run python scripts/eval_playbook.py
```

## Planned

- Covenant extraction from offer documents, with the source quote and page for each covenant
- Ratio and security cover recomputation from quarterly XBRL results
- Tie-out against the issuer's certificate, with every break listed and explained
- Watchlist for issuers close to a covenant limit
- Review and sign-off step with an audit log
- Excel/PDF quarterly monitoring report

## Note

This is a monitoring and analysis tool. It does not make legal determinations of default.
