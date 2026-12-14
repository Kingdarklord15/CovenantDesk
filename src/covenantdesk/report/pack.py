"""The report pack: an Excel workbook and a PDF memo for one issuer-quarter.

Both carry the reviewer's decision and the audit log's head hash at the time they were built,
so a printed memo can be matched to the log it came from.

Requires the ``report`` extra (openpyxl) and the ``ocr`` extra (pymupdf, for the PDF).
"""

from __future__ import annotations

import hashlib
import html
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from covenantdesk.audit.log import AuditLog
from covenantdesk.workflow.review import Review

FILL = {
    "red": PatternFill("solid", fgColor="F4CCCC"),
    "amber": PatternFill("solid", fgColor="FCE5CD"),
    "green": PatternFill("solid", fgColor="D9EAD3"),
}
HEADER = Font(bold=True)
STATUS_TEXT = {
    "signed_off": "Signed off",
    "escalated": "Escalated - potential breach requires trustee review",
    "awaiting_issuer": "Clarification requested from the issuer",
}


def _sheet(wb: Workbook, title: str, header: list[str], rows: Sequence[Sequence[object]]) -> None:
    ws = wb.create_sheet(title)
    ws.append(header)
    for cell in ws[1]:
        cell.font = HEADER
    for r in rows:
        ws.append(r)
    for i, _ in enumerate(header, start=1):
        width = max(
            len(str(ws.cell(row=j, column=i).value or "")) for j in range(1, ws.max_row + 1)
        )
        ws.column_dimensions[get_column_letter(i)].width = min(60, max(10, width + 2))
    ws.freeze_panes = "A2"


def build_excel(
    review: Review, decision: str, reviewer: str, note: str, audit: AuditLog, path: Path
) -> Path:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Summary"
    rows: list[tuple[str, str]] = [
        ("Issuer", review.issuer),
        ("Quarter ended", review.as_of),
        ("Decision", STATUS_TEXT.get(decision, decision)),
        ("Reviewer", reviewer),
        ("Note", note),
        (
            "Red / amber / green",
            f"{len(review.red)} / {len(review.amber)} / "
            f"{len(review.items) - len(review.red) - len(review.amber)}",
        ),
        ("Pack fingerprint (SHA-256)", review.digest()),
        ("Audit log head", audit.head()),
        ("Built", datetime.now(UTC).isoformat(timespec="seconds")),
    ]
    for k, v in rows:
        ws.append([k, v])
        ws.cell(row=ws.max_row, column=1).font = HEADER
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 90
    for row in ws.iter_rows():
        row[1].alignment = Alignment(wrap_text=True, vertical="top")

    _sheet(
        wb,
        "Covenants",
        ["Tier", "Covenant", "Limit", "Value", "Headroom", "Why"],
        [
            [i.tier, i.covenant, i.limit, i.value, i.headroom, "; ".join(i.reasons)]
            for i in review.items
        ],
    )
    cov = wb["Covenants"]
    for r in range(2, cov.max_row + 1):
        tier = str(cov.cell(row=r, column=1).value)
        if tier in FILL:
            cov.cell(row=r, column=1).fill = FILL[tier]
    _sheet(
        wb,
        "Tie-out",
        ["Figure", "Date", "Ours", "Issuer/trustee", "Result", "Explanation"],
        [
            [
                t.get("figure"),
                t.get("date"),
                t.get("ours"),
                t.get("theirs"),
                t.get("status"),
                t.get("explanation"),
            ]
            for t in review.tieout
        ],
    )
    _sheet(
        wb,
        "Findings",
        ["Finding", "For"],
        [[f, "issuer"] for f in review.findings] + [[f, "internal"] for f in review.internal],
    )
    _sheet(
        wb,
        "Audit trail",
        ["#", "At (UTC)", "Actor", "Action", "Details", "Hash"],
        [
            [e["seq"], e["at"], e["actor"], e["action"], str(e["details"]), e["hash"][:16]]
            for e in audit.entries()
        ],
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def _html(review: Review, decision: str, reviewer: str, note: str, audit: AuditLog,
          query_letter: str | None) -> str:  # fmt: skip
    e = html.escape
    colour = {"red": "#c0392b", "amber": "#b9770e", "green": "#1e8449"}
    rows = "".join(
        f"<tr><td style='color:{colour.get(i.tier, '#000')}'><b>{e(i.tier)}</b></td>"
        f"<td>{e(i.covenant)}</td><td>{e(i.limit)}</td><td>{e(i.value)}</td>"
        f"<td>{e(i.headroom)}</td><td>{e('; '.join(i.reasons))}</td></tr>"
        for i in review.items
    )
    ties = "".join(
        f"<tr><td>{e(str(t.get('figure')))}</td><td>{e(str(t.get('date')))}</td>"
        f"<td>{e(str(t.get('ours')))}</td><td>{e(str(t.get('theirs')))}</td>"
        f"<td>{e(str(t.get('status')))}</td><td>{e(str(t.get('explanation') or ''))}</td></tr>"
        for t in review.tieout
    )
    findings = "".join(f"<li>{e(f)}</li>" for f in review.findings)
    findings += "".join(f"<li><i>Internal:</i> {e(f)}</li>" for f in review.internal)
    findings = findings or "<li>None.</li>"
    letter = ""
    if query_letter:
        body = "<br/>".join(e(line) for line in query_letter.splitlines())
        letter = f"<h2>Clarification request</h2><p class='letter'>{body}</p>"
    return f"""
<h1>Covenant review: {e(review.issuer)}</h1>
<p>Quarter ended <b>{e(review.as_of)}</b>. Decision: <b>{e(STATUS_TEXT.get(decision, decision))}</b>
by {e(reviewer)}.</p>
<p>{e(note)}</p>
<h2>Covenants</h2>
<table border="1" cellpadding="3"><tr><th>Tier</th><th>Covenant</th><th>Limit</th><th>Value</th>
<th>Headroom</th><th>Why</th></tr>{rows}</table>
<h2>Tie-out</h2>
<table border="1" cellpadding="3"><tr><th>Figure</th><th>Date</th><th>Ours</th><th>Theirs</th>
<th>Result</th><th>Explanation</th></tr>{ties}</table>
<h2>Findings</h2><ul>{findings}</ul>
{letter}
<p style="font-size:8px">Pack SHA-256 {review.digest()}<br/>Audit log head {audit.head()}<br/>
Figures are recomputed from public filings. A potential breach requires trustee review; it is
not a finding of default.</p>
"""


def build_pdf(review: Review, decision: str, reviewer: str, note: str, audit: AuditLog,
              path: Path, query_letter: str | None = None) -> Path:  # fmt: skip
    import pymupdf

    css = (
        "body{font-family:sans-serif;font-size:9px} h1{font-size:15px} h2{font-size:11px}"
        " table{border-collapse:collapse} td,th{font-size:8px;border:0.5px solid #999;"
        "padding:2px;vertical-align:top} th{background-color:#eee}"
        " .letter{font-size:8.5px;border:0.5px solid #999;padding:6px}"
    )
    story = pymupdf.Story(  # type: ignore[no-untyped-call]
        html=_html(review, decision, reviewer, note, audit, query_letter), user_css=css
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = pymupdf.DocumentWriter(str(path))  # type: ignore[no-untyped-call]
    page = pymupdf.paper_rect("a4")
    area = pymupdf.Rect(  # type: ignore[no-untyped-call]
        page.x0 + 36, page.y0 + 36, page.x1 - 36, page.y1 - 36
    )
    more = True
    while more:
        device = writer.begin_page(page)  # type: ignore[no-untyped-call]
        more, _ = story.place(area)  # type: ignore[no-untyped-call]
        story.draw(device)  # type: ignore[no-untyped-call]
        writer.end_page()  # type: ignore[no-untyped-call]
    writer.close()  # type: ignore[no-untyped-call]
    return path


def build_pack(
    review: Review,
    *,
    decision: str,
    reviewer: str,
    note: str,
    audit: AuditLog,
    out_dir: Path,
    query_letter: str | None = None,
) -> list[Path]:
    stem = f"{review.issuer.lower().replace(' ', '_')}_{review.as_of}"
    xlsx = build_excel(review, decision, reviewer, note, audit, out_dir / f"{stem}.xlsx")
    pdf = build_pdf(review, decision, reviewer, note, audit, out_dir / f"{stem}.pdf", query_letter)
    return [xlsx, pdf]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
