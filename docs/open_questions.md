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

### 2. Quarters that couldn't be read automatically

| Quarter | Source used | What happened |
|---|---|---|
| 31 Dec 2024 | results filing | Annexure A is on p.21, upright, but its rules are too faint for line detection. |
| 31 Mar 2025 | results filing | Older 13-column layout (p.27). Needs a separate reader. |
| 30 Jun 2025 | results filing | No Annex-VA table in the website PDF; no standalone filing downloaded yet. |
| 30 Sep 2025 | results filing | Found (p.22) but the scan is poor; column F totals don't confirm. |
| 31 Dec 2025 | NSE filing | Table found (p.5) but no rows read: needs debugging. |
| 31 Mar 2026 | NSE filing | Prints two figures in some cells (e.g. Loans "13,18,047.36 / 3,19,845.58"); no rows read yet. |
| 30 Jun 2026 | NSE filing | **Read and confirmed**; ties to the trustee. |
| 30 Sep 2026 | results filing | **Read and confirmed**; the trustee's certificate isn't published yet. |

A cover figure is only reported when every column it uses (F for book; F, M and N for market)
matches the certificate's printed column totals in both sections after OCR.
