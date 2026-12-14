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
| Real filings for the first issuers | downloading by hand |
| Covenant extraction, certificate parsing, tie-out | next |

Reference for the rules: SEBI Master Circular for Debenture Trustees, 28 September 2026.

## Run it

```
uv sync --all-groups
uv run pytest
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
