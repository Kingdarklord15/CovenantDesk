"""Read the Annex-VA statement attached to the debenture trustee's certificate.

IDBI Trusteeship's quarterly certificate on an issuer reproduces the issuer's security cover
statement (Annex-VA) as a digital table, in ₹ crore, and prints a single cover ratio. Two layouts
occur:

* a ruled table, which PyMuPDF's table finder extracts directly;
* plain positioned text, where numbers are split into fragments ("1 31 804 74"). Fragments that
  sit close together are joined, and each joined number is put in the column whose header
  ("Column F", ...) it falls under.

Columns are identified by their header text, not their letter: the trustee's layout runs to
column P and moves "debt not backed by assets" and the total to different letters.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pymupdf

from covenantdesk.certificate.model import Certificate, Col, ReportedCover, Row, RowKind, Section
from covenantdesk.ingest.annex_va_ocr import _section_marker, canonical_row
from covenantdesk.metrics import Unit

# Header phrase -> column, checked in order (more specific first).
HEADER_RULES: list[tuple[str, str | Col]] = [
    ("particulars", "A"),
    ("description", "B"),
    ("total value", Col.O),
    ("market value for pari", Col.M),
    ("carrying/ book value for pari", Col.N),
    ("carrying/book value for pari", Col.N),
    ("market value for asset", Col.K),
    ("carrying/ book value for exclusive", Col.L),
    ("carrying/book value for exclusive", Col.L),
    ("(total c to", Col.J),
    ("debt not backed", Col.H_DEBT),
    ("elimination", Col.I),
    ("assets not offered", Col.H),
    ("other assets on which", Col.G),
    ("assets shared", Col.F),
    ("other secured", Col.D),
]


@dataclass
class ParsedStatement:
    certificate: Certificate
    method: str  # "table" or "words"
    page: int
    unparsed: list[str] = field(default_factory=list)


def parse_number(text: str) -> Decimal | None:
    t = text.strip().replace("`", "").replace(" ", "")
    if t in {"", "-", "\u2013", "\u2014", "NIL", "Nil", "nil"}:
        return None
    negative = t.startswith("-") or (t.startswith("(") and t.endswith(")"))
    t = t.strip("()").lstrip("-").replace(",", "")
    try:
        value = Decimal(t)
    except InvalidOperation as e:
        raise ValueError(text) from e
    return -value if negative else value


def _column_for(header: str, index: int, e_seen: bool) -> str | Col | None:
    h = " ".join(header.lower().split())
    if "assets shared" in h:
        return Col.F
    if "debt for which this" in h and "exclusive" in h:
        return Col.C
    if "debt for which this" in h and "pari" in h:
        return "E"
    if "yes/no" in h:
        return "E"
    for phrase, col in HEADER_RULES:
        if phrase in h:
            return col
    return None


def _ratio(cells: list[str]) -> Decimal | None:
    for c in cells:
        try:
            v = parse_number(c)
        except ValueError:
            continue
        if v is not None and Decimal("0.5") < v < Decimal(10):
            return v
    return None


def _build(
    rows_cells: list[list[str]],
    columns: dict[int, str | Col],
    page: int,
    *,
    issuer: str,
    isin: str,
    period_end: date,
    source_doc: str,
    method: str,
) -> ParsedStatement:
    rows: list[Row] = []
    unparsed: list[str] = []
    reported: dict[str, Decimal] = {}
    section: Section | None = None
    a_index = next((i for i, c in columns.items() if c == "A"), 0)
    for cells in rows_cells:
        label = " ".join((cells[a_index] if a_index < len(cells) else "").split())
        low = label.lower()
        if low.startswith("cover on book"):
            if (v := _ratio(cells[a_index + 1 :])) is not None:
                reported["pari_passu_book"] = v
            continue
        if low.startswith("cover on market"):
            if (v := _ratio(list(reversed(cells[a_index + 1 :])))) is not None:
                reported["pari_passu_market"] = v
            continue
        marker = _section_marker(label)
        if marker is not None and len(label) < 15:
            section = marker
            continue
        if section is None or not re.search(r"[A-Za-z]{2}", label):
            continue
        match = canonical_row(label, section)
        if match is None or not isinstance(match[1], RowKind):
            unparsed.append(f"row not recognised: {label!r}")
            continue
        name, kind = match
        values: dict[Col, Decimal] = {}
        flag: bool | None = None
        for i, col in columns.items():
            text = cells[i] if i < len(cells) else ""
            if col == "E":
                flag = {"yes": True, "no": False}.get(text.strip().lower())
                continue
            if not isinstance(col, Col) or not text:
                continue
            try:
                v = parse_number(text)
            except ValueError:
                unparsed.append(f"{name!r} col {col}: {text!r}")
                continue
            if v is not None:
                values[col] = v
        rows.append(
            Row(
                label=name,
                section=section,
                kind=kind,
                values=values,
                this_certificate=flag,
                page=page,
            )
        )
    cert = Certificate(
        issuer=issuer,
        isin=isin,
        period_end=period_end,
        unit=Unit.CRORE,
        rows=tuple(rows),
        reported=ReportedCover(**reported),
        source_doc=source_doc,
    )
    return ParsedStatement(certificate=cert, method=method, page=page, unparsed=unparsed)


def _from_table(page: pymupdf.Page) -> tuple[list[list[str]], dict[int, str | Col]] | None:
    tables = page.find_tables().tables  # type: ignore[no-untyped-call]
    if not tables:
        return None
    data = [[(c or "").replace("\n", " ") for c in row] for row in tables[0].extract()]
    headers = [" ".join(row[i] for row in data[:5]) for i in range(len(data[0]))]
    columns: dict[int, str | Col] = {}
    for i, h in enumerate(headers):
        col = _column_for(h, i, False)
        if col is not None and col not in columns.values():
            columns[i] = col
    return data[5:], columns


def _join_fragments(words: list[tuple[float, float, str]]) -> list[tuple[float, float, str]]:
    """Merge number fragments that sit close together ('1' '31' '804' '74' -> 1,31,804.74)."""
    out: list[list[tuple[float, float, str]]] = []
    for w in sorted(words):
        if (
            out
            and w[0] - out[-1][-1][1] < 3.0
            and re.fullmatch(r"[\d.,]+", w[2])
            and re.fullmatch(r"-?[\d.,]+", out[-1][-1][2])
        ):
            out[-1].append(w)
        else:
            out.append([w])
    joined = []
    for group in out:
        parts = [g[2] for g in group]
        if len(parts) == 1:
            text = parts[0]
        else:
            # Indian grouping with the decimal separator lost: last two-digit part is paise.
            head = parts[:-1] if len(parts[-1]) == 2 and "." not in "".join(parts) else parts
            text = ",".join(p.strip(",") for p in head)
            if head is not parts:
                text += "." + parts[-1]
        joined.append((group[0][0], group[-1][1], text))
    return joined


# The trustee's statement comes in two layouts, identified by its header letters. Positions are
# used only for the plain-text version, where header words are too scattered to read reliably.
LAYOUT_BY_LETTERS: dict[int, list[str | Col]] = {
    16: [
        "A",
        "B",
        Col.C,
        Col.D,
        "E",
        Col.F,
        Col.G,
        Col.H,
        Col.I,
        Col.H_DEBT,
        Col.J,
        Col.K,
        Col.L,
        Col.M,
        Col.N,
        Col.O,
    ],
    15: [
        "A",
        "B",
        Col.C,
        Col.D,
        "E",
        Col.F,
        Col.G,
        Col.H,
        Col.I,
        Col.J,
        Col.K,
        Col.L,
        Col.M,
        Col.N,
        Col.O,
    ],
}


def _from_words(page: pymupdf.Page) -> tuple[list[list[str]], dict[int, str | Col]] | None:
    words = page.get_text("words")  # type: ignore[no-untyped-call]
    heads = [
        (w[0], w[1], words[i + 1][4])
        for i, w in enumerate(words[:-1])
        if w[4] == "Column" and re.fullmatch(r"[A-P]", words[i + 1][4])
    ]
    if not heads:
        return None
    top = min(h[1] for h in heads)
    seen: dict[str, float] = {}
    for x, y, letter in sorted(heads):
        if abs(y - top) < 5 and letter not in seen:
            seen[letter] = x
    starts = sorted(seen.values())
    layout = LAYOUT_BY_LETTERS.get(len(starts))
    if layout is None:
        return None
    columns: dict[int, str | Col] = dict(enumerate(layout))

    # Body: below the first "Assets" in the label column. Lines of numbers are the rows; each
    # row's label is the label-column text between the midpoints to its neighbouring rows
    # (labels wrap over several printed lines, numbers sit on one).
    first = min(
        (w[1] for w in words if w[4].lower() == "assets" and w[0] < starts[1]), default=None
    )
    if first is None:
        return None
    body = [w for w in words if w[1] >= first - 1]
    label_words = sorted((w for w in body if w[0] < starts[1] - 2), key=lambda w: (w[1], w[0]))
    value_words = sorted((w for w in body if w[0] >= starts[1] - 2), key=lambda w: (w[1], w[0]))
    lines: list[list[tuple[float, float, float, str]]] = []
    for w in value_words:
        if lines and abs(w[1] - lines[-1][0][1]) < 2.0:
            lines[-1].append((w[0], w[1], w[2], w[4]))
        else:
            lines.append([(w[0], w[1], w[2], w[4])])
    centres = [sum(t[1] for t in line) / len(line) for line in lines]

    rows: list[list[str]] = []
    for i, line in enumerate(lines):
        lo = (centres[i - 1] + centres[i]) / 2 if i else first - 1
        hi = (centres[i] + centres[i + 1]) / 2 if i + 1 < len(lines) else page.rect.height
        label = " ".join(w[4] for w in label_words if lo <= w[1] < hi)
        marker = re.match(r"^(Assets|Liabilities)\b\s*(.*)$", label, re.I)
        if marker:
            rows.append([marker.group(1)] + [""] * (len(starts) - 1))
            label = marker.group(2)
        cells = [""] * len(starts)
        cells[0] = label
        for x0, x1, text in _join_fragments([(x0, x1, t) for x0, _, x1, t in line]):
            centre = (x0 + x1) / 2
            idx = max((j for j, st in enumerate(starts) if st - 4 <= centre), default=0)
            if idx > 0:
                cells[idx] = f"{cells[idx]} {text}".strip()
        rows.append(cells)
    return rows, columns


def parse_pdf(path: Path, *, issuer: str, isin: str, period_end: date) -> ParsedStatement:
    pdf = pymupdf.open(path)  # type: ignore[no-untyped-call]
    for i in range(pdf.page_count):
        page = pdf[i]
        text = page.get_text()  # type: ignore[no-untyped-call]
        if "Column" not in text or "Loans" not in text:
            continue
        for method, reader in (("table", _from_table), ("words", _from_words)):
            got = reader(page)
            if got is None:
                continue
            rows_cells, columns = got
            parsed = _build(
                rows_cells,
                columns,
                i + 1,
                issuer=issuer,
                isin=isin,
                period_end=period_end,
                source_doc=path.name,
                method=method,
            )
            if parsed.certificate.rows:
                return parsed
    raise ValueError(f"{path.name}: no Annex-VA statement found")
