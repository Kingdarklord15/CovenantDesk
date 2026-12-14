"""Pick the pages of an offer document most likely to hold financial covenants.

Offer documents run to hundreds of pages, most of them risk factors, regulation and
financials. A small BM25 over page text with a fixed covenant vocabulary, plus a boost for a
"Financial Covenants" heading, narrows that to a handful of pages for the extractor.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence

_QUERY_TEXT = (
    "financial covenants covenant shall not exceed shall be maintained minimum maximum "
    "times net worth tangible capital adequacy crar tier gross net npa stage debt equity "
    "security cover asset cover tested quarterly"
)
QUERY = _QUERY_TEXT.split()
HEADINGS = ("financial covenant", "covenants of the issuer", "covenants")
_TOKEN = re.compile(r"[a-z]+")


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def score_pages(pages: Sequence[str], k1: float = 1.2, b: float = 0.75) -> list[float]:
    docs = [Counter(_tokens(p)) for p in pages]
    lengths = [sum(d.values()) for d in docs]
    avg = sum(lengths) / max(1, len(lengths))
    n = len(docs)
    df = Counter(t for d in docs for t in set(d))
    scores = []
    for d, length in zip(docs, lengths, strict=True):
        s = 0.0
        for t in set(QUERY):
            f = d.get(t, 0)
            if not f:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * length / max(avg, 1)))
        scores.append(s)
    for i, page in enumerate(pages):
        low = page.lower()
        if "financial covenant" in low:
            scores[i] *= 2.0
        # Numbered thresholds ("shall not exceed 5%", "4 times") are what we're after.
        hits = len(re.findall(r"(?:not exceed|at least|minimum|maximum)[^.]{0,40}\d", low))
        scores[i] += 0.5 * hits
    return scores


def top_pages(pages: Sequence[str], k: int = 6) -> list[int]:
    """1-based page numbers of the k best pages, best first; each followed by its next page
    when a covenant list runs over (the page after a hit is often its continuation)."""
    scores = score_pages(pages)
    ranked = sorted(range(len(pages)), key=lambda i: -scores[i])
    chosen: list[int] = []
    for i in ranked:
        if len(chosen) >= k:
            break
        if scores[i] <= 0:
            break
        for j in (i, i + 1):
            if j < len(pages) and j + 1 not in chosen and len(chosen) < k:
                chosen.append(j + 1)
    return chosen
