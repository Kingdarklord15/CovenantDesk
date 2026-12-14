# M3b: covenant extraction, and a second issuer with ratio covenants

## Navi Finserv (issuer #2)

Muthoot's public NCDs have one numeric covenant (security cover), so a second issuer was
needed to exercise ratio tests. Navi Finserv's IM for INE342T07627 lists nine financial
covenants (p.80-81): CRAR 20% with Tier I 18%, GNPA 5%, NNPA 3%, debt/TNW 4x, ALM, minimum
net worth ₹2,800 crore, two borrower-concentration limits, GNPA/net worth 12%, and a 1.10x
security cover. They are hand-encoded in `data/covenants/navi_INE342T07627.json` with page and
verbatim quote; a test checks every quote against the PDF.

Figures come from four results filings, mostly scans. `ingest/results_table.py` reads them from
Tesseract word positions rather than ruled grids (merged "Not Applicable" cells break grid
detection). Column dates come from the SEBI layout (quarter, previous quarter, same quarter
last year, year-to-date, last full year), so a misread header date can't put a number in the
wrong period; a disagreement between the read date and the layout is logged.

A figure printed in two filings (this quarter, and as a comparative later) is used only when
the printings agree. That rule found the two real findings:

- **Debt-equity follows total equity, not the note.** Note 1 says Total Debt / (Equity + Other
  equity), which leaves out ₹500m of CCPS ("instruments entirely equity in nature"). The printed
  2.99 and 3.19 only reproduce with total equity. The playbook found this without being told.
- **Net worth was restated.** Sep 2025 net worth is 30,427.32 in its own filing and 31,298.76
  in the Sep 2026 comparative. The gap is exactly Sep 2025's deferred tax assets (871.44): the
  definition stopped deducting DTA.

Debt/TNW can't be tested from public data: the IM's TNW deducts equity-like investments and FLDG
on the managed portfolio, which results don't show. The engine says *cannot test* and reports a
proxy separately, labelled as such.

## Extraction

`extract/retrieve.py` ranks pages with BM25 over a fixed covenant vocabulary (top 6).
`extract/regex_baseline.py` is the rules baseline. `extract/llm_extract.py` sends retrieved
pages, in ~1,600-character windows, to an LLM that must return JSON with a verbatim quote per
covenant. Code then:

1. drops any item whose quote isn't on the page (small typos repaired to the page's own text);
2. drops any item whose threshold isn't written in its quote;
3. reads comparator, threshold and unit from the verified quote by rule - the model picks the
   clause and the metric, code reads the numbers.

Muthoot's 1,071-page shelf prospectus is the hard negative: it has no covenants of its own but
dozens of quoted RBI thresholds. Results: [results/extraction.md](../../results/extraction.md).

## Interview questions

**1. Why not let the LLM return the threshold?**
A 3B model got the comparator backwards on "shall not exceed" and dropped thresholds. Once the
quote is verified, reading "5%" out of it is a solved problem for a rule. The model's job is the
part rules are bad at: telling a covenant from a regulator's requirement.

**2. Why is precision more important than recall here?**
A missed covenant shows up when the gold set is reviewed; a false one gets tested every quarter
and produces false alarms. And every extracted covenant goes to a person before it is tested.

**3. Your LLM recall is 64%. Is that a problem?**
For an assistant that drafts the covenant file for review, it's the floor, not the goal. The
misses (Tier I in the same sentence as CRAR, concentration limits) are visible in the eval, and
a larger model or one call per clause would be the next things to try.

**4. Why read results by word positions instead of a table extractor?**
The scans have merged cells and boxes that don't line up. Numbers are right-aligned under date
headers, which is all you need, and the SEBI column order supplies the dates when OCR mangles
them.
