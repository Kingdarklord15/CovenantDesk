# M0 — Domain notes

Reference used throughout: **SEBI Master Circular for Debenture Trustees, 28 September 2026**
(HO/17/11/12(2)2026-DDHS-POD1/I/22420/2026). It replaces the 13 August 2025 master circular.
Page numbers below are the circular's printed page numbers.

## The setup in one paragraph

A company raises money by issuing listed non-convertible debentures (NCDs). Bondholders are
many and scattered, so a SEBI-registered **debenture trustee (DT)** acts for them. The terms of
the bond (offer document + debenture trust deed) contain **covenants**: promises the issuer
keeps for the life of the bond, e.g. "Debt / Tangible Net Worth will not exceed 4x", or
"security cover will stay at or above 1.25x". Every quarter the DT has to check those promises.

## What the issuer sends (Chapter V, Chapter VI)

- **Security cover certificate** in the Annex-VA format, prepared quarterly. The statutory
  auditor certifies the **book values** of the assets; the issuer also gives **market values**
  with a reference date (p.56).
- If market value can't be found for an asset in a quarter (e.g. loans/receivables), the issuer
  may use carrying/book value but has to justify it (p.56).
- If the security is only the issuer's own assets, the certificate is on a **standalone** basis.
  If group/third-party assets are involved, two tables are needed: standalone and a
  consolidated net summary (p.57).
- Assets not yet paid for can't count towards security cover (p.57).
- **Covenant compliance status**: quarterly, for financial covenants, certified by the
  statutory auditor (p.68).

## What the trustee does

- Certifies the **market value** of the assets each quarter and submits the security cover
  certificate (p.58).
- If the computed cover falls versus the previous quarter, **records the reason** for the
  variation (p.58–59). This is the "explain the break" step.
- Submits the security cover certificate to the exchange **within 75 days of quarter end,
  90 days for the last quarter** (p.66).
- Keeps a **category-wise list of covenants** for each issue, with how often each is tested
  (continuous / quarterly / half-yearly / annual) (p.69).
- Monitors breaches independently, including from public filings and news (p.69).
- Publishes a **quarterly status report of covenants breached** in the previous quarter and
  the action taken (p.69). These public reports are the ground truth for breach labels.

## Annex-VA certificate (the "servicer report" of this project)

Columns A–O. The ones that matter for recomputation:

| Column | Meaning |
|---|---|
| A | Particulars (asset / liability line) |
| B | Description of the asset |
| C | Exclusive charge — debt for which this certificate is issued (book value) |
| D | Exclusive charge — other secured debt |
| E | Pari-passu — debt for which this certificate is issued |
| F | Pari-passu — assets shared by pari-passu debt holders |
| G | Other assets with a pari-passu charge (excluding F) |
| H | Assets not offered as security |
| I | Elimination of debt counted more than once (negative) |
| J | Total (C to H) |
| K | Market value, exclusive-charge assets |
| L | Book value, exclusive-charge assets where market value isn't available (e.g. bank balance, DSRA) |
| M | Market value, pari-passu assets |
| N | Book value, pari-passu assets where market value isn't available |
| O | Total value = K + L + M + N |

Rows run through the balance sheet: PP&E, CWIP, right-of-use assets, goodwill, intangibles,
investments, loans, inventories, receivables, cash, bank balances, others — then liabilities.
An extra column for "debt not backed by any assets offered as security" covers unsecured and
subordinated debt (p.58).

Exclusive and pari-passu security cover ratios have standard formulas in Chapter V §3 (p.59).
In the PDF they are images, so the text layer is empty: **copy them by hand from the printed
page before M4.**

## Covenant categories (Annex-VIA guidance list, p.71–72)

1. **Accounts / funds / reserves** — DSRA, interest service reserve, DRR, recovery expense fund
2. **Financial** — DSCR, interest cover, Net Debt/EBITDA, Gross Debt/EBITDA, debt cap,
   Debt/Equity, Debt/Tangible Net Worth, GNPA, NNPA, PAR 90 and write-offs, Tangible Net Worth,
   Debt to Value, CAR / Tier I CAR, current ratio, dividend/PAT, liquidity, ALM mismatch,
   timely payment of interest and principal
3. **Affirmative** — security cover as per terms, title of security
4. **Affirmative or restrictive** — credit rating / downgrade triggers
5. **Negative** — end use, change in business, and others

v1 of the engine auto-tests category 2 (financial) and security cover, and lists the rest.

## Things that will cause breaks (my working list)

- Units: lakh vs crore vs million across filings
- Standalone vs consolidated basis
- Debt definition: with or without lease liabilities, with or without interest accrued
- EBITDA definition: with or without other income; quarterly vs trailing 12 months vs annualised
- Tangible net worth: whether deferred tax assets / intangibles are deducted
- Same asset counted under exclusive and pari-passu charge (column I exists for this)
- Market value vs book value used for loans/receivables

## Glossary

- **NCD** — non-convertible debenture, a bond that can't be converted to equity
- **DT** — debenture trustee
- **Security cover** — value of assets charged ÷ debt they secure
- **Exclusive charge** — asset secures only this lender
- **Pari-passu charge** — asset shared equally between several lenders
- **DSRA** — debt service reserve account
- **TNW** — tangible net worth
- **GNPA / NNPA** — gross / net non-performing assets (for lenders)
- **CAR** — capital adequacy ratio
- **LODR** — SEBI Listing Obligations and Disclosure Requirements Regulations, 2015
  (Reg 52: results of debt-listed entities; Reg 54: security cover disclosure)
- **UDIN** — unique document ID that certificates from auditors carry

## Interview questions

**1. Why does a bond need a trustee at all?**
Bondholders are many and small; none of them can monitor the issuer or enforce security alone.
The trustee holds the security on their behalf, monitors the covenants and acts if they're broken.

**2. What is security cover and why can two people compute it differently?**
Value of charged assets divided by the debt they secure. Differences come from book vs market
value, which assets are included (exclusive vs shared), assets counted twice across charges,
and whether unpaid-for assets are wrongly included.

**3. Why does standalone vs consolidated matter?**
Covenants name the basis. A group's consolidated debt can be much higher than the parent's
standalone debt, so the same covenant can pass on one basis and fail on the other.

**4. Where would you get ground truth for breaches?**
Trustees must publish a quarterly status report of covenants breached and the action taken.
Those public reports, plus exchange announcements, give labelled breach events.

**5. What's the hardest part of automating this?**
Definitions. "EBITDA" or "debt" in a bond document often has its own definition, and the
financial results don't use it. Most breaks will come from definition mismatches, not
arithmetic, so the system has to make every assumed definition visible.
