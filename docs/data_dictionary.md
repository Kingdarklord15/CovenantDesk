# Data dictionary

Every figure the engine uses, where it comes from, and every named definition built on it.
Amounts are stored in rupees as `Decimal`; filings print ₹ crore (Muthoot trustee copies), ₹ million
(Navi, Muthoot certificates) or ₹ lakh (UGRO) and are converted on read (`metrics.units`).
Ratios are stored as fractions (20% = 0.20).

## Sources

| Source | Issuers | Read by | What it gives |
|---|---|---|---|
| Offer document (IM / KID / prospectus) | all | `extract.*`, then reviewed into `data/covenants/*.json` | covenants: metric, comparator, threshold, page, verbatim quote |
| Quarterly results: balance sheet (half-year and annual filings) | Navi, UGRO | `ingest.results_table` (`BALANCE_SHEET_KEYS`) | line items below, standalone or consolidated |
| Quarterly results: Reg 52(4) ratio table | Navi, UGRO | `ingest.results_table` (`RATIO_KEYS`) | debt-equity, net worth, debt to assets, CRAR, gross/net stage 3 %, profit |
| SEBI Annex-VA security cover certificate (issuer's scan) | Muthoot | `ingest.annex_va_ocr` | columns C-O by row: assets, debt, cover |
| Trustee's copy of the Annex-VA statement and certificate | Muthoot | `ingest.trustee_statement`, `ingest.trustee_certificate` | the same table in ₹ crore; the trustee's stated cover |
| Issuer's statement of covenant compliance | Navi | hand-encoded, quotes tested (`data/covenants/navi_statement_*.json`) | covenants the issuer says it complied with |

Every downloaded file is listed in `data/manifest.csv` with its URL and SHA-256.

## Line items (`metrics.Period`)

| Field | Read from |
|---|---|
| `total_equity` | balance sheet: "total equity" |
| `equity_share_capital` | balance sheet: "equity share capital" |
| `instruments_entirely_equity` | balance sheet: "entirely equity" |
| `other_equity` | balance sheet: "other equity" |
| `prepaid_expenses` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `total_assets` | balance sheet: "total assets" |
| `equity_investments` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `fldg_managed_portfolio` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `goodwill` | balance sheet: "goodwill" |
| `intangible_assets` | balance sheet: "other intangible assets", "intangible assets" |
| `deferred_tax_assets` | balance sheet: "deferred tax asset" |
| `debt_securities` | balance sheet: "debt securities" |
| `borrowings_other` | balance sheet: "borrowings (other", "borrowings(other", "borrowings other" |
| `deposits` | balance sheet: "deposits" |
| `subordinated_liabilities` | balance sheet: "subordinated liabilities" |
| `lease_liabilities` | balance sheet: "lease liabilities" |
| `interest_accrued_on_borrowings` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `cash_and_equivalents` | balance sheet: "cash and cash equivalents" |
| `bank_balances_other` | balance sheet: "bank balance other", "bank balances other" |
| `liquid_investments` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `current_assets` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `current_liabilities` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `gross_stage3_assets` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `gross_advances` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `net_stage3_assets` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `net_advances` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `capital_adequacy_ratio` | Reg 52(4) ratio table: "crar", "capital adequacy", "capital to risk" |
| `tier1_ratio` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `gross_stage3_ratio` | Reg 52(4) ratio table: "gross stage 3", "gross stage", "gnpa", "gross npa" |
| `net_stage3_ratio` | Reg 52(4) ratio table: "net stage 3", "net stage", "nnpa", "net npa" |
| `revenue` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `other_income` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `finance_costs` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `depreciation_amortisation` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `exceptional_items` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `profit_before_tax` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `profit_after_tax` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `dividends_paid` | not in the filings read so far: a covenant that needs it reports *cannot test* |
| `principal_repayments` | not in the filings read so far: a covenant that needs it reports *cannot test* |

## Definition variants (`metrics.library.VARIANTS`)

A covenant names one variant per term; the playbook and the investigator try the others when a figure doesn't tie. Every line item also has a `<field>.reported` variant that uses the printed figure.

| Variant | Definition |
|---|---|
| `debt.gross` | Debt securities + other borrowings + subordinated liabilities + deposits. |
| `debt.incl_lease_liabilities` | Gross debt + lease liabilities (Ind AS 116 leases counted as debt). |
| `debt.incl_interest_accrued` | Gross debt + interest accrued on borrowings (as SEBI cover certificates count it). |
| `debt.excl_subordinated` | Gross debt without subordinated liabilities (often treated as quasi-equity). |
| `net_debt.cash_only` | Gross debt - cash and cash equivalents. |
| `net_debt.cash_and_bank` | Gross debt - cash - other bank balances (e.g. fixed deposits). |
| `net_debt.cash_bank_liquid` | Gross debt - cash - bank balances - liquid investments. |
| `ebitda.standard` | PBT + finance costs + depreciation & amortisation, for the period as reported. |
| `ebitda.excl_other_income` | Standard EBITDA without other income (operating earnings only). |
| `ebitda.excl_exceptional` | Adds back exceptional charges (exceptional_items is positive for a loss). |
| `ebit.standard` | PBT + finance costs. |
| `debt_service.standard` | Finance costs + scheduled principal repayments over the period. |
| `net_worth.total_equity` | Total equity as reported (share capital + instruments in equity + other equity). |
| `net_worth.capital_plus_other_equity` | Equity share capital + other equity, the literal wording of many Reg 52(4) notes. |
| `net_worth.less_prepaid` | Total equity - prepaid expenses (some NBFCs strip prepaids from net worth). |
| `net_worth.less_prepaid_and_dta` | Total equity - prepaid expenses - deferred tax assets. |
| `tnw.standard` | Total equity - goodwill - other intangible assets. |
| `tnw.excl_deferred_tax_assets` | Tangible net worth that also deducts deferred tax assets. |
| `tnw.incl_ccps_less_dta` | Share capital + compulsorily convertible instruments + other equity |
| `tnw.full_deductions` | As above, also less equity-like investments and first-loss guarantees (FLDG). |
| `gnpa_ratio.stage3` | Gross stage 3 assets ÷ gross advances, as a fraction. |
| `nnpa_ratio.stage3` | Net stage 3 assets ÷ net advances, as a fraction. |
