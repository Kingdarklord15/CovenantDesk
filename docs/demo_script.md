# Two-minute demo script

For a screen recording of the live snapshot (https://kingdarklord15.github.io/CovenantDesk/)
or the local app (`uv run uvicorn covenantdesk.app.main:app`).

**0:00 - The problem (Watchlist).** "Every quarter a debenture trustee has to check each
issuer's covenants: read them from the offer document, rebuild the ratios from the results,
compare with what the issuer certified, chase every difference, and sign off. This does that
on real public filings for three Indian NBFCs." Point at the tiers: red means a breach *or a
covenant that can't be tested*; amber is thin headroom or a gap.

**0:20 - Covenants read (Navi, step 1).** "Each covenant quotes its source page. A test
re-reads the PDF and fails if the quote isn't there." Scroll to the comparison with Navi's own
compliance statement: "The issuer says net NPA under 4%; the document says 3%."

**0:40 - Tie-out (step 2).** "Recomputed from the balance sheet, next to the ratio Navi
printed. Two quarters break when we use the formula in Navi's own footnote."

**0:55 - Break investigation (step 4).** "The playbook tries every definition and finds the
printed ratio includes ₹500 million of preference shares the footnote leaves out. The same
break went to a local LLM: one-shot it named the right kind of cause with the wrong mechanism,
unchecked. With tools and a verifier it tested two wrong variants and said it couldn't explain
it - never confidently wrong."

**1:15 - Muthoot tie-out.** "The trustee's own copy for June has a line that doesn't add up -
₹2,409 crore out of the debt columns. With the full debt, cover is 1.079x, not 1.097x."

**1:30 - Sign-off and audit (steps 5-6).** "The LangGraph run stops and waits. Approving
red items needs a note. Every step is in a hash-chained log; editing any line breaks every hash
after it." Open the PDF pack.

**1:45 - AI reliability.** Open covenant extraction: "Precision 1.00 with verified quotes, zero
false covenants on a 1,071-page prospectus where regex finds 30." Close: "Models read; code
computes; a person decides."
