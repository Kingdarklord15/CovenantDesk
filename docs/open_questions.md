# Open questions

Things the data doesn't explain yet. Each one says what was tested.

## Muthoot Finance

### 1. The printed cover "1.00/1.25" vs our 1.0785x (30 Sep 2026) - half resolved

- **Ours:** SEBI's formula on Annexure A: pari-passu assets (column F) 17,26,245.32 ÷ pari-passu
  debt (column F) 16,00,627.74 = **1.0785x** (₹ million).
- **Printed:** "1.00/1.25" in both "Cover on Book Value" and "Pari-Passu Security Cover Ratio".
- **Resolved - the 1.00:** the Tranche III prospectus (21 Dec 2023, p.22 and p.27) requires
  security "to the extent of 100% of the amount outstanding in respect of Secured NCDs,
  including interest thereon", on book value. So 1.00 is the public NCDs' required cover, and
  the covenant is now encoded with that quote (`data/covenants/muthoot_INE414G07000.json`).
  The trustee's own stated cover (1.1x for Jun 2026) ties to our SEBI-formula figure, so the
  "1.00/1.25" on the certificate is a statement of requirements, not of the cover.
- **Still open - the 1.25:** the other pari-passu debt's terms are in loan agreements, which
  aren't public. Earmarked assets imply about 1.12x on that debt, not 1.25x. Either some
  lenders need less, or the earmarking is short; only the trustee can see which.

### 2. The trustee's copy and the issuer's certificate use different debt figures - explained

For 30 Jun 2026 the two copies have the **same total liabilities** (column J: ₹1,53,324.83
crore vs ₹1,53,326.82 crore) but the trustee's copy puts **₹2,413.08 crore less** in the
pari-passu debt column F (NCDs 1,675.15 less, other debt 737.93 less).

The new row check in `scripts/recon_muthoot.py` finds where it went: in the trustee's copy,
the liabilities line "Others" has a column-J total that **exceeds its own parts by
₹2,409.51 crore**. No other quarter of the trustee's copy has a row that fails to add up. So
in that one quarter about ₹2,410 crore of debt was taken out of the pari-passu columns and
left only in the total of "Others".

Why it matters: the covenant is 100% of the NCDs **including interest**. With the full debt
(the issuer's certificate, which adds up) cover is **1.0788x**; with the trustee's copy it is
1.0972x. Both round to the trustee's stated 1.1, so nothing is in breach. But the margin over
the 1.00x requirement is 7.9%, not 9.7%, and the trustee's copy for that quarter shouldn't
be relied on line by line. The earlier guess (the trustee's copy covers only IDBI's NCDs)
doesn't fit: total liabilities are identical.

A smaller gap (₹1,678.81 crore) appears for Sep 2025, but the issuer's scan for that quarter
didn't confirm against its own totals, so it isn't evidence.

### 3. Coverage of the tie-out

See `results/recon_muthoot.md`. All 8 quarters with a trustee figure (Sep 2024 - Jun 2026) tie to
it: 6 fully confirmed from the trustee's digital copy, 2 (Mar 2025, Mar 2026) on section totals
only, because their plain-text layout couldn't be read line by line. Sep 2026 has no trustee
certificate yet.

The issuer's own scanned certificates are confirmed for Jun 2026 and Sep 2026 only:

| Quarter | Issuer certificate: what happened |
|---|---|
| 31 Dec 2024 | Annexure A's rules are too faint for line detection. |
| 31 Mar 2025 | Older 13-column layout. |
| 30 Jun 2025 | No Annex-VA table in the website PDF. |
| 30 Sep 2025 | Poor scan; column F totals don't confirm. |
| 31 Dec 2025 | Table found (NSE filing p.5) but no rows read. |
| 31 Mar 2026 | Some cells hold two figures ("13,18,047.36 / 3,19,845.58"); no rows read. |

## Navi Finserv (issuer #2)

- **Debt-equity note vs the number.** Navi's note 1 defines debt-equity as Total Debt /
  (Equity + Other equity). From Mar 2026 the balance sheet also carries ₹500m of
  "instruments entirely equity in nature" (CCPS). The printed ratio (2.99, 3.19) only
  reproduces if they are included, so the figure follows total equity, not the note's
  wording. Harmless here, but a trustee would ask for the note to be corrected.
- **Net worth restated.** The Sep 2025 filing printed net worth 30,427.32 (₹m); the Sep 2026
  filing prints the same date as 31,298.76. The gap, 871.44, is exactly Sep 2025's deferred
  tax assets: the note stopped deducting DTA (old note: "- Deferred Tax Asset"; new note
  doesn't). Covenant testing must use one definition consistently.
- **Debt / TNW can't be tested from public filings.** The IM's TNW deducts equity-like
  investments and FLDG on the managed portfolio, which the results don't show. We report
  *cannot test* and a proxy (3.28x at Sep 2026, 18% headroom) that overstates TNW.
- **Q1/Q3 have no balance sheet.** Only ratios are published for June and December, so
  amounts can't be recomputed for those quarters.
- **Dec 2025 scan.** Two OCR readings of the same figure disagree by one digit (net worth
  33,048.07 vs 33,648.07) and we leave it unresolved rather than pick one.
