# Open questions

Things the data doesn't explain yet. Each one says what was tested.

## Muthoot Finance

### 1. The printed cover "1.00/1.25" vs our 1.0785x (30 Sep 2026)

- **Ours:** SEBI's formula on Annexure A: pari-passu assets (column F) 17,26,245.32 ÷ pari-passu
  debt (column F) 16,00,627.74 = **1.0785x** (₹ million). Book and market cover agree because
  almost all pari-passu assets are loans carried at book value (column N).
- **Printed:** "1.00/1.25" in both "Cover on Book Value" and "Pari-Passu Security Cover Ratio".
- **Reading:** footnote (2) of the certificate says the assets earmarked for the pari-passu
  charge are "calculated based on security cover requirement as per respective offer document"
  for this debt and "as per respective loan agreements" for other debt. So "1.00/1.25" looks like
  the *required* covers (1.00x on the public NCDs, 1.25x on other pari-passu debt), not a ratio.
- **Tested and rejected:** assets = 1.00 × covered debt + 1.25 × other debt. On column F book
  values that needs ₹18,56,046.68 million of assets, on column J (after eliminations)
  ₹18,54,943.41 million; the certificate earmarks ₹17,26,245.32 million. Solving for the other
  debt's multiple gives about 1.12x (F) or 1.12x (J), not 1.25x.
- **The trustee's view:** IDBI Trusteeship (Muthoot's debenture trustee) publishes its own
  certificate each quarter. For 30 Jun 2026 it states the cover as "1.1 times (market value) and
  1.1 times (Book value)". Our SEBI-formula cover for that quarter is 1.0788x (book) and
  1.0789x (market), which **ties to the trustee's figures at the precision printed**. So the
  trustee's ratio is the SEBI ratio, and "1.00/1.25" on the issuer's certificate is a statement
  of requirements, not of the cover.
- **Still open:** why the earmarked assets don't equal 1.00x + 1.25x of the two debt classes
  (they imply about 1.12x on the other debt). Possibly some other debt needs less than 1.25x.

### 2. The trustee's copy and the issuer's certificate use different debt figures

For 30 Jun 2026, the statement attached to the trustee's certificate lists pari-passu debt of
Rs 1,41,710.66 crore (NCDs 51,075.18 + other 90,635.49) and marks the other debt "Yes" in
column E. Muthoot's own certificate for the same date lists Rs 14,41,237.44 million (Rs 1,44,123.74
crore; NCDs 52,750.33 + other 91,373.42) and marks the other debt "No". Covers: 1.0972x from the
trustee's copy, 1.0788x from the issuer's. Both round to the trustee's stated 1.1.

Likely explanation (not yet checked): the trustee's copy covers only the NCDs for which IDBI
Trusteeship is trustee, while the issuer's certificate covers all its secured listed NCDs.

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
