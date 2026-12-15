"""Tie out Muthoot Finance's security cover, quarter by quarter, against its debenture trustee.

Two sources of the Annex-VA statement are read for each quarter:

* the issuer's own certificate (Annexure A in the results filing, or the separate NSE filing),
  usually a sideways scan read by OCR, in Rs million;
* the copy attached to IDBI Trusteeship's certificate, a digital table, in Rs crore.

Our cover is SEBI's formula (DT Master Circular, Chapter V section 3) recomputed from each
source. It is tied to the cover the trustee states in its certificate, at the precision the
trustee printed.

A recomputed cover is reported only with a confirmation level:

* full - every column the figure uses matches its printed column totals in both sections;
* totals only - the line items couldn't all be read, but the section totals could, and the
  liabilities' covered + other pari-passu debt add up to their printed total.

Writes results/recon_muthoot.md and .json.

    uv run python scripts/recon_muthoot.py
"""

from __future__ import annotations

import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from covenantdesk.certificate import (
    ArithmeticIssue,
    Certificate,
    Charge,
    Col,
    RowKind,
    Section,
    ValueBasis,
    arithmetic_issues,
    cover,
)
from covenantdesk.ingest import trustee_certificate, trustee_statement
from covenantdesk.ingest.annex_va_ocr import parse_pdf as parse_issuer_pdf
from covenantdesk.metrics import Unit
from covenantdesk.recon.tieout import tie

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "muthoot"
CACHE = ROOT / "data" / "processed" / "ocr"
RESULTS = ROOT / "results"
ISIN = "INE414G07000"
PP, BOOK, MARKET = Charge.PARI_PASSU, ValueBasis.BOOK, ValueBasis.MARKET
CRORE_ROUNDING = Decimal("0.01")  # the trustee's copy is in crore, rounded to two decimals


def column_confirmed(
    cert: Certificate, issues: list[ArithmeticIssue], cols: tuple[Col, ...]
) -> bool:
    for section in Section:
        if not cert.rows_in(section, RowKind.TOTAL):
            return False
    bad = {i.check for i in issues if i.row == "Total"}
    return not any(f"column {c} total" in bad for c in cols)


def totals_only_cover(cert: Certificate, rounding: Decimal) -> Decimal | None:
    """Assets' column F total over liabilities' column F total, if the liabilities confirm."""
    asset_total = cert.rows_in(Section.ASSET, RowKind.TOTAL)
    debt_total = cert.rows_in(Section.LIABILITY, RowKind.TOTAL)
    debts = cert.rows_in(Section.LIABILITY, RowKind.COVERED_DEBT, RowKind.PARI_PASSU_OTHER_DEBT)
    if not asset_total or not debt_total or len(debts) < 2:
        return None
    a, d = asset_total[0].get(Col.F), debt_total[0].get(Col.F)
    parts = sum((r.get(Col.F) for r in debts), Decimal(0))
    if d <= 0 or abs(parts - d) > rounding * len(debts):
        return None
    return a / d


def recompute(cert: Certificate, rounding: Decimal) -> dict[str, Any]:
    issues = arithmetic_issues(cert, rounding)
    lines = [r for r in cert.rows if r.kind is not RowKind.TOTAL]
    out: dict[str, Any] = {"rows": len(cert.rows), "level": None, "book": None, "market": None}
    if lines and column_confirmed(cert, issues, (Col.F,)):
        out["level"] = "full"
        out["book"] = cover(cert, PP, BOOK)
        if column_confirmed(cert, issues, (Col.F, Col.M, Col.N)):
            out["market"] = cover(cert, PP, MARKET)
    elif (t := totals_only_cover(cert, rounding)) is not None:
        out["level"] = "totals only"
        out["book"] = t
    return out


SUM_PARTS = (Col.C, Col.D, Col.F, Col.G, Col.H_DEBT, Col.H, Col.I)


def rows_not_adding(cert: Certificate, tolerance: Decimal = Decimal("0.1")) -> list[str]:
    """Liability lines whose columns C-I don't add up to their own total, column J."""
    out = []
    for r in cert.rows:
        if r.section is not Section.LIABILITY or r.kind is RowKind.TOTAL or Col.J not in r.values:
            continue
        parts = sum((r.values.get(c, Decimal(0)) for c in SUM_PARTS), Decimal(0))
        if abs(parts - r.values[Col.J]) > tolerance:
            out.append(f"{r.label}: J exceeds its parts by {r.values[Col.J] - parts:,.2f}")
    return out


def pari_passu_debt(cert: Certificate) -> Decimal | None:
    total = next(
        (r for r in cert.rows if r.section is Section.LIABILITY and r.kind is RowKind.TOTAL),
        None,
    )
    return None if total is None else total.values.get(Col.F)


def q(x: Decimal | None) -> str | None:
    return None if x is None else str(x.quantize(Decimal("0.0001")))


def main() -> int:
    quarters = sorted(
        {date.fromisoformat(p.stem) for p in (RAW / "results").glob("*.pdf")}
        | {date.fromisoformat(p.stem) for p in (RAW / "trustee").glob("*.pdf")}
    )
    rows: list[dict[str, Any]] = []
    for period in quarters:
        row: dict[str, Any] = {"period_end": str(period)}

        tpdf = RAW / "trustee" / f"{period}.pdf"
        stated = trustee_certificate.parse_pdf(tpdf) if tpdf.exists() else None
        row["trustee_stated_book"] = str(stated.book) if stated and stated.book else None
        row["trustee_stated_market"] = str(stated.market) if stated and stated.market else None
        if tpdf.exists():
            try:
                st = trustee_statement.parse_pdf(
                    tpdf, issuer="Muthoot Finance", isin=ISIN, period_end=period
                )
                t = recompute(st.certificate, CRORE_ROUNDING)
                row["trustee_copy"] = {
                    "method": st.method,
                    "level": t["level"],
                    "book": q(t["book"]),
                    "market": q(t["market"]),
                    "rows_not_adding": rows_not_adding(st.certificate),
                    "pari_passu_debt_F": q(pari_passu_debt(st.certificate)),
                }
            except ValueError as e:
                row["trustee_copy"] = {"error": str(e)}

        standalone = RAW / "certificates" / f"{period}.pdf"
        ipdf = standalone if standalone.exists() else RAW / "results" / f"{period}.pdf"
        if ipdf.exists():
            parsed = parse_issuer_pdf(
                ipdf,
                issuer="Muthoot Finance",
                isin=ISIN,
                period_end=period,
                unit=Unit.MILLION,
                cache=CACHE,
            )
            i = recompute(parsed.certificate, Decimal(0))
            debt_f = pari_passu_debt(parsed.certificate)
            row["issuer_cert"] = {
                "pari_passu_debt_F": q(debt_f / 10 if debt_f is not None else None),
                "source": f"{ipdf.parent.name}/{ipdf.name}",
                "level": i["level"],
                "book": q(i["book"]),
                "market": q(i["market"]),
            }

        # Tie every recomputed cover to the trustee's stated figure. Older trustee certificates
        # state one figure (market value); the book cover is tied to that when it's the only one.
        if stated is not None:
            for src in ("trustee_copy", "issuer_cert"):
                data = row.get(src) or {}
                for basis in ("book", "market"):
                    ours = data.get(basis)
                    theirs = stated.book if basis == "book" else stated.market
                    if theirs is None:
                        theirs = stated.market if basis == "book" else stated.book
                    if ours is not None and theirs is not None:
                        result = tie(f"{src}_{basis}", period, Decimal(ours), theirs)
                        data[f"tie_{basis}"] = result.status.value
        rows.append(row)

    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "recon_muthoot.json").write_text(json.dumps(rows, indent=2) + "\n")
    (RESULTS / "recon_muthoot.md").write_text(render(rows))
    print(render(rows))
    return 0


def cell(d: dict[str, Any] | None, key: str) -> str:
    if not d:
        return "-"
    v = d.get(key)
    return "-" if v is None else str(v)


def render(rows: list[dict[str, Any]]) -> str:
    out = [
        "# Muthoot Finance - security cover tie-out against the debenture trustee",
        "",
        "Generated by `scripts/recon_muthoot.py`. Do not edit by hand.",
        "",
        "Our cover is SEBI's formula (pari-passu assets / pari-passu debt, column F; market: M+N)",
        "recomputed from two copies of the Annex-VA statement: the trustee's digital copy and the",
        "issuer's own (scanned) certificate. Each is tied to the cover IDBI Trusteeship states in",
        "its certificate, at the precision the trustee printed. 'full' = every column used",
        "matches its printed totals; 'totals only' = section totals read and the liabilities",
        "confirm.",
        "",
        "| Quarter | Trustee states | From trustee's copy | Level | Tie "
        "| From issuer's certificate | Level | Tie |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        stated = r.get("trustee_stated_market") or r.get("trustee_stated_book") or "-"
        t, i = r.get("trustee_copy"), r.get("issuer_cert")
        out.append(
            f"| {r['period_end']} | {stated} | {cell(t, 'book')} | {cell(t, 'level')} "
            f"| {cell(t, 'tie_book')} | {cell(i, 'book')} | {cell(i, 'level')} "
            f"| {cell(i, 'tie_book')} |"
        )
    n_stated = sum(
        1 for r in rows if r.get("trustee_stated_market") or r.get("trustee_stated_book")
    )
    n_match = sum(
        1
        for r in rows
        if any((r.get(s) or {}).get("tie_book") == "match" for s in ("trustee_copy", "issuer_cert"))
    )
    out += [
        "",
        f"Quarters with a trustee figure: {n_stated}. Quarters where at least one recomputed "
        f"cover ties to it: {n_match}.",
        "",
        "Book cover is shown; market cover is in `recon_muthoot.json`.",
        "",
        "## Row checks on the trustee's copy",
        "",
        "Each liability line's columns C-I should add up to its total in column J.",
        "",
    ]
    for r in rows:
        t = r.get("trustee_copy") or {}
        for problem in t.get("rows_not_adding") or []:
            out.append(f"- {r['period_end']}: {problem}")
    both = [r for r in rows if (r.get("trustee_copy") or {}).get("pari_passu_debt_F")
            and (r.get("issuer_cert") or {}).get("pari_passu_debt_F")]  # fmt: skip
    if both:
        out += ["", "Pari-passu debt (column F, ₹ crore) where both copies were read:", "",
                "| Quarter | Trustee's copy | Issuer's certificate | Gap | Issuer read confirmed? |",
                "|---|---|---|---|---|"]  # fmt: skip
        for r in both:
            a = Decimal(r["trustee_copy"]["pari_passu_debt_F"])
            b = Decimal(r["issuer_cert"]["pari_passu_debt_F"])
            level = r["issuer_cert"].get("level") or "-"
            out.append(f"| {r['period_end']} | {a:,.2f} | {b:,.2f} | {b - a:,.2f} | {level} |")
    out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    sys.exit(main())
