"""Score covenant extraction against reviewed gold sets.

Gold:
* Navi Finserv IM (INE342T07627): the 11 covenants in data/covenants/, reviewed by the author.
* Muthoot Finance draft shelf prospectus (2024): no numeric covenants of its own (they are in
  each tranche's term sheet). Its many quoted RBI requirements are hard negatives: anything
  extracted from it is a false positive.

Methods:
* regex (all pages)        - rules over the whole document
* regex (retrieved pages)  - rules over the top-k BM25 pages
* llm (retrieved pages)    - the model reads the same pages; quotes verified; needs
                             COVENANTDESK_LLM (see covenantdesk.llm.client)

A prediction matches a gold covenant when the metric is the same (one-to-one, threshold used
to break ties). "Exact" additionally needs the same comparator and threshold.

    uv run python scripts/eval_extraction.py            # regex only
    COVENANTDESK_LLM=ollama:qwen2.5:3b uv run python scripts/eval_extraction.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from covenantdesk.extract import llm_extract, regex_baseline, retrieve
from covenantdesk.extract.common import Extracted, load_pages
from covenantdesk.llm.client import CachedLLM, LLMError, from_env

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results"
K = 6


@dataclass(frozen=True)
class Gold:
    metric: str
    comparator: str | None
    threshold: Decimal | None
    page: int


def navi_gold() -> list[Gold]:
    raw = json.loads((ROOT / "data/covenants/navi_INE342T07627.json").read_text())
    return [
        Gold(
            c["metric"],
            c.get("comparator"),
            Decimal(c["threshold"]) if c.get("threshold") else None,
            c["source"]["page"],
        )
        for c in raw["covenants"]
    ]


DOCS: list[tuple[str, Path, list[Gold]]] = [
    ("Navi Finserv IM", ROOT / "data/raw/navi/offer/im_INE342T07627.pdf", navi_gold()),
    (
        "Muthoot shelf prospectus",
        ROOT / "data/raw/muthoot/offer/draft_shelf_prospectus_2024-03-19.pdf",
        [],
    ),
]


def score(pred: list[Extracted], gold: list[Gold]) -> dict[str, Any]:
    """One-to-one matching: exact (metric + threshold) pairs first, then metric only."""
    free_gold = set(range(len(gold)))
    pairs: dict[int, int] = {}  # prediction index -> gold index
    for exact_pass in (True, False):
        for pi, p in enumerate(pred):
            if pi in pairs:
                continue
            for gi in sorted(free_gold):
                g = gold[gi]
                if g.metric == p.metric and (not exact_pass or g.threshold == p.threshold):
                    pairs[pi] = gi
                    free_gold.discard(gi)
                    break
    exact = sum(
        gold[gi].threshold == pred[pi].threshold
        and (gold[gi].comparator or None) == (pred[pi].comparator or None)
        for pi, gi in pairs.items()
    )
    matched = len(pairs)
    return {
        "predicted": len(pred),
        "gold": len(gold),
        "matched": matched,
        "exact": exact,
        "precision": round(matched / len(pred), 3) if pred else None,
        "recall": round(matched / len(gold), 3) if gold else None,
        "false_positives": [
            f"p{p.page} {p.metric} {p.comparator} {p.threshold}"
            for pi, p in enumerate(pred)
            if pi not in pairs
        ],
        "missed": [f"{gold[i].metric} {gold[i].threshold}" for i in sorted(free_gold)],
    }


def _ping(llm: object) -> None:
    """Fail fast if the model server isn't answering, rather than scoring errors as results."""
    try:
        llm.complete([{"role": "user", "content": "Reply OK."}], max_tokens=3)  # type: ignore[attr-defined]
    except LLMError as e:
        sys.exit(f"model server not reachable: {e}")


def main() -> None:
    llm = None
    if os.environ.get("COVENANTDESK_LLM"):
        try:
            llm = CachedLLM(from_env(), ROOT / "data" / "processed" / "llm_cache")
            _ping(llm.inner)
        except LLMError as e:
            print(f"LLM disabled: {e}", file=sys.stderr)
    rows: list[dict[str, Any]] = []
    for name, path, gold in DOCS:
        if not path.exists():
            print(f"skip {name}: {path} not downloaded", file=sys.stderr)
            continue
        pages = load_pages(path)
        top = retrieve.top_pages(pages, K)
        gold_pages = sorted({g.page for g in gold})
        recall_at_k = (
            round(sum(p in top for p in gold_pages) / len(gold_pages), 3) if gold_pages else None
        )
        runs: list[tuple[str, list[Extracted], dict[str, Any]]] = [
            ("regex (all pages)", regex_baseline.extract(pages), {}),
            ("regex (retrieved pages)", regex_baseline.extract(pages, top), {}),
        ]
        if llm is not None:
            start = time.monotonic()
            calls_before = len(llm.calls)
            result = llm_extract.extract(llm, pages, top)
            calls = llm.calls[calls_before:]
            runs.append(
                (
                    f"llm {llm.name} (retrieved pages)",
                    result.extracted,
                    {
                        "calls": len(calls),
                        "seconds": round(time.monotonic() - start, 1),
                        "prompt_tokens": sum(c.prompt_tokens for c in calls),
                        "completion_tokens": sum(c.completion_tokens for c in calls),
                        "rejected": [f"p{r.page}: {r.reason}" for r in result.rejected],
                        "repaired_quotes": result.repaired_quotes,
                        "fields_from_quote": result.fields_from_quote,
                        "errors": result.errors,
                        "extracted": [e.model_dump(mode="json") for e in result.extracted],
                    },
                )
            )
        for method, pred, extra in runs:
            rows.append(
                {
                    "document": name,
                    "pages": len(pages),
                    "retrieved": top,
                    "retrieval_recall_at_k": recall_at_k,
                    "method": method,
                    **score(pred, gold),
                    **extra,
                }
            )

    OUT.mkdir(exist_ok=True)
    previous: list[dict[str, Any]] = []
    target = OUT / "extraction.json"
    if target.exists():
        # Keep earlier LLM runs of other models (CI has no model); regex rows are recomputed.
        current = f"llm {llm.name} " if llm is not None else None
        previous = [
            r
            for r in json.loads(target.read_text())
            if r["method"].startswith("llm")
            and (current is None or not r["method"].startswith(current))
        ]
    rows += previous
    target.write_text(json.dumps(rows, indent=1) + "\n")

    md = [
        "# Covenant extraction",
        "",
        "Generated by `scripts/eval_extraction.py`. Gold sets are reviewed by the author; "
        "Muthoot's shelf prospectus has no covenants of its own, so everything extracted from "
        "it is a false positive (mostly quoted RBI rules).",
        "",
        f"Retrieval: BM25 over pages, top {K}.",
        "",
        "| Document | Method | Predicted | Matched | Exact | Precision | Recall | Calls | Seconds |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        md.append(
            f"| {r['document']} | {r['method']} | {r['predicted']} | {r['matched']} | "
            f"{r['exact']} | {r['precision'] if r['precision'] is not None else '–'} | "
            f"{r['recall'] if r['recall'] is not None else '–'} | {r.get('calls', 0)} | "
            f"{r.get('seconds', 0)} |"
        )
    md += ["", "Retrieval recall@k (gold pages among retrieved):", ""]
    for name in dict.fromkeys(r["document"] for r in rows):
        r0 = next(r for r in rows if r["document"] == name)
        md.append(f"- {name}: {r0['retrieval_recall_at_k']} (pages {r0['retrieved']})")
    md += ["", "False positives and misses:", ""]
    for r in rows:
        if r["false_positives"] or r["missed"]:
            md.append(f"- **{r['document']} / {r['method']}**")
            md += [f"  - false positive: {x}" for x in r["false_positives"]]
            md += [f"  - missed: {x}" for x in r["missed"]]
            md += [f"  - rejected by verifier: {x}" for x in r.get("rejected", [])]
    (OUT / "extraction.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
