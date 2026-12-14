"""Read the debenture trustee's own security cover certificate.

IDBI Trusteeship (ITSL) publishes, for each issuer and quarter, a certificate from an
independent firm stating the security cover it found, e.g. "The security cover provided by the
Company is 1.12 times (Market value) ...". That stated figure is the trustee's view, and is the
benchmark our recomputation is tied out against.

The certificates have a text layer, so no OCR is needed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pymupdf

_AS_ON = re.compile(r"Security Cover Certificate as on ([A-Z][a-z]+ \d{1,2}, ?\d{4})")
# The conclusion paragraph: "...Company [on standalone] is 1.1 times (market value) and
# 1.1 times (Book value) of the amount borrowed..." (either order, either one alone).
_CONCLUSION = re.compile(
    r"security cover provided by the Company[^.]*?is\s+(.*?)of the amount borrowed", re.I | re.S
)
_RATIO = re.compile(r"(\d+(?:\.\d+)?)\s*times\s*\(\s*(market|book)\s*value\s*\)", re.I)


@dataclass(frozen=True)
class TrusteeCover:
    as_on: date
    market: Decimal | None
    book: Decimal | None
    quote: str  # the sentence the figures come from
    source: str


def parse_text(text: str, source: str = "") -> TrusteeCover:
    flat = " ".join(text.split())
    as_on_match = _AS_ON.search(flat)
    if as_on_match is None:
        raise ValueError(f"{source}: no 'as on' date found")
    as_on = datetime.strptime(
        as_on_match.group(1).replace(", ", ",").replace(",", ", "), "%B %d, %Y"
    ).date()
    conclusion = _CONCLUSION.search(flat)
    if conclusion is None:
        raise ValueError(f"{source}: no security cover conclusion found")
    figures: dict[str, Decimal] = {}
    for value, kind in _RATIO.findall(conclusion.group(1)):
        figures.setdefault(kind.lower(), Decimal(value))
    return TrusteeCover(
        as_on=as_on,
        market=figures.get("market"),
        book=figures.get("book"),
        quote=conclusion.group(0),
        source=source,
    )


def parse_pdf(path: Path) -> TrusteeCover:
    pdf = pymupdf.open(path)  # type: ignore[no-untyped-call]
    text = "\n".join(pdf[i].get_text() for i in range(pdf.page_count))  # type: ignore[no-untyped-call]
    return parse_text(text, source=path.name)
