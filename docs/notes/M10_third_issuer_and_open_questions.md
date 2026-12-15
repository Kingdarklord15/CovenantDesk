# M10: a third issuer, the open questions, and a public snapshot

## UGRO Capital

A new issue: INE583D07687, allotted 30 Sep 2026, first covenant test 31 Dec 2026. That makes
it a different kind of case from the other two. Nothing is due, so the engine reports *not
due*, and separately tests every covenant pro forma on the last four quarters: what a trustee
taking on the mandate would want to know before the first test.

The table reader needed four changes for UGRO's filings, all general:

- dates written month first ("June 30, 2026") and misspelt ("Mrach 31, 2026");
- footnote marks next to labels ("Net worth 4") read as figures - dropped when the rest of the
  row has decimals;
- a header whose dates OCR can't read but whose "Reviewed / Audited" row has one word per
  column - columns then come from that row and the standard SEBI layout;
- a guard: if a row has more figures than the header has columns, a heading was missed and
  every number would land one column off, so the table is skipped. Other filings print the
  same figures, so nothing is lost.

The finding is a basis gap: the covenants are consolidated and NPAs are a share of AUM, while
the filings give standalone ratios as a share of loans.

## Muthoot: the trustee's debt figure

For Jun 2026 the trustee's copy of the Annex-VA statement and the issuer's own certificate have
the same total liabilities but different pari-passu debt (₹2,413 crore apart). A row check -
each line's columns C-I must add up to its column J - finds the one line in the trustee's copy
that doesn't (by ₹2,409.51 crore). The covenant, now quoted from the tranche prospectus, is 100%
of the NCDs *including interest*, so the issuer's figure is the right base: 1.0788x, not
1.0972x.

## Navi: the issuer's own compliance statement

Navi files a quarterly statement of covenant compliance. For INE342T07627 it lists three
covenants, one with a looser limit than our copy of the IM (net NPA < 4% vs 3%), and says
"Complied". It's encoded with quotes and compared covenant by covenant.

## Public snapshot

`scripts/build_site.py` renders every page of the app through FastAPI's test client into flat
HTML (with report packs) and the result is pushed to the `gh-pages` branch.

## Interview questions

**1. Why test covenants that aren't due yet?**
A trustee takes on the mandate at allotment. Knowing on day one that the tightest covenant
can't be tested from public data, and which number to ask for, is worth more than learning it
at the first test.

**2. Why skip a table instead of fixing the columns?**
A missing heading shifts every number by one column, and the result still looks plausible.
Skipping is safe because the same figures appear in other filings; guessing isn't.

**3. The trustee's copy was wrong and the issuer's right. Isn't that backwards?**
Neither is trusted by default. The row check is arithmetic on the document itself, and the
covenant's wording decides which debt base applies. Here both say the issuer's figure.
