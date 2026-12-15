"""Three ways to explain a tie-out break, on the same synthetic cases.

* playbook  - deterministic search over every hypothesis (recon.playbook)
* unscoped  - an LLM sees all the figures and names a cause in one shot (no tools, no check)
* scoped    - the LLM tests hypotheses with read-only tools; a verifier accepts a conclusion
              only if a tool result reproduced it (recon.investigator), max 12 calls

Cases: PER_KIND (default 2) per planted error kind that produces a break, fixed seeds. The right
answer for a typo or a compound error is "unexplained".

    COVENANTDESK_LLM=openai-compatible:http://127.0.0.1:8080/v1|qwen2.5-3b \\
        uv run python scripts/eval_investigator.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from covenantdesk.env.synthetic import REPORTED_QUARTERS, Planted, make_case
from covenantdesk.llm.client import CachedLLM, LLMError, from_env
from covenantdesk.recon.investigator import Workbench, investigate, investigate_unscoped
from covenantdesk.recon.playbook import explain_break
from covenantdesk.recon.tieout import tie

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results"
KINDS = [k for k in Planted if k is not Planted.CLEAN]
PER_KIND = int(os.environ.get("PER_KIND", "2"))


def expected(planted: Planted) -> str:
    return "unexplained" if planted in {Planted.TYPO, Planted.COMPOUND} else planted.value


def cases() -> list[tuple[Any, Any]]:
    out = []
    for k in KINDS:
        seed, found = 1000, 0
        while found < PER_KIND:
            case = make_case(seed, k)
            seed += 1
            wb = None
            for q in REPORTED_QUARTERS:
                ours = Workbench(case.covenant, case.history, case.reported, case.decimals, q)
                value = ours._value(case.covenant, q)
                if tie("x", q, value, case.reported[q], case.decimals).is_break:
                    wb = ours
                    break
            if wb is not None:
                out.append((case, wb))
                found += 1
    return out


def _ping(llm: object) -> None:
    """Fail fast if the model server isn't answering, rather than scoring errors as results."""
    try:
        llm.complete([{"role": "user", "content": "Reply OK."}], max_tokens=3)  # type: ignore[attr-defined]
    except LLMError as e:
        sys.exit(f"model server not reachable: {e}")


def main() -> None:
    try:
        llm = CachedLLM(from_env(), ROOT / "data" / "processed" / "llm_cache")
        _ping(llm.inner)
    except LLMError as e:
        sys.exit(f"needs an LLM: {e}")
    rows: list[dict[str, Any]] = []
    for case, bench in cases():
        want = expected(case.planted)
        causes = explain_break(case.covenant, case.history, case.reported, bench.at,
                               case.decimals)  # fmt: skip
        playbook = causes[0].kind.value if causes else "unexplained"
        start = time.monotonic()
        before = len(llm.calls)
        unscoped = investigate_unscoped(llm, bench)
        t_unscoped = time.monotonic() - start
        fresh = Workbench(case.covenant, case.history, case.reported, case.decimals, bench.at)
        start = time.monotonic()
        scoped = investigate(llm, fresh)
        t_scoped = time.monotonic() - start
        tokens = sum(c.prompt_tokens + c.completion_tokens for c in llm.calls[before:])
        if any(("error" in t and "8080" in str(t["error"])) or "Connection" in str(t.get("error", ""))
               for t in scoped.transcript):  # fmt: skip
            sys.exit(f"model server failed during case {case.seed}; no results written")
        rows.append({
            "seed": case.seed, "planted": case.planted.value, "expected": want,
            "playbook": playbook, "unscoped": unscoped.label, "scoped": scoped.label,
            "scoped_calls": scoped.calls, "scoped_rejected": scoped.rejected_conclusions,
            "scoped_gave_up": scoped.gave_up, "seconds_unscoped": round(t_unscoped, 1),
            "seconds_scoped": round(t_scoped, 1), "tokens": tokens,
            "transcript": scoped.transcript,
        })  # fmt: skip
        print(f"{case.planted.value:14} want={want:13} playbook={playbook:13} "
              f"unscoped={unscoped.label:13} scoped={scoped.label:13} calls={scoped.calls}",
              flush=True)  # fmt: skip

    def summary(key: str) -> dict[str, Any]:
        right = sum(r[key] == r["expected"] for r in rows)
        wrong = sum(r[key] not in {r["expected"], "unexplained"} for r in rows)
        return {"accuracy": round(right / len(rows), 3),
                "confidently_wrong": round(wrong / len(rows), 3),
                "unexplained_when_explainable": sum(
                    r[key] == "unexplained" and r["expected"] != "unexplained" for r in rows)}  # fmt: skip

    result = {
        "model": llm.name,
        "cases": len(rows),
        "playbook": summary("playbook"),
        "unscoped": summary("unscoped"),
        "scoped": summary("scoped"),
        "scoped_mean_calls": round(sum(r["scoped_calls"] for r in rows) / len(rows), 2),
        "scoped_rejected_conclusions": sum(r["scoped_rejected"] for r in rows),
        "scoped_budget_exhausted": sum(r["scoped_gave_up"] for r in rows),
        "mean_seconds_scoped": round(sum(r["seconds_scoped"] for r in rows) / len(rows), 1),
        "by_kind": {
            k: dict(Counter((r["playbook"] == r["expected"], r["unscoped"] == r["expected"],
                             r["scoped"] == r["expected"]) for r in rows if r["planted"] == k))
            for k in dict.fromkeys(r["planted"] for r in rows)
        },
    }  # fmt: skip
    result["by_kind"] = {
        k: {"playbook": sum(r["playbook"] == r["expected"] for r in rows if r["planted"] == k),
            "unscoped": sum(r["unscoped"] == r["expected"] for r in rows if r["planted"] == k),
            "scoped": sum(r["scoped"] == r["expected"] for r in rows if r["planted"] == k)}
        for k in dict.fromkeys(r["planted"] for r in rows)
    }  # fmt: skip
    OUT.mkdir(exist_ok=True)
    slug = llm.name.replace(":", "-").replace("/", "-")
    (OUT / f"investigator_{slug}.json").write_text(json.dumps({"summary": result, "cases": rows},
                                                      indent=1) + "\n")  # fmt: skip
    md = [
        "# Explaining breaks: playbook vs LLM (unscoped) vs LLM (scoped tools + verifier)",
        "",
        f"Model: `{llm.name}` (local, CPU). {len(rows)} synthetic cases, {PER_KIND} per "
        "planted error kind. Generated by `scripts/eval_investigator.py`.",
        "",
        "| Method | Accuracy | Confidently wrong | Gave up on an explainable case |",
        "|---|---|---|---|",
    ]
    for key in ("playbook", "unscoped", "scoped"):
        s = result[key]
        md.append(f"| {key} | {s['accuracy']:.0%} | {s['confidently_wrong']:.0%} | "
                  f"{s['unexplained_when_explainable']} |")  # fmt: skip
    md += [
        "",
        f"Scoped: {result['scoped_mean_calls']} model calls per case on average, "
        f"{result['scoped_rejected_conclusions']} conclusions rejected by the verifier, "
        f"{result['scoped_budget_exhausted']} cases ran out of budget; "
        f"{result['mean_seconds_scoped']}s per case on 2 CPU cores.",
        "",
        f"Correct answers by planted kind (of {PER_KIND}):",
        "",
        "| Planted | Playbook | Unscoped | Scoped |",
        "|---|---|---|---|",
    ]
    for k, v in result["by_kind"].items():
        md.append(f"| {k} | {v['playbook']} | {v['unscoped']} | {v['scoped']} |")
    md += [
        "",
        "The verifier is why the scoped agent can't be confidently wrong about a cause it "
        "never reproduced; what it can still do is give up too early.",
    ]
    (OUT / f"investigator_{slug}.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
