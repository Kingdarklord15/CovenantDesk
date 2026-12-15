"""Read a dated table from a results filing: the Reg 52(4) ratio table or the balance sheet.

Both have the same shape: a header line with one date per column ("30 September 2026"),
then rows with a label on the left and right-aligned numbers under the dates. This module
finds the header, assigns each number to the column it sits under, and maps labels to
canonical keys with a small keyword table. Nothing is trusted on its own: the same figure is
usually printed in two filings (this quarter and as a comparative a year later), and
``agreement`` compares them.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from itertools import pairwise
from pathlib import Path

from covenantdesk.ingest.ocr_words import Word, lines, pdf_words

_MONTH_NAMES = (
    "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december",
)  # fmt: skip
MONTHS = {m: i for i, m in enumerate(_MONTH_NAMES, start=1)}
_DATE = re.compile(r"(\d{1,2})\s*[-\s]?\s*([A-Za-z]{3,9})[,\s-]*(\d{4})")
_NUMERIC_DATE = re.compile(r"^(\d{1,2})[./-](\d{1,2})[./-](20\d{2})$")
_NUMBER = re.compile(r"^\(?-?[\d,]*\d(\.\d+)?%?\)?$")
_NOISE = "[]|!;:'\u2018\u2019\"`"


@dataclass(frozen=True)
class Column:
    day: date
    kind: str  # "quarter", "half", "nine", "year", "as_at" or "" when unclear
    left: int
    right: int


@dataclass
class Table:
    page: int
    columns: list[Column]
    rows: list[tuple[str, dict[int, Decimal]]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    basis: str = ""  # "standalone" / "consolidated" from the page heading, "" if not stated


def _month(name: str) -> int | None:
    name = name.lower()
    for full, number in MONTHS.items():
        if full.startswith(name[:3]):
            return number
    if len(name) >= 4:  # OCR or typing slips: "Mrach", "Septmber"
        best = max(MONTHS, key=lambda m: SequenceMatcher(None, name, m).ratio())
        if SequenceMatcher(None, name, best).ratio() >= 0.7:
            return MONTHS[best]
    return None


def parse_number(text: str) -> Decimal | None:
    """'45,870.55' → 45870.55; '1.31%' → 1.31; '(9,515.00)' → -9515; '-' → 0."""
    t = text.strip().strip(_NOISE)
    if t in {"-", "\u2013", "\u2014"}:
        return Decimal(0)
    if not _NUMBER.match(t):
        return None
    negative = t.startswith("(") and t.endswith(")") and len(t) > 2
    t = t.strip("()").rstrip("%").replace(",", "")
    try:
        value = Decimal(t)
    except InvalidOperation:
        return None
    return -value if negative else value


def quarter_before(day: date) -> date:
    return {
        (3, 31): date(day.year - 1, 12, 31),
        (6, 30): date(day.year, 3, 31),
        (9, 30): date(day.year, 6, 30),
        (12, 31): date(day.year, 9, 30),
    }[(day.month, day.day)]


def last_march(day: date) -> date:
    """The latest financial year end strictly before ``day`` (or ``day`` itself if 31 Mar)."""
    if (day.month, day.day) == (3, 31):
        return day
    return date(day.year if day.month > 3 else day.year - 1, 3, 31)


def expected_dates(kinds: list[str], period_end: date) -> list[date] | None:
    """Dates implied by the standard SEBI layout for the column kinds, left to right.

    Quarter columns: this quarter, the previous quarter, the same quarter last year.
    Year-to-date columns (half / nine): this period, then last year's. Year: the last
    completed financial year (for a March filing: this year, then last year).
    Balance sheet ("as_at"): this date, then the last 31 March (or last year's for March).
    """
    year_ago = date(period_end.year - 1, period_end.month, period_end.day)
    is_march = (period_end.month, period_end.day) == (3, 31)
    pools = {
        "quarter": [period_end, quarter_before(period_end), year_ago],
        "half": [period_end, year_ago],
        "nine": [period_end, year_ago],
        "year": [period_end, year_ago] if is_march else [last_march(period_end)],
        "as_at": [period_end, year_ago] if is_march else [period_end, last_march(period_end)],
    }
    out = []
    for k in kinds:
        if not pools.get(k):
            return None
        out.append(pools[k].pop(0))
    return out


_ANCHORS = {"for", "nine", "six", "as", "year", "quarter", "half"}
_KIND_WORDS = (("nine", "nine"), ("half", "half"), ("six", "half"), ("quarter", "quarter"),
               ("year", "year"), ("as", "as_at"), ("at", "as_at"))  # fmt: skip


def _parse_date(words: list[Word]) -> date | None:
    for w in words:
        n = _NUMERIC_DATE.match(w.text.strip(_NOISE + "(),"))
        if n:
            try:
                return date(int(n.group(3)), int(n.group(2)), int(n.group(1)))
            except ValueError:
                return None
    text = " ".join(w.text.strip(_NOISE + "().,") for w in words)
    for m in _DATE.finditer(text):
        month = _month(m.group(2)) if m.group(2).isalpha() else None
        if month:
            try:
                return date(int(m.group(3)), month, int(m.group(1)))
            except ValueError:
                return None
    return None


def _dated_spans(rows: list[list[Word]]) -> list[tuple[int, int, date]]:
    """(left, right, date) of each date written in the given lines, left to right.

    Accepts "30 September 2026", "September 30, 2026" and "30.09.2026".
    """
    spans = []
    for line in rows:
        for w in line:
            n = _NUMERIC_DATE.match(w.text.strip(_NOISE + "(),"))
            if n:
                with contextlib.suppress(ValueError):
                    spans.append((w.left, w.right, date(int(n[3]), int(n[2]), int(n[1]))))
        for a, b, c in zip(line, line[1:], line[2:], strict=False):
            x, y, z = (t.text.strip(_NOISE + "().,") for t in (a, b, c))
            day = month = None
            if x.isdigit() and y.isalpha() and _month(y):
                day, month = int(x), _month(y)
            elif x.isalpha() and _month(x) and y.isdigit():
                day, month = int(y), _month(x)
            if day and month and z[:4].isdigit() and z.startswith("20"):
                with contextlib.suppress(ValueError):
                    spans.append((a.left, c.right, date(int(z[:4]), month, day)))
    return sorted(spans)


def _date_spans(rows: list[list[Word]]) -> list[tuple[int, int]]:
    """(left, right) of each date written in the given lines, left to right."""
    return [(lo, hi) for lo, hi, _ in _dated_spans(rows)]


def _header_by_dates(
    words: list[list[Word]], i: int, period_end: date | None
) -> tuple[int, list[Column], list[str]] | None:
    """A header that is just a row of dates ("June 30, 2026  March 31, 2026 ...").

    Column edges are midway between neighbouring dates; a column's kind comes from a
    heading above it ("Quarter Ended", "Year Ended") that overlaps it, else "quarter"
    ("as_at" for balance sheets, where the heading says "As at").
    """
    line = words[i]
    if any("=" in w.text for w in line):
        return None
    spans = _dated_spans([line])
    if len(spans) < 2 or spans[0][0] < 600:
        return None
    for nxt in words[i + 1 : i + 3]:
        marks = [w for w in nxt if w.text.lower().strip(_NOISE + ".,") in _STATUS]
        if len(marks) > len(spans):
            return None  # a date wasn't read; the Reviewed/Audited row has every column
    above = [w for ln in words[max(0, i - 2) : i] for w in ln] + line
    headings = []
    for k, w in enumerate(above):
        t = w.text.lower().strip(_NOISE + ".,")
        kind = {"quarter": "quarter", "year": "year", "vear": "year", "half": "half",
                "nine": "nine", "six": "half"}.get(t)  # fmt: skip
        if t == "as" and k + 1 < len(above) and above[k + 1].text.lower().startswith("at"):
            kind = "as_at"
        if kind:
            headings.append((w.left, w.right + 200, kind))
    bounds = [spans[0][0] - 100]
    bounds += [(a[1] + b[0]) // 2 for a, b in pairwise(spans)]
    bounds += [spans[-1][1] + 120]
    default = "as_at" if any(k == "as_at" for *_, k in headings) else "quarter"
    columns = []
    for j, (lo, hi, day) in enumerate(spans):
        kind = next((k for a, b, k in headings if a < hi and b > lo), default)
        columns.append(Column(day, kind, bounds[j], bounds[j + 1]))
    warnings = []
    if period_end is not None and all(c.day != period_end for c in columns):
        warnings.append(f"no column for {period_end}")
    return i, columns, warnings


STANDARD_LAYOUTS: dict[tuple[int, int], list[str]] = {
    # (month of the period end, number of columns) -> column kinds, left to right
    (6, 4): ["quarter", "quarter", "quarter", "year"],
    (9, 6): ["quarter", "quarter", "quarter", "half", "half", "year"],
    (12, 6): ["quarter", "quarter", "quarter", "nine", "nine", "year"],
    (3, 5): ["quarter", "quarter", "quarter", "year", "year"],
}
_STATUS = {"reviewed", "audited", "unaudited", "(reviewed)", "(audited)", "(unaudited)"}


def _header_by_status(
    words: list[list[Word]], i: int, period_end: date | None
) -> tuple[int, list[Column], list[str]] | None:
    """A header whose dates OCR couldn't read, but whose "Reviewed / Audited" line has one
    word per column. Kinds and dates then come from the standard SEBI layout for that
    quarter and column count; any other count is refused."""
    line = words[i]
    marks = [w for w in line if w.text.lower().strip(_NOISE + ".,") in _STATUS]
    if period_end is None or len(marks) < 4 or len(marks) != len(line) or marks[0].left < 500:
        return None
    kinds = STANDARD_LAYOUTS.get((period_end.month, len(marks)))
    days = expected_dates(kinds, period_end) if kinds else None
    if kinds is None or days is None:
        return None
    centres = [w.centre for w in marks]
    bounds = [centres[0] - (centres[1] - centres[0]) // 2]
    bounds += [(a + b) // 2 for a, b in pairwise(centres)]
    bounds += [centres[-1] + (centres[-1] - centres[-2]) // 2]
    columns = [Column(days[j], kinds[j], bounds[j], bounds[j + 1]) for j in range(len(marks))]
    return i, columns, ["column dates taken from the standard layout"]


def _header(
    words: list[list[Word]], period_end: date | None
) -> tuple[int, list[Column], list[str]] | None:
    """Find the column headings. Returns (index of last header line, columns, warnings)."""
    for i, line in enumerate(words):
        starts = [w for w in line if w.text.strip(_NOISE + ".,").lower() in {"for", "nine", "six"}]
        if any("=" in w.text for w in line):
            continue
        if len(starts) < 3 or starts[0].left < 600:
            starts = []
            by_dates = _header_by_dates(words, i, period_end)
            if by_dates is not None:
                return by_dates
            by_status = _header_by_status(words, i, period_end)
            if by_status is not None:
                return by_status
        date_line = None
        if not starts:
            # A header with dates only ("As at 30 September 2026   As at 31 March 2026").
            lefts = [
                w
                for k, w in enumerate(line[:-1])
                if w.text.lower() == "as"
                and line[k + 1].text.lower().strip(_NOISE + "().,") == "at"
            ]
            nearby = [x for ln in words[i : i + 3] for x in ln]
            if len(lefts) >= 2 and lefts[0].left > 600 and _parse_date(nearby):
                starts, date_line = lefts, i
            else:
                continue
        below = words[i : i + 3]
        bounds = [w.left - 40 for w in starts] + [10**6]
        if date_line is not None:
            spans = _date_spans(below)
            if len(spans) != len(starts):
                continue
            # Numbers are right-aligned under the dates: split between neighbouring dates.
            bounds = [spans[0][0] - 100]
            bounds += [(a[1] + b[0]) // 2 for a, b in pairwise(spans)]
            bounds += [spans[-1][1] + 120]
        columns, warnings, kinds = [], [], []
        for j in range(len(starts)):
            lo, hi = bounds[j], bounds[j + 1]
            span = [x for ln in below for x in ln if lo <= x.centre < hi]
            text = " ".join(x.text.lower().strip(_NOISE + ".,") for x in span).split()
            kind = next((k for needle, k in _KIND_WORDS if needle in text), "")
            kinds.append(kind)
            cell = [x for ln in below for x in ln if lo <= x.centre < hi]
            columns.append((lo, hi if hi < 10**6 else lo + 400, _parse_date(cell)))
            if date_line is not None and j == len(starts) - 1:
                columns[-1] = (lo, bounds[-1], columns[-1][2])
        expected = expected_dates(kinds, period_end) if period_end else None
        out = []
        for j, (lo, hi, parsed) in enumerate(columns):
            day = expected[j] if expected else parsed
            if expected and parsed and parsed != expected[j]:
                warnings.append(f"header date read as {parsed}, layout says {expected[j]}")
            if day is None:
                break
            out.append(Column(day, kinds[j], lo, hi))
        else:
            last = max(
                (k for k in range(i, min(i + 3, len(words))) if _parse_date(words[k])),
                default=i,
            )
            return last, out, warnings
    return None


def _figure_count(line: list[Word], first_col: int) -> int:
    """Numbers in a row that look like figures (not footnote marks), right of the labels."""
    n = 0
    for w in line:
        v = parse_number(w.text) if w.right >= first_col else None
        if v is not None and (int(v.as_tuple().exponent) < 0 or abs(v) >= 100):
            n += 1
    return n


def _drop_footnote_marks(values: dict[int, Decimal]) -> dict[int, Decimal]:
    """Drop a lone small integer (a footnote mark like the "4" in "Net worth 4") when the
    rest of the row has decimals: real figures in these tables are printed with decimals."""
    decimals = [v for v in values.values() if int(v.as_tuple().exponent) < 0]
    if not decimals:
        return values
    return {j: v for j, v in values.items() if int(v.as_tuple().exponent) < 0 or abs(v) >= 100}


def _basis(grouped: list[list[Word]]) -> str:
    """Standalone or consolidated, from the page's heading lines."""
    head = " ".join(w.text.lower() for line in grouped[:14] for w in line)
    if "consolidated" in head:
        return "consolidated"
    if "standalone" in head or "stand-alone" in head:
        return "standalone"
    return ""


def _assign(word: Word, columns: list[Column]) -> int | None:
    for j, c in enumerate(columns):
        if c.left <= word.centre <= c.right + 20:
            return j
    return None


def read_tables(pages: Mapping[int, list[Word]], period_end: date | None = None) -> list[Table]:
    """Every dated table on the given pages (one per page at most)."""
    tables = []
    for page, words in sorted(pages.items()):
        grouped = lines(words)
        found = _header(grouped, period_end)
        if found is None:
            continue
        at, columns, warnings = found
        first_col = min(c.left for c in columns)
        table = Table(page=page, columns=columns, warnings=warnings, basis=_basis(grouped))
        widest = 0
        for line in grouped[at + 1 :]:
            if not any("=" in w.text for w in line):
                widest = max(widest, _figure_count(line, first_col))
            if any("=" in w.text for w in line):
                continue  # formula notes under the table
            label = " ".join(w.text for w in line if w.right < first_col)
            values: dict[int, Decimal] = {}
            for w in line:
                if w.right < first_col:
                    continue
                n = parse_number(w.text)
                j = _assign(w, columns) if n is not None else None
                if n is not None and j is not None and j not in values:
                    values[j] = n
            values = _drop_footnote_marks(values)
            if label.strip() and values:
                table.rows.append((label, values))
        if widest > len(table.columns):
            # More numbers in a row than headings: a column heading wasn't read, so every
            # number would land one column off. Don't guess; other filings print these too.
            table.warnings.append(f"p{page}: {widest} values but {len(table.columns)} headings")
            table.rows = []
        tables.append(table)
    return tables


def read_pdf_tables(
    path: Path, period_end: date | None = None, cache: Path | None = None
) -> list[Table]:
    return read_tables(pdf_words(path, cache), period_end)


# --- canonical rows -------------------------------------------------------------------------

RATIO_KEYS: dict[str, tuple[str, ...]] = {
    "debt_equity": ("debt-equity", "debt equity", "debt-cquity"),
    "net_worth": ("net worth",),
    "profit_after_tax": ("profit after tax",),
    "debt_to_assets": (
        "debts to assets",
        "debt to asset",
        "debts to asset",
        "debts to total assets",
        "debt to total assets",
    ),
    "net_profit_margin": ("profit margin",),
    "crar": ("crar", "capital adequacy", "capital to risk"),
    "gross_stage3_pct": ("gross stage 3", "gross stage", "gnpa", "gross npa"),
    "net_stage3_pct": ("net stage 3", "net stage", "nnpa", "net npa"),
}

BALANCE_SHEET_KEYS: dict[str, tuple[str, ...]] = {
    "borrowings_other": ("borrowings (other", "borrowings(other", "borrowings other"),
    "debt_securities": ("debt securities",),
    "subordinated_liabilities": ("subordinated liabilities",),
    "lease_liabilities": ("lease liabilities",),
    "deposits": ("deposits",),
    "equity_share_capital": ("equity share capital",),
    "instruments_entirely_equity": ("entirely equity",),
    "other_equity": ("other equity",),
    "total_equity": ("total equity",),
    "total_assets": ("total assets",),
    "deferred_tax_assets": ("deferred tax asset",),
    "bank_balances_other": ("bank balance other", "bank balances other"),
    "cash_and_equivalents": ("cash and cash equivalents",),
    "intangible_assets": ("other intangible assets", "intangible assets"),
    "goodwill": ("goodwill",),
}


def canonical(label: str, keys: Mapping[str, tuple[str, ...]]) -> str | None:
    text = " ".join(label.lower().replace("\u2013", "-").split()).replace(" - ", "-")
    if text.startswith("total") and "equity" not in text and "assets" not in text:
        return None
    if "total liabilities and equity" in text:
        return None
    for key, needles in keys.items():
        if any(n in text for n in needles):
            return key
    for key, needles in keys.items():  # OCR slips such as "secutities"
        if any(_fuzzy_in(n, text) for n in needles if len(n) >= 10):
            return key
    return None


def _fuzzy_in(needle: str, text: str, threshold: float = 0.88) -> bool:
    n = len(needle)
    return any(
        SequenceMatcher(None, needle, text[i : i + n]).ratio() >= threshold
        for i in range(max(1, len(text) - n + 1))
    )


@dataclass(frozen=True)
class Figure:
    key: str
    day: date
    kind: str
    value: Decimal
    source: str  # "<file>#p<page>"
    basis: str = ""


def _has_decimals(values: Mapping[int, Decimal]) -> bool:
    return any(int(v.as_tuple().exponent) < 0 for v in values.values())


def figures(
    tables: Iterable[Table], keys: Mapping[str, tuple[str, ...]], source: str
) -> list[Figure]:
    out = []
    for t in tables:
        if sum(len(v) >= 2 and _has_decimals(v) for _, v in t.rows) < 4:
            continue  # prose with a couple of numbers (e.g. a covenant compliance note)
        seen: set[tuple[str, int]] = set()
        for label, values in t.rows:
            key = canonical(label, keys)
            if key is None:
                continue
            for j, v in values.items():
                if (key, j) in seen:
                    continue
                seen.add((key, j))
                c = t.columns[j]
                out.append(Figure(key, c.day, c.kind, v, f"{source}#p{t.page}", t.basis))
    return out


@dataclass(frozen=True)
class Agreed:
    key: str
    day: date
    value: Decimal | None  # None when the sources disagree
    sources: tuple[str, ...]
    values: tuple[Decimal, ...]

    @property
    def confirmed(self) -> bool:
        return self.value is not None and len(self.sources) > 1


def agreement(figs: Iterable[Figure], kinds: tuple[str, ...]) -> dict[tuple[str, date], Agreed]:
    """Combine the same (key, date) from several filings; disagreement → value None.

    ``kinds`` picks the columns that describe a position or a quarter (e.g. "quarter",
    "year", "as_at") so a half-year profit is not mixed with a quarter's.
    """
    groups: dict[tuple[str, date], list[Figure]] = {}
    for f in figs:
        if f.kind in kinds or (f.kind == "" and "" in kinds):
            groups.setdefault((f.key, f.day), []).append(f)
    out = {}
    for k, fs in groups.items():
        values = tuple(f.value for f in fs)
        distinct = set(values)
        out[k] = Agreed(
            key=k[0],
            day=k[1],
            value=values[0] if len(distinct) == 1 else _majority(values),
            sources=tuple(sorted({f.source for f in fs})),
            values=values,
        )
    return out


def _majority(values: tuple[Decimal, ...]) -> Decimal | None:
    counts = {v: values.count(v) for v in set(values)}
    best = max(counts.values())
    winners = [v for v, n in counts.items() if n == best]
    return winners[0] if len(winners) == 1 and best > len(values) / 2 else None
