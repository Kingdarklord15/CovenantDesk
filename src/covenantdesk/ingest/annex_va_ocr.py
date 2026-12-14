"""Read an Annex-VA security cover certificate from a scanned (often sideways) PDF page.

Steps:
1. Find candidate pages: a ruled table with many long lines in both directions.
2. Ask Tesseract's orientation detection how to rotate the page upright.
3. Detect the table grid (vertical and horizontal rules) with morphology.
4. OCR each non-empty cell on its own, then map cells to the 16 Annex-VA columns
   (A, B, C, D, E, F, G, H-debt, H-assets, I, J, K, L, M, N, O).

OCR is never trusted on its own: the certificate's printed totals are checked afterwards with
``certificate.arithmetic_issues``. A certificate whose rows and totals add up was read correctly.

Requires the ``tesseract`` binary and the ``ocr`` extra (opencv, numpy, pymupdf).
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np
import pymupdf

from covenantdesk.certificate.model import Certificate, Col, Row, RowKind, Section
from covenantdesk.metrics import Unit

COLUMNS: tuple[str, ...] = (
    "A", "B", "C", "D", "E", "F", "G", "H_debt", "H", "I", "J", "K", "L", "M", "N", "O",
)  # fmt: skip
AMOUNT_COLS = {name: Col(name) for name in COLUMNS if name not in {"A", "B", "E"}}

Image = np.ndarray


@dataclass
class PageRead:
    page: int  # 1-based
    rotate: int
    cells: list[list[str]]  # rows x 16 columns, top to bottom


@dataclass
class ParsedCertificate:
    certificate: Certificate
    pages: list[PageRead]
    unparsed: list[str] = field(default_factory=list)  # cells that couldn't be read as amounts
    repairs: list[str] = field(default_factory=list)  # OCR repairs made; all checked by totals


# --- Images -----------------------------------------------------------------------------------


def render(pdf: pymupdf.Document, index: int, dpi: int) -> Image:
    pix = pdf[index].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy()


def _png(img: Image) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def orientation(img: Image) -> int:
    """Degrees to rotate clockwise so text reads upright (Tesseract OSD)."""
    small = cv2.resize(img, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    out = subprocess.run(
        ["tesseract", "stdin", "stdout", "--psm", "0"],
        input=_png(small),
        capture_output=True,
        check=False,
    ).stdout.decode(errors="replace")
    m = re.search(r"Rotate:\s*(\d+)", out)
    return int(m.group(1)) if m else 0


_KEYWORDS = re.compile(r"column|particulars|assets|liabilit|total|loans|charge|security", re.I)


def best_orientation(img: Image) -> int:
    """Rotation (clockwise degrees) under which the page's own Annex-VA words are readable.

    Tesseract's orientation guess is tried first, but it is unreliable on these scans (it has
    turned pages upside down), so every rotation is scored by how many expected words OCR finds.
    """
    small = cv2.resize(img, None, fx=0.4, fy=0.4, interpolation=cv2.INTER_AREA)
    guess = orientation(img)
    scores: dict[int, int] = {}
    for rot in dict.fromkeys([guess, 90, 270, 0, 180]):
        text = subprocess.run(
            ["tesseract", "stdin", "stdout", "--psm", "6"],
            input=_png(upright(small, rot)),
            capture_output=True,
            check=False,
        ).stdout.decode(errors="replace")
        scores[rot] = len(_KEYWORDS.findall(text))
        if scores[rot] >= 15:
            return rot
    return max(scores, key=lambda r: scores[r])


def upright(img: Image, rotate: int) -> Image:
    codes = {
        90: cv2.ROTATE_90_CLOCKWISE,
        180: cv2.ROTATE_180,
        270: cv2.ROTATE_90_COUNTERCLOCKWISE,
    }
    return cv2.rotate(img, codes[rotate]) if rotate in codes else img


# --- Grid -------------------------------------------------------------------------------------


def _line_positions(mask: Image, axis: int, min_fraction: float, gap: int = 12) -> list[int]:
    length = mask.shape[0] if axis == 0 else mask.shape[1]
    proj = mask.sum(axis=axis) / 255
    idx = np.where(proj > length * min_fraction)[0]
    groups: list[list[int]] = []
    for x in idx:
        if groups and x - groups[-1][-1] <= gap:
            groups[-1].append(int(x))
        else:
            groups.append([int(x)])
    return [int(np.mean(g)) for g in groups]


def grid(img: Image, min_fraction: float = 0.25) -> tuple[list[int], list[int]]:
    """(x positions of vertical rules, y positions of horizontal rules)."""
    h, w = img.shape
    bw = cv2.adaptiveThreshold(
        cv2.bitwise_not(img), 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 15, -2
    )
    vert = cv2.morphologyEx(
        bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, h // 25))
    )
    hori = cv2.morphologyEx(
        bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (w // 25, 1))
    )
    return _line_positions(vert, 0, min_fraction), _line_positions(hori, 1, min_fraction)


def candidate_pages(pdf: pymupdf.Document) -> list[int]:
    """0-based indices of pages that look like a 16-column Annex-VA table (either way up)."""
    found = []
    for i in range(pdf.page_count):
        img = render(pdf, i, dpi=100)
        for min_fraction in (0.25, 0.12):
            xs, ys = grid(img, min_fraction)
            if (len(xs) == 17 and len(ys) >= 5) or (len(ys) == 17 and len(xs) >= 5):
                found.append(i)
                break
    return found


# --- OCR --------------------------------------------------------------------------------------


def _ocr_cell(img: Image) -> str:
    out = subprocess.run(
        ["tesseract", "stdin", "stdout", "--psm", "6"],
        input=_png(img),
        capture_output=True,
        check=False,
    ).stdout.decode(errors="replace")
    return " ".join(out.split())


def _has_ink(cell: Image) -> bool:
    return bool((cell < 128).mean() > 0.004)


def read_page(pdf: pymupdf.Document, index: int, dpi: int = 300) -> PageRead | None:
    # Scans differ in line weight and resolution; try a few resolutions and rule-length
    # thresholds until exactly 16 columns appear.
    for d in (dpi, 200):
        img = upright(raw := render(pdf, index, d), rotate := best_orientation(raw))
        found = False
        for min_fraction in (0.25, 0.15, 0.35, 0.12, 0.45, 0.10):
            xs, ys = grid(img, min_fraction)
            if len(xs) == 17 and len(ys) >= 5:
                found = True
                break
        if found:
            break
    else:
        return None
    crops: list[tuple[int, int, Image]] = []
    for r, (y0, y1) in enumerate(pairwise(ys)):
        if y1 - y0 < 15:
            continue
        for c, (x0, x1) in enumerate(pairwise(xs)):
            cell = img[y0 + 5 : y1 - 4, x0 + 5 : x1 - 4]
            if cell.size and _has_ink(cell):
                crops.append((r, c, cell))
    rows = sorted({r for r, _, _ in crops})
    cells = {r: [""] * 16 for r in rows}
    with ThreadPoolExecutor(max_workers=4) as pool:
        texts = list(
            pool.map(
                lambda t: _ocr_cell(
                    cv2.copyMakeBorder(t[2], 10, 10, 10, 10, cv2.BORDER_CONSTANT, value=255)
                ),
                crops,
            )
        )
    for (r, c, _), text in zip(crops, texts, strict=True):
        cells[r][c] = text
    return PageRead(page=index + 1, rotate=rotate, cells=[cells[r] for r in rows])


# --- Cells to certificate ---------------------------------------------------------------------

_RATIO_TEXT = re.compile(r"^[|\s]*\d+[.,]\d+\s*(?:/\s*\d+[.,\s]\d+)?[|\s]*$")
_NUMBER = re.compile(r"^\(?[\d,.]+\)?$")
_FIXES = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "S": "5", ";": ",", " ": ""})
_NOISE = "|'\"\u201c\u201d\u2018\u2019~-_\u2014\u2013=`"  # quotes, dashes and rules


def parse_amount(text: str, decimals: int = 2) -> tuple[Decimal | None, bool]:
    """Parse an amount as printed in the certificate. Returns (value, repaired).

    '17,26,245.32' -> 1726245.32; '(976.83)' -> -976.83 (only brackets mean negative);
    '' or '-' -> None. Certificates print amounts to ``decimals`` places, which allows two
    repairs of common OCR slips, both flagged so they can be checked against the totals:
    a decimal point read as a comma ('874,33') and a dropped decimal point ('158854158').
    Dots used as thousands separators ('4.484.73') are read as the printed number.
    """
    t = text.strip().strip(_NOISE).strip()
    if t.lower() in {"", "nil"}:
        return None, False
    t = t.translate(_FIXES).strip(_NOISE).rstrip(".")
    if not _NUMBER.match(t):
        raise ValueError(text)
    negative = t.startswith("(")
    body = t.strip("()")
    repaired = False
    if body.count(".") > 1:
        head, _, tail = body.rpartition(".")
        body = head.replace(".", "") + "." + tail
    if "." not in body:
        groups = body.split(",")
        if len(groups) > 1 and len(groups[-1]) == decimals:
            body = "".join(groups[:-1]) + "." + groups[-1]
            repaired = True
        elif len(body.replace(",", "")) > decimals + 1:
            digits = body.replace(",", "")
            body = digits[:-decimals] + "." + digits[-decimals:]
            repaired = True
    try:
        value = Decimal(body.replace(",", ""))
    except InvalidOperation as e:
        raise ValueError(text) from e
    return (-value if negative else value), repaired


# Row names in the Annex-VA format (DT Master Circular, p.61-64), with what each row is.
ASSET_ROWS: dict[str, RowKind] = {
    "Property, Plant and Equipment": RowKind.LINE,
    "Capital Work-in-Progress": RowKind.LINE,
    "Right of Use Assets": RowKind.LINE,
    "Goodwill": RowKind.LINE,
    "Intangible Assets": RowKind.LINE,
    "Intangible Assets under Development": RowKind.LINE,
    "Investments": RowKind.LINE,
    "Loans": RowKind.LINE,
    "Inventories": RowKind.LINE,
    "Trade Receivables": RowKind.LINE,
    "Cash and Cash Equivalents": RowKind.LINE,
    "Bank Balances other than Cash and Cash Equivalents": RowKind.LINE,
    "Others": RowKind.LINE,
    "Total": RowKind.TOTAL,
}
LIABILITY_ROWS: dict[str, RowKind | str] = {
    "Debt securities to which this certificate pertains": RowKind.COVERED_DEBT,
    "Other debt sharing pari-passu charge with above debt": RowKind.PARI_PASSU_OTHER_DEBT,
    "Interest accrued": RowKind.INTEREST_ACCRUED,
    "Other Debt": RowKind.LINE,
    "Subordinated debt": RowKind.LINE,
    "Borrowings": RowKind.LINE,
    "Bank": RowKind.LINE,
    "Debt Securities": RowKind.LINE,
    "Others": RowKind.LINE,
    "Trade payables": RowKind.LINE,
    "Lease Liabilities": RowKind.LINE,
    "Provisions": RowKind.LINE,
    "Total": RowKind.TOTAL,
    "Cover on Book Value": "cover_on_book",
    "Cover on Market Value": "cover_on_market",
}


def _section_marker(text: str) -> Section | None:
    """'ASSETS' or 'LIABILITIES', allowing for OCR slips such as 'LIARILITIFS'."""
    word = re.sub(r"[^a-z]", "", text.lower())
    if not word:
        return None
    if SequenceMatcher(None, word, "liabilities").ratio() >= 0.7:
        return Section.LIABILITY
    if SequenceMatcher(None, word, "assets").ratio() >= 0.8:
        return Section.ASSET
    return None


def canonical_row(label: str, section: Section) -> tuple[str, RowKind | str] | None:
    """Best-matching Annex-VA row name for an OCR'd label, or None if nothing is close."""
    names = ASSET_ROWS if section is Section.ASSET else LIABILITY_ROWS
    low = label.lower()
    if section is Section.LIABILITY and "pertain" in low:
        return "Debt securities to which this certificate pertains", RowKind.COVERED_DEBT
    if section is Section.LIABILITY and "sharing" in low and "pari" in low.replace(" ", ""):
        name = "Other debt sharing pari-passu charge with above debt"
        return name, RowKind.PARI_PASSU_OTHER_DEBT
    clean = re.sub(r"[^a-z ]", " ", label.lower())
    clean = " ".join(clean.split())
    best, score = None, 0.0
    for name in names:
        target = " ".join(re.sub(r"[^a-z ]", " ", name.lower()).split())
        head = clean[: max(len(target) + 4, 8)]
        ratio = SequenceMatcher(None, head, target).ratio()
        if clean.startswith(target.split()[0]) and len(target.split()) == 1:
            ratio = max(ratio, 0.85 if clean.split()[0] == target else ratio)
        if ratio > score:
            best, score = name, ratio
    if best is None or score < 0.6:
        return None
    return best, names[best]


def _by_position(
    rows: list[Row], page_cells: list[list[str]], cells: list[str], section: Section
) -> tuple[str, RowKind | str] | None:
    """Infer an unreadable label (e.g. under a seal) from the fixed Annex-VA row order: if the
    rows read just before and just after it leave exactly one row name between them, it's that."""
    names = list(ASSET_ROWS if section is Section.ASSET else LIABILITY_ROWS)
    before = [r.label for r in rows if r.section is section]
    if not before or before[-1] not in names:
        return None
    start = names.index(before[-1]) + 1
    position = page_cells.index(cells)
    following = None
    for later in page_cells[position + 1 :]:
        label = " ".join(x for x in later[:2] if x).strip()
        if label and (m := canonical_row(label, section)) is not None:
            following = m[0]
            break
    if following is None or following not in names[start:]:
        return None
    between = names[start : names.index(following, start)]
    if len(between) != 1:
        return None
    table = ASSET_ROWS if section is Section.ASSET else LIABILITY_ROWS
    return between[0], table[between[0]]


def _one_digit_apart(a: Decimal, b: Decimal) -> bool:
    x, y = f"{a:.2f}", f"{b:.2f}"
    return len(x) == len(y) and sum(c != d for c, d in zip(x, y, strict=True)) == 1


SUMMED = (Col.C, Col.D, Col.F, Col.G, Col.H_DEBT, Col.H, Col.I)


MARKET = (Col.K, Col.L, Col.M, Col.N)


def _drop_one(values: dict[Col, Decimal], parts: tuple[Col, ...], total_col: Col) -> Col | None:
    total = sum((values.get(c, Decimal(0)) for c in parts), Decimal(0))
    if total == values[total_col]:
        return None
    fits = [c for c in parts if c in values and total - values[c] == values[total_col]]
    return fits[0] if len(fits) == 1 else None


def _drop_stamp_noise(
    values: dict[Col, Decimal], label: str, page: int, repairs: list[str]
) -> dict[Col, Decimal]:
    """Seals and signatures over the table OCR as stray digits.

    * If a row total (J, or O for market values) doesn't add up but does once exactly one value
      is removed, that value is removed.
    * Market-value cells (K-N) on a row with no O total can't be confirmed, so they are removed.

    Every removal is recorded. Anything else is left for the arithmetic check to report.
    """
    out = dict(values)
    for parts, total_col in ((SUMMED, Col.J), (MARKET, Col.O)):
        if total_col in out and (drop := _drop_one(out, parts, total_col)) is not None:
            repairs.append(f"p{page} {label!r} col {drop}: dropped {out[drop]} (stamp noise)")
            del out[drop]
    # Column N is the book value of pari-passu assets whose market value isn't ascertainable,
    # so on a row with no market value (M) it equals the row's book value in column F. If the two
    # differ by one misread digit and F is confirmed by the row total J, take F.
    f_ok = Col.J in out and out[Col.J] == sum((out.get(c, Decimal(0)) for c in SUMMED), Decimal(0))
    if (
        f_ok
        and Col.F in out
        and Col.N in out
        and Col.M not in out
        and out[Col.N] != out[Col.F]
        and _one_digit_apart(out[Col.N], out[Col.F])
    ):
        repairs.append(
            f"p{page} {label!r} col N: {out[Col.N]} -> {out[Col.F]} (equals book value F)"
        )
        out[Col.N] = out[Col.F]
    for parts, total_col in ((SUMMED, Col.J), (MARKET, Col.O)):
        if total_col in out:
            parts_sum = sum((out.get(c, Decimal(0)) for c in parts), Decimal(0))
            if parts_sum != out[total_col] and _one_digit_apart(parts_sum, out[total_col]):
                repairs.append(
                    f"p{page} {label!r} col {total_col}: {out[total_col]} -> {parts_sum} "
                    "(one digit misread; parts agree)"
                )
                out[total_col] = parts_sum
    if Col.O not in out:
        for c in MARKET:
            if c in out:
                repairs.append(
                    f"p{page} {label!r} col {c}: dropped {out[c]} (no O total to confirm)"
                )
                del out[c]
    return out


def to_certificate(
    reads: list[PageRead],
    *,
    issuer: str,
    isin: str,
    period_end: date,
    unit: Unit,
    source_doc: str,
) -> ParsedCertificate:
    rows: list[Row] = []
    reported_text: dict[str, str] = {}
    unparsed: list[str] = []
    repairs: list[str] = []
    for read in reads:
        section: Section | None = None
        for cells in read.cells:
            label = " ".join(x for x in cells[:2] if x).strip()
            if not re.search(r"[A-Za-z]{2}", label):
                label = ""  # rule marks and specks, not a label
            joined = " ".join(cells)
            marker = _section_marker(cells[0])
            if marker is not None and not any(cells[2:]):
                section = marker
                continue
            if "security cover ratio" in joined.lower():
                for i, text in enumerate(cells):
                    nxt = cells[i + 1] if i + 1 < len(cells) else ""
                    if "ratio" in text.lower() and _RATIO_TEXT.match(nxt):
                        key = (
                            "exclusive_ratio" if "exclusive" in text.lower() else "pari_passu_ratio"
                        )
                        reported_text[key] = nxt.strip(_NOISE + " ")
                continue
            if section is None:
                continue
            if not label:
                # A section's last row is "Others" then "Total"; an unlabelled row of numbers
                # straight after "Others" is the Total whose label didn't print or scan.
                last = next((r for r in reversed(rows) if r.section is section), None)
                if last is None or last.label != "Others" or not any(cells[2:]):
                    continue
                label = "Total"
                repairs.append(f"p{read.page} unlabelled row after 'Others' read as 'Total'")
            match = canonical_row(label, section)
            if match is None:
                match = _by_position(rows, read.cells, cells, section)
                if match is None:
                    unparsed.append(f"p{read.page} row label not recognised: {label!r}")
                    continue
                repairs.append(
                    f"p{read.page} label {label!r} read as {match[0]!r} from its position"
                )
            name_, kind = match
            if not isinstance(kind, RowKind):
                ratios = [c.strip(_NOISE + " ") for c in cells[2:] if _RATIO_TEXT.match(c)]
                if ratios:
                    reported_text[kind] = " | ".join(ratios)
                continue
            values: dict[Col, Decimal] = {}
            for name, text in zip(COLUMNS, cells, strict=True):
                if name not in AMOUNT_COLS or not text:
                    continue
                try:
                    v, was_repaired = parse_amount(text)
                except ValueError:
                    unparsed.append(f"p{read.page} {name_!r} col {name}: {text!r}")
                    continue
                if v is not None:
                    values[AMOUNT_COLS[name]] = v
                    if was_repaired:
                        repairs.append(f"p{read.page} {name_!r} col {name}: {text!r} -> {v}")
            flag = cells[4].strip().lower()
            values = _drop_stamp_noise(values, name_, read.page, repairs)
            rows.append(
                Row(
                    label=name_,
                    section=section,
                    kind=kind,
                    values=values,
                    this_certificate={"yes": True, "no": False}.get(flag),
                    page=read.page,
                )
            )
    cert = Certificate(
        issuer=issuer,
        isin=isin,
        period_end=period_end,
        unit=unit,
        rows=tuple(rows),
        reported_text=reported_text,
        source_doc=source_doc,
    )
    return ParsedCertificate(certificate=cert, pages=reads, unparsed=unparsed, repairs=repairs)


def reads_to_json(reads: list[PageRead]) -> str:
    return json.dumps([asdict(r) for r in reads], ensure_ascii=False, indent=1)


def reads_from_json(text: str) -> list[PageRead]:
    return [PageRead(**r) for r in json.loads(text)]


def read_pdf(
    path: Path, pages: list[int] | None = None, cache: Path | None = None
) -> list[PageRead]:
    """OCR the Annex-VA pages of a PDF. With ``cache``, results are kept per file hash."""
    cached = None
    if cache is not None:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        cached = cache / f"{digest}.json"
        if cached.exists():
            return reads_from_json(cached.read_text())
    pdf = pymupdf.open(path)  # type: ignore[no-untyped-call]
    indices = [p - 1 for p in pages] if pages else candidate_pages(pdf)
    reads = [r for i in indices if (r := read_page(pdf, i)) is not None]
    if cached is not None:
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(reads_to_json(reads))
    return reads


def parse_pdf(
    path: Path,
    *,
    issuer: str,
    isin: str,
    period_end: date,
    unit: Unit,
    pages: list[int] | None = None,
    cache: Path | None = None,
) -> ParsedCertificate:
    reads = read_pdf(path, pages, cache)
    return to_certificate(
        reads, issuer=issuer, isin=isin, period_end=period_end, unit=unit, source_doc=path.name
    )
