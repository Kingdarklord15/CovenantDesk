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
- **Next:** read the loan agreements' cover terms if any are public; check whether some
  "other debt" needs 1.10x and some 1.25x; compare with the 30 Jun 2026 certificate once it reads
  cleanly.

### 2. Quarters that couldn't be read automatically

| Quarter | What happened |
|---|---|
| 31 Dec 2024 | Annexure A is on p.21, upright, but its rules are too faint for line detection. |
| 31 Mar 2025 | The certificate pages have a text layer; the table on p.27 has a 13-column layout (older format). Needs a text-based reader. |
| 30 Jun 2025 | No Annex-VA table found in the website PDF. |
| 30 Sep 2025 | Found (p.22) but OCR quality is poor: 25 arithmetic issues remain, so no figures are reported. |
| 31 Dec 2025, 31 Mar 2026 | The website PDFs contain only the results, not the security cover certificate. The certificate is filed with the exchange separately. |
| 30 Jun 2026 | Found (pp.22-23); 11 rows read, 2 arithmetic issues remain, so no figures are reported. |

A certificate's figures are only reported when every row and column total in it adds up after
OCR. That rule is what keeps OCR errors out of the results.
