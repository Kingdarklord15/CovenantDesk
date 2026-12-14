"""A rules-only extractor: the baseline the LLM has to beat.

Splits a page into clauses, and keeps a clause that names a known metric, a comparator and a
number. It is fast and transparent, and it fails the way rules fail: it can't tell an issuer's
covenant from a regulator's requirement quoted in a risk factor, and it misses wording it
hasn't seen.
"""

from __future__ import annotations

import re
from decimal import Decimal

from covenantdesk.extract.common import Extracted

METRIC_PATTERNS: tuple[tuple[str, str], ...] = (
    ("tier1", r"tier[\s-]*i\b|tier[\s-]*1\b"),
    ("gnpa_to_nw", r"gnpa[^.]{0,30}/\s*net\s*worth|gross npa[^.]{0,30}net\s*worth"),
    ("debt_tnw", r"debt[^.]{0,20}tangible\s+net\s*worth|debt\s*/\s*tnw"),
    ("debt_equity", r"debt[\s-]*(?:to[\s-]*)?equity"),
    ("crar", r"capital\s+adequacy|\bcrar\b|\bcar\b"),
    ("nnpa", r"net\s+npa|\bnnpa\b|net\s+stage\s*3"),
    ("gnpa", r"gross\s+npa|\bgnpa\b|gross\s+stage\s*3"),
    ("security_cover", r"(?:security|asset)\s+cover"),
    ("net_worth_min", r"net\s*worth"),
    ("dscr", r"debt\s+service\s+coverage|\bdscr\b"),
    ("concentration", r"top\s+\d+\s+\w*\s*borrowers|exposure"),
    ("alm", r"\balm\b|asset[\s-]*liability"),
)
LE = (
    r"not\s+exceed|shall\s+not\s+be\s+more\s+than|not\s+more\s+than|maximum|at\s+most"
    r"|less\s+than|below|upto|up\s+to|\u2264|<="
)
GE = (
    r"at\s+least|minimum|not\s+less\s+than|not\s+be\s+less|maintain(?:ed)?\s+at|above"
    r"|in\s+excess\s+of|\u2265|>="
)
NUMBER = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s*(%|percent|per\s*cent|times|x\b|crores?|crs?\b|cr\b)", re.I
)
DEFAULT_DIRECTION = {
    "crar": ">=", "tier1": ">=", "net_worth_min": ">=", "security_cover": ">=", "dscr": ">=",
    "gnpa": "<=", "nnpa": "<=", "debt_tnw": "<=", "debt_equity": "<=", "gnpa_to_nw": "<=",
    "concentration": "<=",
}  # fmt: skip


def clauses(page: str) -> list[str]:
    """Split on list markers ('1)', '2.', '(iii)') and sentence ends."""
    parts = re.split(r"(?<=[.;])\s+|\s(?=\(?\d{1,2}\)\s)|\s(?=\(?[ivx]{1,4}\)\s)", page)
    return [p.strip() for p in parts if len(p.strip()) > 15]


def parse_terms(clause: str, metric: str) -> tuple[str, Decimal, str, str | None] | None:
    """(comparator, threshold, threshold_kind, unit) written in a clause, if any."""
    low = clause.lower()
    number = NUMBER.search(clause)
    if number is None:
        return None
    comparator: str | None
    if re.search(LE, low):
        comparator = "<="
    elif re.search(GE, low):
        comparator = ">="
    elif re.search(r"\bshall\b|\bshould\b", low):
        comparator = DEFAULT_DIRECTION.get(metric)
    else:
        return None
    if comparator is None:
        return None
    unit = number.group(2).lower()
    if unit in {"%", "percent"} or unit.startswith("per"):
        kind, amount_unit = "percent", None
    elif unit in {"times", "x"}:
        kind, amount_unit = "ratio", None
    else:
        kind, amount_unit = "amount", "crore"
    return comparator, Decimal(number.group(1).replace(",", "")), kind, amount_unit


def extract_page(page_text: str, page: int) -> list[Extracted]:
    out = []
    for clause in clauses(page_text):
        low = clause.lower()
        metric = next((m for m, pat in METRIC_PATTERNS if re.search(pat, low)), None)
        if metric is None:
            continue
        terms = parse_terms(clause, metric)
        if terms is None:
            continue
        comparator, threshold, kind, amount_unit = terms
        out.append(
            Extracted(
                metric=metric,
                comparator=comparator,
                threshold=threshold,
                threshold_kind=kind,
                threshold_unit=amount_unit,
                page=page,
                quote=clause[:300],
                method="regex",
            )
        )
    return out


def extract(pages: list[str], page_numbers: list[int] | None = None) -> list[Extracted]:
    numbers = page_numbers or list(range(1, len(pages) + 1))
    return [e for n in numbers for e in extract_page(pages[n - 1], n)]
