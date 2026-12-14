"""LLM covenant extraction: read retrieved pages, return covenants with verbatim quotes.

The model only *reads*. Its output is parsed against a schema, every quote is checked against
the page, and a threshold that isn't written in its own quote is rejected. What survives is a
draft for a person to review, never a covenant the engine tests unreviewed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from covenantdesk.extract.common import METRICS, Extracted, number_in_quote, verify_quote
from covenantdesk.extract.regex_baseline import clauses, parse_terms
from covenantdesk.llm.client import LLM, LLMError, parse_json

SYSTEM = """You extract financial covenants from Indian debenture offer documents.

A covenant is an obligation THIS ISSUER accepts towards its debenture holders, e.g. "Gross NPA
shall not exceed 5%", "Minimum net worth of INR 500 crore", "security cover of 1.10x".

Do NOT extract:
- regulatory requirements quoted for context ("RBI requires NBFCs to maintain CRAR of 15%"),
- the issuer's actual reported figures ("our CRAR was 24.3% as of March 31"),
- risk factors, definitions, or events of default without a numeric test.

For each covenant give:
- metric: one of {metrics}
- comparator: "<=" for a ceiling (not exceed, maximum), ">=" for a floor (minimum, at least);
- threshold: the number as written (e.g. "5", "1.10", "2800");
- threshold_kind: "percent", "ratio" (times / x) or "amount";
- threshold_unit: "crore", "lakh" or "million" for amounts, otherwise "";
- quote: the shortest exact sentence or list item from the page that states it, copied
  character for character.
Use "" for anything the text doesn't state. Return {{"covenants": []}} if the page has none."""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "covenants": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "metric": {"type": "string", "enum": list(METRICS)},
                    "comparator": {"type": "string", "enum": ["<=", ">=", "<", ">", ""]},
                    "threshold": {"type": "string"},
                    "threshold_kind": {
                        "type": "string",
                        "enum": ["percent", "ratio", "amount", ""],
                    },
                    "threshold_unit": {"type": "string", "enum": ["crore", "lakh", "million", ""]},
                    "quote": {"type": "string"},
                },
                "required": [
                    "metric",
                    "comparator",
                    "threshold",
                    "threshold_kind",
                    "threshold_unit",
                    "quote",
                ],
                "additionalProperties": False,
            },
        }
    },
    "required": ["covenants"],
    "additionalProperties": False,
}


@dataclass
class Rejection:
    page: int
    reason: str
    item: dict[str, Any]


@dataclass
class Result:
    extracted: list[Extracted] = field(default_factory=list)
    rejected: list[Rejection] = field(default_factory=list)
    repaired_quotes: int = 0
    fields_from_quote: int = 0
    errors: list[str] = field(default_factory=list)


def _decimal(text: str) -> Decimal | None:
    try:
        return Decimal(text.replace(",", "").strip()) if text.strip() else None
    except InvalidOperation:
        return None


def extract_page(
    llm: LLM, page_text: str, page: int, result: Result, max_chars: int = 7000
) -> None:
    messages = [
        {"role": "system", "content": SYSTEM.format(metrics=", ".join(METRICS))},
        {"role": "user", "content": f"Page {page}:\n\n{page_text[:max_chars]}"},
    ]
    try:
        reply = llm.complete(messages, schema=SCHEMA, max_tokens=900)
        items = parse_json(reply).get("covenants", [])
    except (LLMError, ValueError, AttributeError) as e:
        result.errors.append(f"p{page}: {e}")
        return
    for item in items:
        if not isinstance(item, dict):
            continue
        quote = verify_quote(str(item.get("quote", "")), page_text)
        if quote is None:
            result.rejected.append(Rejection(page, "quote not on page", item))
            continue
        if normalised_differs(quote, str(item.get("quote", ""))):
            result.repaired_quotes += 1
        threshold = _decimal(str(item.get("threshold", "")))
        if threshold is not None and not number_in_quote(threshold, quote):
            result.rejected.append(Rejection(page, "threshold not in quote", item))
            continue
        metric = str(item.get("metric", "other"))
        metric = metric if metric in METRICS else "other"
        comparator = str(item.get("comparator") or "") or None
        kind = str(item.get("threshold_kind") or "") or None
        unit = str(item.get("threshold_unit") or "") or None
        # The model picks the clause and the metric; the numbers come from the verified
        # quote by rule where the rule can read them ("AI reads, code computes").
        parsed = parse_terms(_clause_for(quote, threshold), metric)
        if parsed is not None:
            comparator, threshold, kind, unit = parsed
            result.fields_from_quote += 1
        result.extracted.append(
            Extracted(
                metric=metric,
                comparator=comparator,
                threshold=threshold,
                threshold_kind=kind,
                threshold_unit=unit,
                page=page,
                quote=quote,
                method=f"llm:{llm.name}",
            )
        )


def _clause_for(quote: str, threshold: Decimal | None) -> str:
    """The clause of a long quote that holds the threshold (or the first clause)."""
    parts = clauses(quote) or [quote]
    if threshold is not None:
        for part in parts:
            if number_in_quote(threshold, part):
                return part
    return parts[0]


def normalised_differs(a: str, b: str) -> bool:
    return " ".join(a.split()).lower() != " ".join(b.split()).lower()


def chunks(text: str, size: int = 1600, overlap: int = 200) -> list[str]:
    """Split a page into windows that end at a sentence or list-item boundary.

    Small models stop after the first few covenants of a long page; a window with three or
    four clauses gets read in full. Windows overlap so a clause cut at a boundary is whole in
    one of them.
    """
    if len(text) <= size:
        return [text]
    out, start = [], 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            cut = max(text.rfind(". ", start, end), text.rfind(") ", start + size // 2, end))
            end = cut + 1 if cut > start + size // 2 else end
        out.append(text[start:end])
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return out


def extract(llm: LLM, pages: list[str], page_numbers: list[int], chunk: int = 1600) -> Result:
    result = Result()
    for n in page_numbers:
        for window in chunks(pages[n - 1], chunk):
            part = Result()
            extract_page(llm, window, n, part)
            result.rejected += part.rejected
            result.errors += part.errors
            result.repaired_quotes += part.repaired_quotes
            result.fields_from_quote += part.fields_from_quote
            for e in part.extracted:
                # Quotes were verified against the window, which is part of the page.
                key = (e.metric, e.threshold, e.page)
                if not any((x.metric, x.threshold, x.page) == key for x in result.extracted):
                    result.extracted.append(e)
    return result
