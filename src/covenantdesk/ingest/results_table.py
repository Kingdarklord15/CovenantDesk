"""Read a dated table from a results filing: the Reg 52(4) ratio table or the balance sheet.

Both have the same shape: a header line with one date per column ("30 September 2026"),
then rows with a label on the left and right-aligned numbers under the dates. This module
finds the header, assigns each number to the column it sits under, and maps labels to
canonical keys with a small keyword table. Nothing is trusted on its own: the same figure is
usually printed in two filings (this quarter and as a comparative a year later), and
``agreement`` compares them.
"""

from __future__ import annotations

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


def _month(name: str) -> int | None:
    name = name.lower()
    for full, number in MONTHS.items():
        if full.startswith(name[:3]):
            return number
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


def _date_spans(rows: list[list[Word]]) -> list[tuple[int, int]]:
    """(left, right) of each "30 September 2026" in the given lines, left to right."""
    spans = []
    for line in rows:
        spans += [
            (w.left, w.right) for w in line if _NUMERIC_DATE.match(w.text.strip(_NOISE + "(),"))
        ]
        for a, b, c in zip(line, line[1:], line[2:], strict=False):
            d, m, y = (x.text.strip(_NOISE + "().,") for x in (a, b, c))
            if d.isdigit() and m.isalpha() and _month(m) and y[:4].isdigit():
                spans.append((a.left, c.right))
    return sorted(spans)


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
        table = Table(page=page, columns=columns, warnings=warnings)
        for line in grouped[at + 1 :]:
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
            if label.strip() and values:
                table.rows.append((label, values))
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
    "debt_to_assets": ("debts to assets", "debt to asset", "debts to asset"),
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
    text = " ".join(label.lower().replace("\u2013", "-").split())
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
                out.append(Figure(key, c.day, c.kind, v, f"{source}#p{t.page}"))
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
