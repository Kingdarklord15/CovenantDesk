"""Shared pieces of covenant extraction: page text, the output record, quote checking.

Extraction turns an offer document into candidate covenants. Each candidate carries the page
and a verbatim quote, and a candidate whose quote isn't on that page is dropped: a model can
paraphrase or invent, the PDF can't. Thresholds must appear in the quote too.
"""

from __future__ import annotations

import re
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path

from pydantic import BaseModel, ConfigDict

# A metric key names *what* is tested; it maps to a formula in ``to_covenant``.
METRICS: dict[str, str] = {
    "crar": "capital adequacy ratio (CRAR / CAR)",
    "tier1": "Tier I capital ratio",
    "gnpa": "gross NPA / gross stage 3 ratio",
    "nnpa": "net NPA / net stage 3 ratio",
    "debt_tnw": "total debt to tangible net worth",
    "debt_equity": "debt to equity",
    "net_worth_min": "minimum net worth (an amount)",
    "gnpa_to_nw": "gross NPA amount to net worth",
    "security_cover": "security / asset cover",
    "dscr": "debt service coverage ratio",
    "alm": "asset-liability (ALM) mismatch",
    "concentration": "borrower or sector concentration",
    "other": "anything else",
}


class Extracted(BaseModel):
    model_config = ConfigDict(frozen=True)

    metric: str
    comparator: str | None = None  # "<=", ">=", "<", ">"
    threshold: Decimal | None = None
    threshold_kind: str | None = None  # "percent", "ratio", "amount"
    threshold_unit: str | None = None  # "crore", "lakh", "million" for amounts
    page: int
    quote: str
    method: str


def normalise(text: str) -> str:
    text = text.replace("\u200b", "").replace("\u00a0", " ")
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", text).strip()


def load_pages(path: Path, cache: Path | None = None) -> list[str]:
    """Normalised text of every page (index 0 = page 1). Needs the ``ocr`` extra.

    With ``cache``, the text is kept per file hash, so a long document is parsed once (and a
    model server running alongside doesn't have to share memory with the PDF parser).
    """
    import hashlib
    import json

    target = None
    if cache is not None:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        target = cache / f"pages_{digest}.json"
        if target.exists():
            return list(json.loads(target.read_text(encoding="utf-8")))
    import pymupdf

    pymupdf.TOOLS.mupdf_display_errors(False)  # type: ignore[no-untyped-call]
    pdf = pymupdf.open(path)  # type: ignore[no-untyped-call]
    pages = [
        normalise(pdf[i].get_text())  # type: ignore[no-untyped-call]
        for i in range(pdf.page_count)
    ]
    pdf.close()  # type: ignore[no-untyped-call]
    if target is not None:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(pages), encoding="utf-8")
    return pages


def verify_quote(quote: str, page_text: str) -> str | None:
    """The quote as it appears on the page, or None if it isn't there.

    Exact match after whitespace normalisation, else the best window that is at least 95%
    similar (OCR'd or re-typed punctuation), returned as the page's own text.
    """
    q = normalise(quote)
    if len(q) < 10:
        return None
    if q in page_text:
        return q
    lowered = page_text.lower()
    if q.lower() in lowered:
        start = lowered.index(q.lower())
        return page_text[start : start + len(q)]
    best, best_at = 0.0, -1
    n = len(q)
    anchor = q[: min(12, n)].lower()
    for i in (m.start() for m in re.finditer(re.escape(anchor[:6]), lowered)):
        ratio = SequenceMatcher(None, q.lower(), lowered[i : i + n]).ratio()
        if ratio > best:
            best, best_at = ratio, i
    if best < 0.95:
        return None
    # The page's version may be a few characters longer or shorter.
    length = max(
        range(max(10, n - 4), n + 5),
        key=lambda m: SequenceMatcher(None, q.lower(), lowered[best_at : best_at + m]).ratio(),
    )
    return page_text[best_at : best_at + length]


def number_in_quote(value: Decimal, quote: str) -> bool:
    """The threshold is written in the quote (as 20, 20.00, 1.10, 2,800 ...)."""
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", quote):
        try:
            if Decimal(m.group(0).replace(",", "")) == value:
                return True
        except ArithmeticError:
            continue
    return False
