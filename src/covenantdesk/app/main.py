"""The CovenantDesk web app: the quarterly covenant check, step by step, for each issuer.

Server-rendered HTML, no JavaScript build. It reads the results files the scripts write, and
runs the LangGraph sign-off when a reviewer submits a decision. With COVENANTDESK_STATIC set it
renders a read-only snapshot (scripts/build_site.py publishes that to GitHub Pages).

    uv run uvicorn covenantdesk.app.main:app --reload

Requires the ``app``, ``workflow`` and ``report`` extras.
"""

from __future__ import annotations

import html
import json
import os
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import markdown as md_lib
from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from langgraph.types import Command

from covenantdesk.audit.log import AuditLog
from covenantdesk.workflow.review import ISSUERS, load_review
from covenantdesk.workflow.signoff import build_graph

ROOT = Path(__file__).resolve().parents[3]
RESULTS = Path(os.environ.get("COVENANTDESK_RESULTS", ROOT / "results"))
STATE = Path(os.environ.get("COVENANTDESK_STATE", RESULTS))  # audit logs and reports
COVENANT_FILES = {
    "navi": "navi_INE342T07627.json",
    "muthoot": "muthoot_INE414G07000.json",
    "ugro": "ugro_INE583D07687.json",
}
SUBTITLE = {
    "navi": "INE342T07627 · NBFC · 9 IM covenants",
    "muthoot": "INE414G07000 · gold loans · security cover",
    "ugro": "INE583D07687 · new issue · first test 31 Dec 2026",
}
STEPS = [
    ("", "Overview"),
    ("covenants", "Covenants read"),
    ("tieout", "Tie-out vs issuer"),
    ("tests", "Covenant tests"),
    ("breaks", "Break investigation"),
    ("signoff", "Review and sign off"),
    ("audit", "Audit trail"),
]
AI_PAGES = [
    ("extraction", "Covenant extraction", "extraction.md"),
    ("investigator", "Investigators: synthetic", "investigator_qwen2.5-3b.md"),
    ("real-break", "Investigators: real break", "investigator_real.md"),
    ("calibration", "Breach calibration", "calibration.md"),
    ("leaderboard", "Break detection eval", "leaderboard.md"),
]

STATIC = bool(os.environ.get("COVENANTDESK_STATIC"))  # read-only snapshot for hosting

app = FastAPI(title="CovenantDesk")
e = html.escape

CSS = """
:root{--side:#14233c;--side2:#1d3152;--ink:#16202e;--mute:#5b6676;--rule:#e3e7ee;--bg:#f6f8fb;
--blue:#1f5fbf;--green:#17803d;--greenbg:#e5f4ea;--amber:#a15c00;--amberbg:#fdf0d9;--red:#b42318;
--redbg:#fde8e6;--grey:#eef1f5}
*{box-sizing:border-box;min-width:0}
body{margin:0;font:15px/1.55 Inter,system-ui,-apple-system,Segoe UI,sans-serif;color:var(--ink);
background:var(--bg);display:grid;grid-template-columns:260px minmax(0,1fr);min-height:100vh}
aside{background:var(--side);color:#dfe6f1;padding:22px 16px;position:sticky;top:0;height:100vh;
overflow:auto;display:flex;flex-direction:column;gap:4px}
aside .brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:18px;color:#fff;
margin:0 6px 14px;text-decoration:none}
aside .brand i{width:26px;height:26px;border-radius:6px;background:#2f6fd6;display:grid;
place-items:center;font-style:normal;font-size:15px}
aside h5{margin:16px 8px 6px;font-size:12px;font-weight:500;color:#8ea0bc}
aside a.n{display:flex;gap:10px;align-items:center;padding:7px 10px;border-radius:7px;color:#dfe6f1;
text-decoration:none;font-size:14px}
aside a.n b{width:20px;height:20px;border-radius:50%;border:1px solid #6f82a3;display:grid;
place-items:center;font-size:11px;font-weight:500;flex:none}
aside a.n:hover{background:var(--side2)}
aside a.n.on{background:#fff;color:var(--side);font-weight:600}
aside a.n.on b{background:var(--side);color:#fff;border-color:var(--side)}
aside .card{background:var(--side2);border:1px solid #2c4468;border-radius:9px;padding:10px 12px;
margin:6px 0 4px;text-decoration:none;color:#fff;display:block}
aside .card small{display:block;color:#a9b7cd;font-size:12px}
aside .card.on{outline:2px solid #5d8ee0}
aside .foot{margin-top:auto;font-size:12px;color:#8ea0bc;padding:14px 8px 0}
main{padding:34px clamp(18px,4vw,48px) 60px;max-width:1180px}
.kicker{color:var(--blue);font-weight:600;font-size:13px;margin:0}
h1{font:700 clamp(26px,3vw,36px)/1.15 Georgia,"Source Serif Pro",serif;margin:6px 0 10px}
h2{font:700 21px/1.25 Georgia,serif;margin:30px 0 10px}
.lede{color:var(--mute);max-width:72ch;margin:0 0 18px}
.top{display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:26px;align-items:start}
.how{background:#fff;border:1px solid var(--rule);border-left:4px solid var(--blue);
border-radius:8px;padding:14px 16px;font-size:14px;color:var(--mute)}
.how b{color:var(--ink)}
.tw{background:#fff;border:1px solid var(--rule);border-radius:10px;overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:14px}
th{font-weight:600;font-size:13px;color:var(--mute);text-align:left;background:#fafbfd}
td,th{padding:10px 14px;border-bottom:1px solid var(--rule);vertical-align:top}
tr:last-child td{border-bottom:0}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
td small{display:block;color:var(--mute);font-size:12px}
.chip{display:inline-block;padding:2px 9px;border-radius:99px;font-size:12px;font-weight:600;
white-space:nowrap;background:var(--grey);color:var(--mute)}
.chip.green{background:var(--greenbg);color:var(--green)}.chip.amber{background:var(--amberbg);
color:var(--amber)}.chip.red{background:var(--redbg);color:var(--red)}.chip.blue{background:#e4edfb;
color:var(--blue)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:8px 0 18px}
.stat{background:#fff;border:1px solid var(--rule);border-radius:10px;padding:14px 16px}
.stat b{display:block;font:700 26px/1.1 Georgia,serif}.stat span{font-size:13px;color:var(--mute)}
blockquote{margin:6px 0 0;padding:6px 10px;border-left:3px solid #c9d4e6;background:#f8fafd;
font-size:13px;color:#384456}
.note{background:#fff;border:1px solid var(--rule);border-radius:10px;padding:14px 18px;margin:12px 0}
.note.warn{border-left:4px solid var(--amber)}.note.bad{border-left:4px solid var(--red)}
.note.good{border-left:4px solid var(--green)}
ol.trace{background:#fff;border:1px solid var(--rule);border-radius:10px;padding:14px 14px 14px 40px}
ol.trace li{margin:6px 0}
form{background:#fff;border:1px solid var(--rule);border-radius:10px;padding:16px 18px;max-width:640px}
label{display:block;font-size:13px;color:var(--mute);margin-top:8px}
input,select,textarea{font:inherit;width:100%;padding:8px 10px;border:1px solid #cfd6e1;
border-radius:7px;margin-top:4px;background:#fff}
button{font:inherit;font-weight:600;margin-top:14px;padding:9px 18px;border:0;border-radius:7px;
background:var(--side);color:#fff;cursor:pointer}
.md table{background:#fff;border:1px solid var(--rule);border-radius:10px;margin:10px 0 18px}
.md h1{font-size:28px}.md code{background:var(--grey);padding:1px 5px;border-radius:4px;font-size:13px}
.spark{display:block;margin-top:4px}
.banner{background:#fff6e5;border:1px solid #f3dcae;padding:8px 12px;border-radius:8px;
font-size:13px;margin:0 0 18px}
a{color:var(--blue)}
@media(max-width:900px){body{grid-template-columns:1fr}aside{position:static;height:auto}
.top{grid-template-columns:1fr}}
"""


def _json(name: str) -> Any:
    path = RESULTS / name
    if not path.exists():
        raise HTTPException(404, f"{name} not built yet - run the scripts")
    return json.loads(path.read_text())


def _maybe(name: str) -> Any:
    path = RESULTS / name
    return json.loads(path.read_text()) if path.exists() else None


def _cell(v: Any) -> str:
    return "–" if v in (None, "", "None") else str(v)


def _fmt(v: Any, pct: bool = False) -> str:
    if v in (None, "", "None"):
        return "–"
    return f"{float(v):.1%}" if pct else f"{float(v):,.4g}"


CHIP_COLOUR = {
    "pass": "green", "match": "green", "green": "green", "signed_off": "green",
    "potential_breach": "red", "break": "red", "red": "red", "escalated": "red",
    "cannot_test": "amber", "amber": "amber", "ours_missing": "amber",
    "awaiting_issuer": "amber", "not_due": "blue",
}  # fmt: skip
CHIP_LABEL = {
    "potential_breach": "potential breach", "cannot_test": "cannot test",
    "ours_missing": "no balance sheet", "not_due": "not due",
    "not_auto_tested": "not in filings", "match": "ties",
}  # fmt: skip


def _chip(status: str, label: str | None = None) -> str:
    s = str(status).lower()
    text = label or CHIP_LABEL.get(s, s.replace("_", " "))
    return f"<span class='chip {CHIP_COLOUR.get(s, '')}'>{e(text)}</span>"


def _table(head: list[str], rows: Iterable[list[str]], num: set[int] | None = None) -> str:
    num = num or set()
    th = "".join(f"<th class='{'num' if i in num else ''}'>{e(h)}</th>" for i, h in enumerate(head))
    body = "".join(
        "<tr>"
        + "".join(f"<td class='{'num' if i in num else ''}'>{c}</td>" for i, c in enumerate(r))
        + "</tr>"
        for r in rows
    )
    return f"<div class='tw'><table><tr>{th}</tr>{body}</table></div>"


def _sidebar(active_issuer: str | None, active_step: str | None, active_ai: str | None) -> str:
    home = " on" if active_issuer is None and active_ai is None else ""
    out = [
        "<aside><a class='brand' href='/'><i>✓</i>CovenantDesk</a>",
        f"<a class='n{home}' href='/'><b>★</b>Watchlist, all issuers</a>",
        "<h5>Issuers</h5>",
    ]
    for k, name in ISSUERS.items():
        on = " on" if k == active_issuer else ""
        out.append(
            f"<a class='card{on}' href='/issuer/{k}'>{e(name)}<small>{e(SUBTITLE[k])}</small></a>"
        )
        if k == active_issuer:
            for i, (slug, label) in enumerate(STEPS):
                href = f"/issuer/{k}" + (f"/{slug}" if slug else "")
                cls = " on" if slug == (active_step or "") else ""
                mark = str(i) if i else "•"
                out.append(f"<a class='n{cls}' href='{href}'><b>{mark}</b>{e(label)}</a>")
    out.append("<h5>AI reliability</h5>")
    for slug, label, _ in AI_PAGES:
        cls = " on" if slug == active_ai else ""
        out.append(f"<a class='n{cls}' href='/ai/{slug}'><b>•</b>{e(label)}</a>")
    out.append(
        "<div class='foot'>Models read the documents. Every number is computed by tested code, "
        "and nothing is final until a person signs off.</div></aside>"
    )
    return "".join(out)


def _page(
    title: str,
    body: str,
    issuer: str | None = None,
    step: str | None = None,
    ai: str | None = None,
) -> HTMLResponse:
    banner = (
        "<div class='banner'>Read-only snapshot of "
        "<a href='https://github.com/Kingdarklord15/CovenantDesk'>CovenantDesk</a>, built from "
        "public filings. Sign-off runs in the full app.</div>"
        if STATIC
        else ""
    )
    return HTMLResponse(
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{e(title)} · CovenantDesk</title>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<style>{CSS}</style></head><body>{_sidebar(issuer, step, ai)}<main>{banner}{body}"
        "</main></body></html>"
    )


def _head(kicker: str, title: str, lede: str, how: str = "") -> str:
    box = f"<div class='how'>{how}</div>" if how else ""
    return (
        f"<div class='top'><div><p class='kicker'>{e(kicker)}</p><h1>{e(title)}</h1>"
        f"<p class='lede'>{lede}</p></div>{box}</div>"
    )


def _spark(values: list[float], threshold: float | None = None) -> str:
    if len(values) < 2:
        return ""
    ref = threshold if threshold is not None else values[0]
    lo, hi = min([*values, ref]), max([*values, ref])
    span = (hi - lo) or 1.0
    w, h = 120, 30
    pts = " ".join(
        f"{i * w / (len(values) - 1):.1f},{h - 3 - (v - lo) / span * (h - 6):.1f}"
        for i, v in enumerate(values)
    )
    line = ""
    if threshold is not None:
        y = h - 3 - (threshold - lo) / span * (h - 6)
        line = (
            f"<line x1='0' x2='{w}' y1='{y:.1f}' y2='{y:.1f}' stroke='#b42318' "
            "stroke-dasharray='3 3'/>"
        )
    return (
        f"<svg class='spark' width='{w}' height='{h}' viewBox='0 0 {w} {h}' aria-hidden='true'>"
        f"{line}<polyline points='{pts}' fill='none' stroke='#1f5fbf' stroke-width='2'/></svg>"
    )


def _known(key: str) -> None:
    if key not in ISSUERS:
        raise HTTPException(404, "unknown issuer")


# --- overview ---------------------------------------------------------------------------


@app.get("/", response_class=HTMLResponse)
def watchlist() -> HTMLResponse:
    rows = _json("watchlist.json")
    tiers = {t: sum(r["tier"] == t for r in rows) for t in ("red", "amber", "green")}
    table = _table(
        ["Tier", "Issuer", "Covenant", "Limit", "As of", "Value", "Headroom",
         "P(breach next qtr)", "Why"],
        [
            [_chip(r["tier"]), e(r["issuer"]),
             e(r["covenant"]) + _spark([v for _, v in r.get("history", [])]),
             e(r["limit"]), e(r["as_of"]), _fmt(r["value"]), _fmt(r["headroom"], True),
             _fmt(r["probability"], True), e("; ".join(r["reasons"]) or "–")]
            for r in rows
        ],
        num={5, 6, 7},
    )  # fmt: skip
    stats = (
        "<div class='stats'>"
        f"<div class='stat'><b>{len(ISSUERS)}</b><span>issuers, real public filings</span></div>"
        f"<div class='stat'><b>{tiers['red']}</b><span>red: breach, or can't be tested</span></div>"
        f"<div class='stat'><b>{tiers['amber']}</b><span>amber: thin headroom or a gap</span></div>"
        f"<div class='stat'><b>{tiers['green']}</b><span>green</span></div></div>"
    )
    body = (
        _head(
            "Quarterly covenant check",
            "Watchlist",
            "Every covenant on every issuer, recomputed from public filings: value, headroom to "
            "the limit, trend, and a calibrated chance of breaching next quarter. Pick an issuer "
            "on the left to walk through how each figure was produced.",
            "<b>Red</b> means a potential breach, or a covenant that can't be tested this "
            "quarter. <b>Amber</b> means thin headroom, rising risk, or a figure resting on an "
            "assumption. A potential breach requires trustee review; it is not a finding of "
            "default.",
        )
        + stats
        + table
    )
    return _page("Watchlist", body)


@app.get("/issuer/{key}", response_class=HTMLResponse)
def issuer(key: str) -> HTMLResponse:
    _known(key)
    review = load_review(key, RESULTS)
    items = _table(
        ["Tier", "Covenant", "Limit", "Value", "Headroom", "Why"],
        [[_chip(i.tier), e(i.covenant), e(i.limit), e(i.value), e(i.headroom),
          e("; ".join(i.reasons) or "–")] for i in review.items],
        num={3, 4},
    )  # fmt: skip
    findings = "".join(f"<li>{e(f)}</li>" for f in review.findings) or "<li>None.</li>"
    internal = "".join(f"<li>{e(f)}</li>" for f in review.internal)
    report = (
        f"<p><a href='/results/recon_{e(key)}.md'>Full reconciliation report →</a></p>"
        if (RESULTS / f"recon_{key}.md").exists()
        else ""
    )
    body = (
        _head(
            "Overview",
            review.issuer,
            f"Quarter ended <b>{e(review.as_of)}</b>. {e(SUBTITLE[key])}. Pack fingerprint "
            f"<code>{review.digest()[:16]}</code>: the hash of exactly what a reviewer sees.",
            "Walk the steps on the left: the covenants as read from the offer document, the "
            "tie-out against the issuer's own ratios, the tests, how breaks were investigated, "
            "then the sign-off and its audit trail.",
        )
        + "<h2>Where each covenant stands</h2>"
        + items
        + f"<h2>Questions for the issuer</h2><div class='note warn'><ul>{findings}</ul></div>"
        + (
            f"<h2>Our own caveats</h2><div class='note'><ul>{internal}</ul></div>"
            if internal
            else ""
        )
        + report
        + _signoff_block(key)
    )
    return _page(review.issuer, body, issuer=key, step="")


# --- 1. covenants -----------------------------------------------------------------------


@app.get("/issuer/{key}/covenants", response_class=HTMLResponse)
def covenants(key: str) -> HTMLResponse:
    _known(key)
    raw = json.loads((ROOT / "data" / "covenants" / COVENANT_FILES[key]).read_text())
    rows = []
    for c in raw["covenants"]:
        limit = "–"
        if c.get("threshold"):
            unit = {"percent": "%", "ratio": "x"}.get(c.get("threshold_kind", ""), "")
            limit = f"{c.get('comparator', '')} {c['threshold']}{unit}"
            if c.get("threshold_unit"):
                limit += f" {c['threshold_unit']}"
        defs = c.get("definitions") or {}
        how = ", ".join(
            f"{t} = {d['variant']}" + (" (assumed)" if d.get("assumed") else "")
            for t, d in defs.items()
        )
        formula = e(c.get("expression") or "not computed from filings")
        rows.append([
            f"<b>{e(c['description'])}</b><small>{e(c['id'])}</small>"
            f"<blockquote>“{e(c['source']['quote'])}”</blockquote>",
            e(limit),
            f"<code>{formula}</code><small>{e(how)}</small>",
            f"p.{c['source']['page']}",
        ])  # fmt: skip
    statement = ""
    if key == "navi":
        st = _maybe("recon_navi.json") or {}
        srows = [
            [e(s["covenant"]), e(s["im_limit"]), e(s["stated_limit"] or "not listed"), e(s["note"])]
            for s in st.get("statement", [])
        ]
        statement = (
            "<h2>Against the issuer's own compliance statement</h2><p class='lede'>Navi's "
            "quarterly statement of covenant compliance, filed with its Sep 2026 results, lists "
            "these for the same ISIN and says “Complied”.</p>"
            + _table(["IM covenant", "IM limit", "Issuer's statement", "Note"], srows)
        )
    body = (
        _head(
            "Step 1 of 6",
            "Covenants read from the offer document",
            e(raw["note"]),
            "Every covenant quotes its source. A test re-reads the PDF and fails if a quote is "
            "not on its page, so a covenant can't be invented or paraphrased. "
            "<b>Assumed</b> marks a definition the document leaves open.",
        )
        + _table(["Covenant and quote", "Limit", "How it's computed", "Page"], rows)
        + statement
        + "<p class='lede' style='margin-top:14px'>Extraction by LLM is measured separately: "
        "<a href='/ai/extraction'>covenant extraction results →</a></p>"
    )
    return _page(f"{ISSUERS[key]}: covenants", body, issuer=key, step="covenants")


# --- 2. tie-out --------------------------------------------------------------------------


@app.get("/issuer/{key}/tieout", response_class=HTMLResponse)
def tieout(key: str) -> HTMLResponse:
    _known(key)
    review = load_review(key, RESULTS)
    rows = [
        [f"<b>{e(_cell(t.get('figure')))}</b>", e(_cell(t.get("date"))),
         e(_cell(t.get("ours"))), e(_cell(t.get("theirs"))), _chip(str(t.get("status"))),
         e(str(t.get("explanation") or ""))]
        for t in review.tieout
    ]  # fmt: skip
    extra = ""
    path = RESULTS / "recon_muthoot.md"
    if key == "muthoot" and path.exists():
        text = path.read_text(encoding="utf-8")
        if "## Row checks" in text:
            extra = (
                "<div class='md'>"
                + md_lib.markdown(text[text.index("## Row checks") :], extensions=["tables"])
                + "</div>"
            )
    body = (
        _head(
            "Step 2 of 6",
            "Tie-out against the issuer's own figures",
            "Our figure, recomputed from the balance sheet or certificate, next to the figure "
            "the issuer (or trustee) printed. A figure printed in two filings is used only when "
            "the printings agree.",
            "A figure <b>ties</b> when the two agree at the precision the issuer printed. "
            "Anything else is a <b>break</b>; its investigation is step 4. <b>No balance "
            "sheet</b> means that quarter's filing carries ratios only.",
        )
        + _table(["Figure", "Quarter", "Ours", "Theirs", "Result", "Explanation"], rows, num={2, 3})
        + extra
    )
    return _page(f"{ISSUERS[key]}: tie-out", body, issuer=key, step="tieout")


# --- 3. tests ------------------------------------------------------------------------------


@app.get("/issuer/{key}/tests", response_class=HTMLResponse)
def tests_page(key: str) -> HTMLResponse:
    _known(key)
    review = load_review(key, RESULTS)
    by_cov: dict[str, dict[str, dict[str, Any]]] = {}
    for t in review.tests:
        by_cov.setdefault(t["covenant"], {})[t["date"]] = t
    dates = sorted({t["date"] for t in review.tests})
    rows = []
    for cov, cells in by_cov.items():
        row = [f"<b>{e(cov)}</b>"]
        series = []
        for d in dates:
            cell = cells.get(d)
            if cell is None:
                row.append("")
                continue
            v = cell.get("value")
            shown = ""
            if v not in (None, "None"):
                fv = float(v)
                series.append(fv)
                if abs(fv) >= 1e6:  # an amount in rupees
                    shown = f"₹{fv / 1e7:,.0f} cr"
                elif abs(fv) < 1 and "cover" not in cov:
                    shown = f"{fv:.2%}"
                else:
                    shown = f"{fv:,.4g}x"
            row.append(f"{_chip(cell['status'])}<small>{e(shown)}</small>")
        row[0] += _spark(series)
        rows.append(row)
    body = _head(
        "Step 3 of 6",
        "Covenant tests, quarter by quarter",
        "Each covenant evaluated by the engine on every quarter we have figures for. Amounts "
        "in crore; ratios of amounts as percentages; multiples with an x.",
        "<b>Cannot test</b>: a figure the formula needs is not in the filings, and the engine "
        "says so instead of treating it as zero. <b>Not due</b>: before the first test date. "
        "<b>Not in filings</b>: covenants such as ALM that only the trustee's data can test.",
    ) + _table(["Covenant", *dates], rows)
    return _page(f"{ISSUERS[key]}: tests", body, issuer=key, step="tests")


# --- 4. breaks -----------------------------------------------------------------------------


def _trace(transcript: list[dict[str, Any]]) -> str:
    items = []
    for t in transcript:
        if "tool" in t:
            ok = t["result"].get("reproduces_every_quarter")
            if ok is True:
                verdict = _chip("match", "reproduces every quarter")
            elif ok is False:
                verdict = _chip("break", "does not reproduce")
            else:
                verdict = e(str(t["result"])[:120])
            args = ", ".join(
                f"{k}={v}"
                for k, v in (t.get("args") or {}).items()
                if k in ("term", "variant")
                or (k in ("measurement", "basis") and t["tool"] != "try_definition")
            )
            items.append(f"<li><code>{e(t['tool'])}({e(args)})</code> → {verdict}</li>")
        elif "conclude" in t:
            rej = " - rejected by the verifier" if t.get("rejected") else ""
            items.append(f"<li>conclude <b>{e(t['conclude'])}</b>{rej}</li>")
    return "<ol class='trace'>" + "".join(items) + "</ol>"


@app.get("/issuer/{key}/breaks", response_class=HTMLResponse)
def breaks(key: str) -> HTMLResponse:
    _known(key)
    review = load_review(key, RESULTS)
    found = [t for t in review.tieout if str(t.get("status")) == "break"]
    if key == "navi":
        content = (
            "<div class='note good'><b>Real break, explained.</b> Navi's footnote defines "
            "debt-equity as Total Debt / (Equity + Other equity). Recomputed that way, Mar 2026 "
            "and Sep 2026 break. The playbook tried every definition and found that the printed "
            "ratio uses <b>total equity</b>, which includes ₹500m of compulsorily convertible "
            "preference shares. That reproduces every reported quarter.</div>"
        )
        real = _maybe("investigator_real.json")
        if real:
            r = real["rows"][0]
            s = r["scoped"]
            content += (
                "<h2>The same break, given to the LLM investigators</h2>"
                + _table(
                    ["Investigator", "Answer", "Model calls", "Tokens", "Checked by code?"],
                    [
                        ["Playbook", e(r["playbook"]), "–", "–", "yes, every quarter"],
                        [
                            "LLM, one shot",
                            f"<b>{e(r['unscoped']['label'])}</b><small>{e(r['unscoped']['explanation'])}</small>",
                            "1",
                            str(r["unscoped"]["tokens"]),
                            "no",
                        ],
                        [
                            "LLM, tools + verifier",
                            f"<b>{e(s['label'])}</b><small>{e(s['explanation'])}</small>",
                            str(s["calls"]),
                            str(s["tokens"]),
                            "yes",
                        ],
                    ],
                    num={2, 3},
                )
                + f"<h2>Agent trace ({e(real['model'])}, local)</h2>"
                + _trace(s["transcript"])
                + "<div class='note warn'>The one-shot model names the right kind of cause but "
                "the wrong mechanism, and nothing checks it. The tool-using model tests two wrong "
                "variants, is told neither reproduces the figure, and says it can't explain it. "
                "A small local model can't do this search; the deterministic playbook stays the "
                "production path, and the verifier keeps the agent from being confidently "
                "wrong.</div>"
            )
    elif key == "muthoot":
        content = (
            "<div class='note bad'><b>A break in the trustee's own copy.</b> For Jun 2026 the "
            "trustee's statement carries ₹2,413 crore less pari-passu debt than the issuer's "
            "certificate, with the same total liabilities. A row check (columns C-I must add up "
            "to column J) finds the line in the trustee's copy that doesn't: it exceeds its parts "
            "by ₹2,409.51 crore. With the full debt the cover is 1.0788x, not 1.0972x. Both "
            "round to the trustee's stated 1.1, so nothing is in breach.</div>"
        )
    else:
        content = (
            "<div class='note good'>No breaks: consolidated debt-equity recomputed from the "
            "balance sheet ties in both quarters that publish one (Mar 2026: 3.71, Sep 2026: "
            "3.62).</div>"
        )
    body = (
        _head(
            "Step 4 of 6",
            "Break investigation",
            f"{len(found)} tie-out break(s) for this issuer. A cause counts only when "
            "recomputing the figure that way reproduces the issuer's number: in every quarter "
            "for a definition change, or in the broken quarter for a one-off slip.",
            "Causes tried: another definition of a term, annualised vs trailing figures, "
            "standalone vs consolidated, rounding to crore, a unit slip, a stale quarter "
            "reprinted. Two changes at once, or a typo, stay <b>unexplained</b>.",
        )
        + content
    )
    return _page(f"{ISSUERS[key]}: breaks", body, issuer=key, step="breaks")


# --- 5. sign-off --------------------------------------------------------------------------


def _signoff_block(key: str) -> str:
    reports = sorted((STATE / "reports").glob(f"{ISSUERS[key].lower().replace(' ', '_')}_*"))
    links = "".join(f"<li><a href='/reports/{e(p.name)}'>{e(p.name)}</a></li>" for p in reports)
    if STATIC:
        return (
            "<h2>Sign-off</h2><p class='lede'>This is a read-only snapshot. In the app the "
            "reviewer approves, escalates or asks the issuer to clarify; the graph refuses an "
            "approval of red items without a note. Report pack from a recorded run:</p>"
            f"<ul>{links or '<li>none</li>'}</ul>"
        )
    return (
        f"<h2>Sign-off</h2><form method='post' action='/issuer/{e(key)}/signoff'>"
        "<label>Decision<select name='decision'><option>approve</option>"
        "<option>escalate</option><option>clarify</option></select></label>"
        "<label>Reviewer<input name='reviewer' required></label>"
        "<label>Note<textarea name='note' rows='3'></textarea></label>"
        "<button>Submit</button></form>"
        + (f"<p class='lede'>Earlier packs:</p><ul>{links}</ul>" if links else "")
    )


@app.get("/issuer/{key}/signoff", response_class=HTMLResponse)
def signoff_page(key: str) -> HTMLResponse:
    _known(key)
    s = load_review(key, RESULTS).summary()
    reds = "".join(f"<li>{e(x)}</li>" for x in s["red"]) or "<li>None.</li>"
    body = (
        _head(
            "Step 5 of 6",
            "Review and sign off",
            "The LangGraph run stops here and waits for a person. It never approves on its own.",
            "<b>Approve</b> needs a written note if anything is red or a tie-out breaks. "
            "<b>Escalate</b> sends a potential breach for trustee review. <b>Clarify</b> drafts "
            "the letter to the issuer. Every decision goes to the audit log with the fingerprint "
            "of what the reviewer saw.",
        )
        + f"<h2>Red items that need a note</h2><div class='note bad'><ul>{reds}</ul></div>"
        + _signoff_block(key)
    )
    return _page(f"{ISSUERS[key]}: sign-off", body, issuer=key, step="signoff")


@app.post("/issuer/{key}/signoff", response_class=HTMLResponse)
def signoff(
    key: str,
    decision: str = Form(...),
    reviewer: str = Form(...),
    note: str = Form(""),
) -> HTMLResponse:
    _known(key)
    graph = build_graph()
    config = {"configurable": {"thread_id": f"{key}-{os.urandom(4).hex()}"}}
    graph.invoke(
        {
            "issuer_key": key,
            "results_dir": str(RESULTS),
            "audit_path": str(STATE / "audit" / f"{key}.jsonl"),
            "out_dir": str(STATE / "reports"),
        },
        config,
    )
    out = graph.invoke(
        Command(resume={"decision": decision, "reviewer": reviewer, "note": note}), config
    )
    if "__interrupt__" in out:
        errors = out["__interrupt__"][0].value.get("errors", [])
        body = (
            _head("Step 5 of 6", "Decision refused", "The graph asked again:")
            + "<div class='note bad'><ul>"
            + "".join(f"<li>{e(x)}</li>" for x in errors)
            + f"</ul></div><p><a href='/issuer/{e(key)}/signoff'>Back</a></p>"
        )
        return _page("Decision refused", body, issuer=key, step="signoff")
    files = "".join(
        f"<li><a href='/reports/{e(Path(p).name)}'>{e(Path(p).name)}</a></li>"
        for p in out["reports"]
    )
    letter = ""
    if out.get("query_letter"):
        text = e(out["query_letter"]).replace("\n", "<br>")
        letter = f"<h2>Clarification request</h2><div class='note'>{text}</div>"
    body = (
        _head("Step 5 of 6", f"{ISSUERS[key]}: {out['status'].replace('_', ' ')}", "")
        + f"<p>Status: {_chip(out['status'])}</p><ul>{files}</ul>{letter}"
        + f"<p><a href='/issuer/{e(key)}/audit'>Audit trail →</a></p>"
    )
    return _page(f"{ISSUERS[key]}: {out['status']}", body, issuer=key, step="signoff")


# --- 6. audit -----------------------------------------------------------------------------


@app.get("/audit/{key}", response_class=HTMLResponse)
@app.get("/issuer/{key}/audit", response_class=HTMLResponse)
def audit(key: str) -> HTMLResponse:
    _known(key)
    log = AuditLog(STATE / "audit" / f"{key}.jsonl")
    problems = log.verify()
    if problems:
        state = "<div class='note bad'><ul>" + "".join(f"<li>{e(p)}</li>" for p in problems)
        state += "</ul></div>"
    else:
        state = (
            "<div class='note good'>Chain intact: every entry's hash matches its contents and "
            "the entry before it.</div>"
        )
    rows = [
        [str(x["seq"]), e(x["at"]), e(x["actor"]), f"<b>{e(x['action'])}</b>",
         f"<code>{e(json.dumps(x['details']))[:260]}</code>", f"<code>{e(x['hash'][:12])}</code>"]
        for x in log.entries()
    ]  # fmt: skip
    body = (
        _head(
            "Step 6 of 6",
            "Audit trail",
            "Append-only and hash-chained: editing, deleting or reordering any entry breaks "
            "every hash after it, and the check below shows where.",
            "The last hash is also printed in the signed PDF, so a printed memo can be matched "
            "to the log it came from.",
        )
        + state
        + _table(["#", "At (UTC)", "Actor", "Action", "Details", "Hash"], rows)
    )
    return _page(f"Audit trail: {ISSUERS[key]}", body, issuer=key, step="audit")


# --- AI reliability -------------------------------------------------------------------------


@app.get("/ai/{slug}", response_class=HTMLResponse)
def ai_page(slug: str) -> HTMLResponse:
    page = next((p for p in AI_PAGES if p[0] == slug), None)
    if page is None:
        raise HTTPException(404)
    path = RESULTS / page[2]
    if not path.exists():
        raise HTTPException(404, f"{page[2]} not built yet")
    rendered = md_lib.markdown(path.read_text(encoding="utf-8"), extensions=["tables"])
    body = f"<p class='kicker'>AI reliability</p><div class='md'>{rendered}</div>"
    return _page(page[1], body, ai=slug)


@app.get("/evals", response_class=HTMLResponse)
def evals() -> HTMLResponse:
    links = "".join(f"<li><a href='/ai/{s}'>{e(label)}</a></li>" for s, label, _ in AI_PAGES)
    recon = "".join(
        f"<li><a href='/results/{n}'>{n}</a></li>"
        for n in ("recon_muthoot.md", "recon_navi.md", "recon_ugro.md")
        if (RESULTS / n).exists()
    )
    body = _head(
        "AI reliability",
        "Evaluations",
        "Every number here is produced by a script in the repository; none is typed in by hand.",
    )
    body += f"<h2>Evaluations</h2><ul>{links}</ul><h2>Reconciliation reports</h2><ul>{recon}</ul>"
    return _page("Evaluations", body)


@app.get("/results/{name}", response_class=HTMLResponse)
def result_file(name: str) -> HTMLResponse:
    path = RESULTS / name
    if path.suffix != ".md" or path.parent != RESULTS or not path.exists():
        raise HTTPException(404)
    rendered = md_lib.markdown(path.read_text(encoding="utf-8"), extensions=["tables"])
    return _page(name, f"<div class='md'>{rendered}</div>")


@app.get("/reports/{name}")
def report_file(name: str) -> FileResponse:
    path = STATE / "reports" / name
    if path.parent != STATE / "reports" or path.suffix not in {".pdf", ".xlsx"}:
        raise HTTPException(404)
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path)


# --- JSON API -------------------------------------------------------------------------------


@app.get("/api/watchlist")
def api_watchlist() -> JSONResponse:
    return JSONResponse(_json("watchlist.json"))


@app.get("/api/issuer/{key}")
def api_issuer(key: str) -> JSONResponse:
    _known(key)
    return JSONResponse(load_review(key, RESULTS).summary())


@app.get("/api/history/{key}")
def api_history(key: str) -> JSONResponse:
    """Stored runs and decisions for an issuer (empty without the ``db`` extra)."""
    _known(key)
    try:
        from covenantdesk.store.db import engine, history, init_db
    except ImportError:
        return JSONResponse([])
    eng = engine()
    init_db(eng)
    return JSONResponse(history(eng, load_review(key, RESULTS).issuer))


@app.get("/api/health")
@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ok"}
