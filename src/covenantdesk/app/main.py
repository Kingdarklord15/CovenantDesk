"""A small web app over the results: watchlist, issuer pages, sign-off, audit trail.

Server-rendered HTML, no JavaScript build. Reads the results files the scripts write, and runs
the LangGraph sign-off when a reviewer submits a decision.

    uv run uvicorn covenantdesk.app.main:app --reload

Requires the ``app``, ``workflow`` and ``report`` extras.
"""

from __future__ import annotations

import html
import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from langgraph.types import Command

from covenantdesk.audit.log import AuditLog
from covenantdesk.workflow.review import ISSUERS, load_review
from covenantdesk.workflow.signoff import build_graph

ROOT = Path(__file__).resolve().parents[3]
RESULTS = Path(os.environ.get("COVENANTDESK_RESULTS", ROOT / "results"))
STATE = Path(os.environ.get("COVENANTDESK_STATE", RESULTS))  # audit logs and reports

STATIC = bool(os.environ.get("COVENANTDESK_STATIC"))  # read-only snapshot for hosting

app = FastAPI(title="CovenantDesk")
e = html.escape

CSS = """
body{font:14px/1.45 system-ui,sans-serif;max-width:1100px;margin:24px auto;padding:0 16px;
color:#1d1d1f} h1{font-size:22px} h2{font-size:17px;margin-top:28px}
table{border-collapse:collapse;width:100%} td,th{border-bottom:1px solid #e5e5e5;padding:6px;
text-align:left;vertical-align:top} th{background:#f6f6f6}
.red{color:#b42318;font-weight:600} .amber{color:#b54708;font-weight:600}
.green{color:#067647;font-weight:600} nav a{margin-right:14px} .muted{color:#667085}
form{background:#f9fafb;padding:12px;border:1px solid #e5e5e5;border-radius:8px}
input,select,textarea{font:inherit;margin:4px 0 10px;width:100%;max-width:640px}
button{font:inherit;padding:6px 14px} pre{white-space:pre-wrap;background:#f6f6f6;padding:10px}
"""


def _page(title: str, body: str) -> HTMLResponse:
    nav = (
        "<nav><a href='/'>Watchlist</a>"
        + "".join(f"<a href='/issuer/{k}'>{e(v)}</a>" for k, v in ISSUERS.items())
        + "<a href='/evals'>Evaluations</a></nav>"
    )
    return HTMLResponse(
        f"<!doctype html><html><head><meta charset='utf-8'><title>{e(title)}</title>"
        f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<style>{CSS}</style></head><body>{nav}<h1>{e(title)}</h1>{body}</body></html>"
    )


def _json(name: str) -> Any:
    path = RESULTS / name
    if not path.exists():
        raise HTTPException(404, f"{name} not built yet - run the scripts")
    return json.loads(path.read_text())


def _cell(v: Any) -> str:
    return "\u2013" if v in (None, "", "None") else str(v)


def _fmt(v: Any, pct: bool = False) -> str:
    if v is None:
        return "\u2013"
    return f"{float(v):.1%}" if pct else f"{float(v):,.4g}"


@app.get("/", response_class=HTMLResponse)
def watchlist() -> HTMLResponse:
    rows = _json("watchlist.json")
    trs = "".join(
        f"<tr><td class='{e(r['tier'])}'>{e(r['tier'])}</td><td>{e(r['issuer'])}</td>"
        f"<td>{e(r['covenant'])}</td><td>{e(r['limit'])}</td><td>{e(r['as_of'])}</td>"
        f"<td>{_fmt(r['value'])}</td><td>{_fmt(r['headroom'], True)}</td>"
        f"<td>{e(r['trend'])}</td><td>{_fmt(r['probability'], True)}</td>"
        f"<td>{e('; '.join(r['reasons']) or '\u2013')}</td></tr>"
        for r in rows
    )
    body = (
        "<p class='muted'>Covenants recomputed from public filings. Red = potential breach or "
        "not testable this quarter; amber = thin headroom or rising risk. A potential breach "
        "requires trustee review; it is not a finding of default.</p>"
        "<table><tr><th>Tier</th><th>Issuer</th><th>Covenant</th><th>Limit</th><th>As of</th>"
        "<th>Value</th><th>Headroom</th><th>Trend</th><th>P(breach next qtr)</th><th>Why</th>"
        f"</tr>{trs}</table>"
    )
    return _page("Watchlist", body)


@app.get("/issuer/{key}", response_class=HTMLResponse)
def issuer(key: str) -> HTMLResponse:
    if key not in ISSUERS:
        raise HTTPException(404, "unknown issuer")
    review = load_review(key, RESULTS)
    items = "".join(
        f"<tr><td class='{e(i.tier)}'>{e(i.tier)}</td><td>{e(i.covenant)}</td>"
        f"<td>{e(i.limit)}</td><td>{e(i.value)}</td><td>{e(i.headroom)}</td>"
        f"<td>{e('; '.join(i.reasons) or '\u2013')}</td></tr>"
        for i in review.items
    )
    ties = "".join(
        f"<tr><td>{e(str(t.get('figure')))}</td><td>{e(str(t.get('date')))}</td>"
        f"<td>{e(_cell(t.get('ours')))}</td><td>{e(_cell(t.get('theirs')))}</td>"
        f"<td>{e(str(t.get('status')))}</td><td>{e(str(t.get('explanation') or ''))}</td></tr>"
        for t in review.tieout
    )
    findings = "".join(f"<li>{e(f)}</li>" for f in review.findings + review.internal)
    report_md = RESULTS / f"recon_{key}.md"
    body = (
        f"<p>Quarter ended <b>{e(review.as_of)}</b>. Pack fingerprint "
        f"<code>{review.digest()[:16]}</code>.</p>"
        "<h2>Covenants</h2><table><tr><th>Tier</th><th>Covenant</th><th>Limit</th><th>Value</th>"
        f"<th>Headroom</th><th>Why</th></tr>{items}</table>"
        "<h2>Tie-out</h2><table><tr><th>Figure</th><th>Date</th><th>Ours</th><th>Theirs</th>"
        f"<th>Result</th><th>Explanation</th></tr>{ties}</table>"
        f"<h2>Findings</h2><ul>{findings or '<li>None.</li>'}</ul>"
        + _signoff_block(key)
        + f"<p><a href='/audit/{e(key)}'>Audit trail</a>"
        + (
            f" · <a href='/results/recon_{e(key)}.md'>Full reconciliation</a>"
            if report_md.exists()
            else ""
        )
        + "</p>"
    )
    return _page(review.issuer, body)


def _signoff_block(key: str) -> str:
    if STATIC:
        reports = sorted((STATE / "reports").glob(f"{ISSUERS[key].lower().replace(' ', '_')}_*"))
        links = "".join(f"<li><a href='/reports/{e(p.name)}'>{e(p.name)}</a></li>" for p in reports)
        return (
            "<h2>Sign-off</h2><p class='muted'>This is a read-only snapshot. In the app the "
            "reviewer approves, escalates or asks the issuer to clarify here; the graph "
            "refuses an approval of red items without a note. Example pack from a run:</p>"
            f"<ul>{links or '<li>none</li>'}</ul>"
        )
    return (
        f"<h2>Sign-off</h2><form method='post' action='/issuer/{e(key)}/signoff'>"
        "<label>Decision<select name='decision'><option>approve</option>"
        "<option>escalate</option><option>clarify</option></select></label>"
        "<label>Reviewer<input name='reviewer' required></label>"
        "<label>Note<textarea name='note' rows='3'></textarea></label>"
        "<button>Submit</button></form>"
    )


@app.post("/issuer/{key}/signoff", response_class=HTMLResponse)
def signoff(
    key: str,
    decision: str = Form(...),
    reviewer: str = Form(...),
    note: str = Form(""),
) -> HTMLResponse:
    if key not in ISSUERS:
        raise HTTPException(404, "unknown issuer")
    graph = build_graph()
    config = {"configurable": {"thread_id": f"{key}-{os.urandom(4).hex()}"}}
    out = graph.invoke(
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
        body = "<ul>" + "".join(f"<li class='red'>{e(x)}</li>" for x in errors) + "</ul>"
        body += f"<p><a href='/issuer/{e(key)}'>Back</a></p>"
        return _page("Decision refused", body)
    files = "".join(
        f"<li><a href='/reports/{e(Path(p).name)}'>{e(Path(p).name)}</a></li>"
        for p in out["reports"]
    )
    letter = (
        f"<h2>Clarification request</h2><pre>{e(out['query_letter'])}</pre>"
        if out.get("query_letter")
        else ""
    )
    body = f"<p>Status: <b>{e(out['status'])}</b></p><ul>{files}</ul>{letter}"
    return _page(f"{ISSUERS[key]}: {out['status'].replace('_', ' ')}", body)


@app.get("/audit/{key}", response_class=HTMLResponse)
def audit(key: str) -> HTMLResponse:
    log = AuditLog(STATE / "audit" / f"{key}.jsonl")
    problems = log.verify()
    state = (
        "<p class='green'>Chain intact.</p>"
        if not problems
        else ("<ul>" + "".join(f"<li class='red'>{e(p)}</li>" for p in problems) + "</ul>")
    )
    rows = "".join(
        f"<tr><td>{x['seq']}</td><td>{e(x['at'])}</td><td>{e(x['actor'])}</td>"
        f"<td>{e(x['action'])}</td><td><code>{e(json.dumps(x['details']))[:300]}</code></td>"
        f"<td><code>{e(x['hash'][:12])}</code></td></tr>"
        for x in log.entries()
    )
    body = state + (
        "<table><tr><th>#</th><th>At (UTC)</th><th>Actor</th><th>Action</th><th>Details</th>"
        f"<th>Hash</th></tr>{rows}</table>"
    )
    return _page(f"Audit trail: {ISSUERS.get(key, key)}", body)


@app.get("/evals", response_class=HTMLResponse)
def evals() -> HTMLResponse:
    names = ["leaderboard.md", "extraction.md", "calibration.md", "recon_muthoot.md",
             "recon_navi.md", "recon_ugro.md"]  # fmt: skip
    names += sorted(p.name for p in RESULTS.glob("investigator_*.md"))
    links = "".join(
        f"<li><a href='/results/{n}'>{n}</a></li>" for n in names if (RESULTS / n).exists()
    )
    return _page("Evaluations", f"<ul>{links}</ul>")


@app.get("/results/{name}", response_class=HTMLResponse)
def result_file(name: str) -> HTMLResponse:
    path = RESULTS / name
    if path.suffix != ".md" or path.parent != RESULTS or not path.exists():
        raise HTTPException(404)
    return _page(name, f"<pre>{e(path.read_text())}</pre>")


@app.get("/reports/{name}")
def report_file(name: str) -> FileResponse:
    path = STATE / "reports" / name
    if path.parent != STATE / "reports" or path.suffix not in {".pdf", ".xlsx"}:
        raise HTTPException(404)
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path)


@app.get("/api/watchlist")
def api_watchlist() -> JSONResponse:
    return JSONResponse(_json("watchlist.json"))


@app.get("/api/issuer/{key}")
def api_issuer(key: str) -> JSONResponse:
    if key not in ISSUERS:
        raise HTTPException(404, "unknown issuer")
    return JSONResponse(load_review(key, RESULTS).summary())


@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ok"}
