"""Run a quarter's sign-off. Pauses for your decision unless you pass one.

    uv run python scripts/signoff.py navi
    uv run python scripts/signoff.py muthoot --decision approve --reviewer Keshav \\
        --note "Cover 1.08x on the issuer's certificate; trustee copy pending."

Writes the audit log to results/audit/<issuer>.jsonl and the pack to results/reports/.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from langgraph.types import Command

from covenantdesk.audit.log import AuditLog
from covenantdesk.workflow.review import ISSUERS
from covenantdesk.workflow.signoff import build_graph

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("issuer", choices=sorted(ISSUERS))
    ap.add_argument("--decision", choices=["approve", "escalate", "clarify"])
    ap.add_argument("--reviewer", default="")
    ap.add_argument("--note", default="")
    args = ap.parse_args()

    graph = build_graph()
    config = {"configurable": {"thread_id": args.issuer}}
    audit = ROOT / "results" / "audit" / f"{args.issuer}.jsonl"
    out = graph.invoke(
        {
            "issuer_key": args.issuer,
            "results_dir": str(ROOT / "results"),
            "audit_path": str(audit),
            "out_dir": str(ROOT / "results" / "reports"),
        },
        config,
    )
    answer = {"decision": args.decision, "reviewer": args.reviewer, "note": args.note}
    while "__interrupt__" in out:
        payload = out["__interrupt__"][0].value
        if args.decision is None or payload.get("errors"):
            print(json.dumps(payload["summary"], indent=1))
            for e in payload.get("errors", []):
                print("!", e)
            if args.decision is not None and payload.get("errors"):
                raise SystemExit("decision refused: " + "; ".join(payload["errors"]))
            answer = {
                "decision": input("decision (approve/escalate/clarify): ").strip(),
                "reviewer": input("reviewer: ").strip(),
                "note": input("note: ").strip(),
            }
        out = graph.invoke(Command(resume=answer), config)
    print(f"status: {out['status']}")
    if out.get("query_letter"):
        print(out["query_letter"])
    print("reports:", *out["reports"], sep="\n  ")
    problems = AuditLog(audit).verify()
    print("audit log:", problems if problems else "intact")


if __name__ == "__main__":
    main()
