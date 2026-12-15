"""Navi Finserv: test the IM's financial covenants and tie out the Reg 52(4) ratios.

Sources (all public, see data/manifest.csv):

* the information memorandum for ISIN INE342T07627 - the covenants (data/covenants/...json,
  hand-encoded with page and verbatim quote);
* four quarterly results filings (Sep 2025, Dec 2025, Jun 2026, Sep 2026). Each carries the
  Reg 52(4) ratio table; the September ones also carry the balance sheet. Most pages are
  scans, read with Tesseract word positions (ingest.results_table).

A figure printed in more than one filing (this quarter, and as a comparative later) is used
only if the printings agree. Where they don't, we say so and look for the reason.

Writes results/recon_navi.md and .json.

    uv run python scripts/recon_navi.py
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from covenantdesk.covenants import Covenant, Source, check_covenant
from covenantdesk.covenants.load import load_covenant_file
from covenantdesk.covenants.model import Binding, Comparator, CovenantType
from covenantdesk.ingest import results_table as rt
from covenantdesk.metrics import Basis, Period, Unit
from covenantdesk.recon.playbook import explain_break, explain_restatement
from covenantdesk.recon.tieout import TieStatus, tie

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "navi" / "results"
CACHE = ROOT / "data" / "processed" / "ocr"
COVENANTS = ROOT / "data" / "covenants" / "navi_INE342T07627.json"
OUT = ROOT / "results"
ISSUER = "Navi Finserv Limited"
MILLION = Unit.MILLION.value
TEST_DATES = [date(2025, 9, 30), date(2025, 12, 31), date(2026, 3, 31), date(2026, 6, 30),
              date(2026, 9, 30)]  # fmt: skip
STOCK_RATIOS = ("debt_equity", "net_worth", "debt_to_assets", "crar", "gross_stage3_pct",
                "net_stage3_pct")  # fmt: skip
AMOUNT_FIELDS = tuple(rt.BALANCE_SHEET_KEYS)


def read_all() -> tuple[list[rt.Figure], list[rt.Figure], list[str]]:
    ratios: list[rt.Figure] = []
    sheet: list[rt.Figure] = []
    warnings: list[str] = []
    for pdf in sorted(RAW.glob("*.pdf")):
        tables = rt.read_pdf_tables(pdf, date.fromisoformat(pdf.stem), CACHE)
        for t in tables:
            warnings += [f"{pdf.name} p{t.page}: {w}" for w in t.warnings]
        ratios += rt.figures(tables, rt.RATIO_KEYS, pdf.name)
        sheet += [f for f in rt.figures(tables, rt.BALANCE_SHEET_KEYS, pdf.name)
                  if f.kind == "as_at"]  # fmt: skip
    return ratios, sheet, warnings


def build_periods(
    sheet: Mapping[tuple[str, date], rt.Agreed], ratios: Mapping[tuple[str, date], rt.Agreed]
) -> list[Period]:
    periods = []
    for day in sorted({d for _, d in sheet} | set(TEST_DATES)):
        values: dict[str, Decimal] = {}
        for name in AMOUNT_FIELDS:
            a = sheet.get((name, day))
            if a is not None and a.value is not None:
                values[name] = a.value * MILLION
        for key, field in (("crar", "capital_adequacy_ratio"),
                           ("gross_stage3_pct", "gross_stage3_ratio"),
                           ("net_stage3_pct", "net_stage3_ratio")):  # fmt: skip
            a = ratios.get((key, day))
            if a is not None and a.value is not None:
                values[field] = a.value / 100
        periods.append(
            Period(issuer=ISSUER, period_end=day, months=3, basis=Basis.STANDALONE, **values)
        )
    return periods


def _note_covenant(cid: str, expr: str, defs: dict[str, str], quote: str) -> Covenant:
    """A Reg 52(4) ratio written as a covenant, so the playbook can investigate it."""
    return Covenant(
        id=cid,
        isin="INE342T07627",
        type=CovenantType.FINANCIAL_RATIO,
        expression=expr,
        comparator=Comparator.LE,
        threshold=Decimal(999),
        definitions={k: Binding(variant=v) for k, v in defs.items()},
        source=Source(doc="results 2026-09-30.pdf", page=10, quote=quote),
    )


def _one_digit_apart(a: Decimal, b: Decimal) -> bool:
    x, y = f"{a:.2f}", f"{b:.2f}"
    return len(x) == len(y) and sum(c != d for c, d in zip(x, y, strict=True)) == 1


def _latest_printing(figs: list[rt.Figure], key: str) -> dict[date, Decimal]:
    """The value each date was given in the most recent filing that prints it."""
    out: dict[date, tuple[str, Decimal]] = {}
    for f in figs:
        if f.key == key and (f.day not in out or f.source > out[f.day][0]):
            out[f.day] = (f.source, f.value)
    return {d: v for d, (_, v) in out.items()}


STATEMENT = json.loads(
    (ROOT / "data" / "covenants" / "navi_statement_2026-09-30.json").read_text(encoding="utf-8")
)


def compare_statement(covenants: list[Covenant]) -> list[dict[str, Any]]:
    """Which IM covenants the issuer's own statement mentions, and at what limit."""
    raw = json.loads(COVENANTS.read_text(encoding="utf-8"))["covenants"]
    metric_of = {c["id"]: c.get("metric") for c in raw}
    stated = {s["metric"]: s for s in STATEMENT["stated"]}
    rows = []
    for cov in covenants:
        metric = metric_of.get(cov.id)
        im_limit = (
            f"{cov.comparator} {cov.threshold}{'%' if cov.threshold_kind == 'percent' else ''}"
            if cov.threshold is not None and cov.comparator is not None
            else "\u2013"
        )
        s = stated.get(metric or "")
        if s is None and metric == "security_cover":
            note = "reported in the separate security cover certificate, not here"
            stated_limit = None
        elif s is None:
            note = "not covered by the issuer's statement for this ISIN - ask"
            stated_limit = None
        else:
            stated_limit = f"{s['comparator']} {s['threshold']}%"
            same = cov.threshold is not None and Decimal(s["threshold"]) == cov.threshold
            note = "same limit" if same else "**different limit from the IM** - ask which applies"
        rows.append({"covenant": cov.description, "im_limit": im_limit,
                     "stated_limit": stated_limit, "note": note})  # fmt: skip
    return rows


def fmt(v: Decimal | None, places: int = 2) -> str:
    return "-" if v is None else f"{v:,.{places}f}"


def main() -> None:
    ratio_figs, sheet_figs, warnings = read_all()
    ratios = rt.agreement(ratio_figs, ("quarter", "half", "nine", "year"))
    sheet = rt.agreement(sheet_figs, ("as_at",))
    periods = build_periods(sheet, ratios)
    by_day = {p.period_end: p for p in periods}
    meta, covenants = load_covenant_file(COVENANTS)
    md: list[str] = [
        "# Navi Finserv - covenant tests and Reg 52(4) tie-out",
        "",
        f"Covenants: {meta['isin']} information memorandum, p.80-81 ({len(covenants)} "
        "covenants, hand-encoded with quotes). Figures: four results filings, standalone, "
        "₹ million. Generated by `scripts/recon_navi.py`.",
        "",
        "## 1. What the filings give us",
        "",
        "| Date | Balance sheet | Reg 52(4) ratios |",
        "|---|---|---|",
    ]
    coverage: list[dict[str, Any]] = []
    for day in TEST_DATES:
        bs = sorted({s for (k, d), a in sheet.items() if d == day for s in a.sources})
        rat = {k: a for (k, d), a in ratios.items() if d == day and k in STOCK_RATIOS}
        agreed = sum(a.value is not None for a in rat.values())
        confirmed = sum(a.confirmed for a in rat.values())
        conflicts = [k for k, a in rat.items() if a.value is None]
        md.append(
            f"| {day:%d %b %Y} | {', '.join(bs) or 'not published (Q1/Q3)'} | "
            f"{agreed} of {len(rat)} read ({confirmed} confirmed by a second printing)"
            + (f"; conflicting: {', '.join(sorted(conflicts))}" if conflicts else "")
            + " |"
        )
        coverage.append({"date": day.isoformat(), "balance_sheet": bs, "ratios_agreed": agreed,
                         "conflicts": conflicts})  # fmt: skip

    # --- 2. tie-out -----------------------------------------------------------------------
    md += ["", "## 2. Tie-out: recompute the issuer's ratios from its balance sheet", ""]
    checks = [
        ("Debt-equity (note 1, as worded)",
         _note_covenant("reg52-de", "debt / equity",
                        {"debt": "debt.gross", "equity": "net_worth.capital_plus_other_equity"},
                        "Debt-Equity Ratio = Total Debt / (Equity + Other equity)"),
         "debt_equity"),
        ("Total debt to assets (note 3)",
         _note_covenant("reg52-dta", "debt / assets",
                        {"debt": "debt.gross", "assets": "total_assets.reported"},
                        "Total Debt to Asset Ratio = Total Debt / Total Assets"),
         "debt_to_assets"),
    ]  # fmt: skip
    tie_rows: list[dict[str, Any]] = []
    md += ["| Figure | Date | Ours | Issuer | Result |", "|---|---|---|---|---|"]
    for label, cov, key in checks:
        reported = {
            d: a.value
            for (k, d), a in ratios.items()
            if k == key and a.value is not None and d in by_day and by_day[d].debt_securities
        }
        for day, theirs in sorted(reported.items()):
            ours = check_covenant(cov, periods, day).value
            t = tie(label, day, ours, theirs)
            explanation = ""
            if t.status is TieStatus.BREAK:
                causes = explain_break(cov, periods, reported, day)
                explanation = "; ".join(c.description for c in causes) or "unexplained"
            md.append(
                f"| {label} | {day:%b %Y} | {fmt(ours, 4)} | {theirs} | {t.status}"
                + (f" - {explanation}" if explanation else "")
                + " |"
            )
            tie_rows.append({"figure": label, "date": day.isoformat(),
                             "ours": None if ours is None else str(ours), "theirs": str(theirs),
                             "status": str(t.status), "explanation": explanation})  # fmt: skip

    # Net worth: printed twice for some dates, under two definitions.
    md += ["", "### Net worth printed under two definitions", ""]
    restatements: list[dict[str, Any]] = []
    for (key, day), a in sorted(ratios.items(), key=lambda kv: kv[0][1]):
        if key != "net_worth" or len(set(a.values)) < 2 or day not in by_day:
            continue
        lo, hi = min(a.values), max(a.values)
        p = by_day[day]
        in_millions: Period = p.model_copy(
            update={f: (getattr(p, f) / MILLION if getattr(p, f) is not None else None)
                    for f in Period.line_items() if f not in Period.RATIO_FIELDS}
        )  # fmt: skip
        why = explain_restatement(lo, hi, in_millions)
        if not why and _one_digit_apart(lo, hi):
            why = ["one digit apart - an OCR misread, left unresolved (cannot test)"]
        md.append(
            f"- {day:%d %b %Y}: printed as {fmt(lo)} and {fmt(hi)} (₹m) in "
            f"{', '.join(a.sources)}. Gap {fmt(hi - lo)} = "
            + (", ".join(why) if why else "no single line item")
            + "."
        )
        restatements.append({"date": day.isoformat(), "values": [str(v) for v in a.values],
                             "sources": list(a.sources), "explained_by": why})  # fmt: skip
    latest = _latest_printing(ratio_figs, "net_worth")
    for day in TEST_DATES:
        reported_nw = latest.get(day)
        known = by_day.get(day)
        if reported_nw is not None and known and known.total_equity is not None:
            equity = known.total_equity / MILLION
            md.append(
                f"- {day:%d %b %Y}: total equity {fmt(equity)} less reported net worth "
                f"{fmt(reported_nw)} (latest printing) leaves {fmt(equity - reported_nw)} - the "
                "prepaid expenses the note deducts (not shown separately, so not verifiable)."
            )

    # --- 3. covenant tests ----------------------------------------------------------------
    md += ["", "## 3. Covenant tests (IM p.80-81)", "",
           "| Covenant | " + " | ".join(f"{d:%b %Y}" for d in TEST_DATES) + " |",
           "|---|" + "---|" * len(TEST_DATES)]  # fmt: skip
    tests: list[dict[str, Any]] = []
    for cov in covenants:
        cells = []
        for day in TEST_DATES:
            r = check_covenant(cov, periods, day)
            if r.value is not None and cov.threshold_kind == "percent":
                shown = f"{r.value * 100:.2f}%"
            elif r.value is not None and cov.threshold_kind == "amount":
                shown = f"₹{r.value / Unit.CRORE.value:,.0f} cr"
            elif r.value is not None:
                shown = f"{r.value:.2f}x"
            else:
                shown = ""
            label = {"pass": "pass", "potential_breach": "**potential breach - requires trustee "
                     "review**"}.get(str(r.status), str(r.status).replace("_", " "))  # fmt: skip
            cells.append(f"{label} {shown}".strip())
            tests.append({"covenant": cov.id, "date": day.isoformat(), "status": str(r.status),
                          "value": None if r.value is None else str(r.value),
                          "headroom": None if r.headroom is None else str(r.headroom),
                          "assumptions": r.assumptions, "note": r.note})  # fmt: skip
        md.append(f"| {cov.description} | " + " | ".join(cells) + " |")
    md += [
        "",
        "Notes:",
        "- Debt / TNW uses the IM's own definition of tangible net worth, which deducts "
        "equity-like investments and FLDG on the managed portfolio. Neither is on the face of "
        "the results, so the test says *cannot test* instead of guessing. A proxy that leaves "
        "them out is in section 4.",
        "- Gross and net NPA use the issuer's reported stage 3 ratios (assumed equivalent).",
        "- ALM, borrower concentration and security cover are not in results filings; they "
        "need the trustee's quarterly compliance certificate.",
    ]

    # --- 4. proxy -------------------------------------------------------------------------
    proxy = next(c for c in covenants if c.id == "navi-debt-tnw")
    proxy = proxy.model_copy(
        update={
            "definitions": {
                **proxy.definitions,
                "tnw": Binding(variant="tnw.incl_ccps_less_dta", assumed=True),
            }
        }
    )
    md += ["", "## 4. Debt / TNW proxy (before equity investments and FLDG)", "",
           "| Date | Debt / TNW | Headroom to 4x |", "|---|---|---|"]  # fmt: skip
    proxy_rows: list[dict[str, Any]] = []
    for day in TEST_DATES:
        r = check_covenant(proxy, periods, day)
        if r.value is not None and r.headroom is not None:
            md.append(f"| {day:%b %Y} | {r.value:.2f}x | {r.headroom:.0%} |")
            proxy_rows.append({"covenant": "navi-debt-tnw (proxy)", "date": day.isoformat(),
                               "status": str(r.status), "value": str(r.value),
                               "headroom": str(r.headroom), "assumptions": r.assumptions,
                               "note": "TNW before equity investments and FLDG"})  # fmt: skip
    md += ["", "The proxy overstates TNW, so it understates the ratio: true headroom is "
           "smaller by however much equity investments and FLDG are."]  # fmt: skip
    if warnings:
        md += ["", "OCR header warnings:", *[f"- {w}" for w in warnings]]

    statement_rows = compare_statement(covenants)
    md += ["", "## 5. The issuer's own compliance statement vs the IM", "",
           f"Navi's statement of covenant compliance for {STATEMENT['as_of']} "
           f"(results p.{STATEMENT['page']}) lists these covenants for {STATEMENT['isin']} "
           f"and says \"{STATEMENT['status']}\":", "",
           "| IM covenant | IM limit | In the issuer's statement | Note |", "|---|---|---|---|"]  # fmt: skip
    for st in statement_rows:
        md.append(f"| {st['covenant']} | {st['im_limit']} | {st['stated_limit'] or 'not listed'} | "
                  f"{st['note']} |")  # fmt: skip
    md += ["", "Caveat: our copy of the IM is the key information document dated 31 July 2025 "
           "with counsel's comments; the executed terms could differ. That is the question to "
           "ask, not a conclusion.",
           "", f"Tangible net worth as the issuer defines it there: {STATEMENT['definitions']['tangible_net_worth']}. "
           "The last two deductions (right-of-use assets, loss default guarantees) are not on "
           "the face of the results, so debt/TNW stays untestable from public filings."]  # fmt: skip
    OUT.mkdir(exist_ok=True)
    (OUT / "recon_navi.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (OUT / "recon_navi.json").write_text(json.dumps({
        "coverage": coverage, "tieout": tie_rows, "restatements": restatements,
        "tests": tests, "proxy": proxy_rows, "statement": statement_rows}, indent=1) + "\n", encoding="utf-8")  # fmt: skip
    print("\n".join(md))


if __name__ == "__main__":
    main()
