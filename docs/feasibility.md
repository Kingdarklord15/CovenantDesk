# Feasibility (M0)

Status: **partial go**. The workflow is well defined by SEBI and the inputs are public, but most
of them can't be downloaded automatically from this environment. Plan: download a small set by
hand, build and test everything against that, then grow the set.

## What each step needs

| Input | Where it's published | Automated access (checked 14 Dec 2026) |
|---|---|---|
| Offer document (IM / KID / term sheet) with covenants | BSE / NSE debt segment, issuer website | BSE site loads; BSE data API refuses scripted requests (403). NSE unreachable from here. **Manual download.** |
| Quarterly results (XBRL) | BSE / NSE corporate filings | Same as above. **Manual download.** |
| Security cover certificate (Annex-VA) | Filed with the exchange alongside results (Reg 54) | **Manual download.** |
| Covenant compliance status | Given to the DT; sometimes filed with the exchange | Check per issuer |
| Breach ground truth | DT quarterly "covenants breached" status reports on DT websites | Axis Trustee, Beacon, Vistra ITCL sites reachable; Catalyst and IDBI Trusteeship not reachable from here |
| Rules | SEBI DT Master Circular (28 Sep 2026) | Downloaded and read |

I'm not going to work around blocked endpoints. Files are downloaded by hand into `data/raw/`
(git-ignored) and registered in a manifest with source URL, filing date and SHA-256.

## Candidate issuers

Chosen because they issue a lot of listed, secured NCDs and their bonds carry financial
covenants. **Nothing in this table is verified yet**: each row gets ticked once the files are
actually in `data/raw/`.

| # | Issuer | Type | Offer doc | ≥8 quarters results | Security cover certs | Notes |
|---|---|---|---|---|---|---|
| 1 | Shriram Finance | NBFC | ☐ | ☐ | ☐ | large NCD programme |
| 2 | Muthoot Finance | NBFC (gold loans) | ☑ | ☑ | ☑ | downloaded 14 Dec 2026; see below |
| 3 | Tata Capital | NBFC | ☐ | ☐ | ☐ | |
| 4 | L&T Finance | NBFC | ☐ | ☐ | ☐ | |
| 5 | Cholamandalam Investment | NBFC | ☐ | ☐ | ☐ | |
| 6 | IIFL Finance | NBFC | ☐ | ☐ | ☐ | |
| 7 | Piramal Finance | NBFC/HFC | ☐ | ☐ | ☐ | |
| 8 | Mahindra & Mahindra Financial | NBFC | ☐ | ☐ | ☐ | |
| 9 | Manappuram Finance | NBFC (gold loans) | ☐ | ☐ | ☐ | |
| 10 | Edelweiss group NBFC | NBFC | ☐ | ☐ | ☐ | |

Infrastructure / real-estate / manufacturing issuers get added after the first pass, plus at
least three issuers that appear in a DT's published breach report.

## First manual download (what to fetch)

Start with **3 issuers** from the table, not 10. For each:

1. The offer document (IM or KID) of one secured NCD series → `data/raw/<issuer>/offer/`
2. Quarterly results for the last 8 quarters, XBRL if available, else PDF → `data/raw/<issuer>/results/`
3. Security cover certificates for the same quarters → `data/raw/<issuer>/certificates/`

Plus the most recent quarterly "covenants breached" status report from Axis Trustee, Beacon
and Vistra ITCL → `data/raw/trustee_reports/`.

## Muthoot Finance (first issuer, downloaded)

- **Results:** 8 quarters, Dec 2024 to Sep 2026, from the company's own site. Each filing includes
  the auditors' certificate on security cover and covenant compliance (Reg 56(1)(d)) and
  Annexure A, the Annex-VA table, in ₹ million.
- **Scans:** Mar 2025, Sep 2025, Jun 2026 and Sep 2026 have a text layer; Dec 2024, Dec 2025 and
  Mar 2026 are scans and Jun 2025 is partly scanned. Annexure A itself is a sideways scan even
  in the text filings, so certificate parsing needs rotation + OCR.
- **Offer document:** SEBI-filed draft shelf prospectus of 19 Mar 2024 (shelf limit ₹53,000
  million). The final shelf prospectus of 28 Mar 2023 downloads but is damaged.
- **Covenants:** the public NCDs carry one quantitative covenant: security cover of 100% of
  principal and interest, by a pari-passu floating charge on current assets, book debts, loans
  and receivables (including gold loan receivables). No Debt/TNW, GNPA or CAR covenants.
  So Muthoot exercises the security-cover path end to end; ratio covenants need a second issuer
  whose (usually privately placed) NCDs carry financial covenants.

Every downloaded file is listed with its source URL and SHA-256 in `data/manifest.csv`.

## Risks

- **Debenture trust deeds aren't generally public.** Covenants come from the offer document;
  where it refers to the trust deed for a definition, the definition is marked `assumed`.
- **Scanned certificates.** Some certificates are image PDFs; OCR fallback in M4.
- **Formula images.** The security cover formulas in Chapter V §3 of the circular are images,
  so they have to be copied by hand.
- **Small sample.** Results from 3–10 issuers say how the method behaves, not how it does
  across the market. The README will say so.

## Decision

Go ahead with the parts that don't need real filings (metric library, covenant rule language,
evaluator, error-injection environment), and wire in real data as it is downloaded.
