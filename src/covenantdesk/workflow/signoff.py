"""Quarter sign-off as a LangGraph graph that stops for a person.

    assemble -> triage -> review (interrupt) -> approve | escalate | clarify -> report

The graph never decides on its own. It assembles the pack, works out what a sign-off would
need (a note for every red item), then pauses at ``review`` until a reviewer resumes it with
a decision. A decision that breaks the rules (approving red items without a note) is refused
and the graph asks again. Every step is written to the hash-chained audit log, including the
fingerprint of exactly what the reviewer was shown.

Requires the ``workflow`` extra (langgraph).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from covenantdesk.audit.log import AuditLog
from covenantdesk.workflow.review import Review, load_review

Decision = Literal["approve", "escalate", "clarify"]


class State(TypedDict, total=False):
    issuer_key: str
    results_dir: str
    audit_path: str
    out_dir: str
    summary: dict[str, Any]
    requirements: list[str]
    decision: str
    reviewer: str
    note: str
    status: str
    query_letter: str
    reports: list[str]
    run_id: int | None
    errors: list[str]


def _review(state: State) -> Review:
    return load_review(state["issuer_key"], Path(state["results_dir"]))


def _log(state: State) -> AuditLog:
    return AuditLog(Path(state["audit_path"]))


def assemble(state: State) -> dict[str, Any]:
    review = _review(state)
    summary = review.summary()
    _log(state).append(
        "system",
        "assembled review pack",
        issuer=review.issuer,
        as_of=review.as_of,
        red=len(review.red),
        amber=len(review.amber),
        pack_sha256=summary["pack_sha256"],
    )
    return {"summary": summary, "errors": []}


def triage(state: State) -> dict[str, Any]:
    s = state["summary"]
    needs = []
    if s["red"]:
        needs.append("approval needs a note covering every red item (or escalate)")
    if s["tieout_breaks"]:
        needs.append("tie-out breaks must be explained in the note or clarified with the issuer")
    if not needs:
        needs.append("no red items: approval may proceed")
    _log(state).append("system", "triaged", requirements=needs)
    return {"requirements": needs}


def review(state: State) -> Command[Literal["approve", "escalate", "clarify", "review"]]:
    answer = interrupt(
        {
            "summary": state["summary"],
            "requirements": state["requirements"],
            "errors": state.get("errors", []),
            "choices": ["approve", "escalate", "clarify"],
        }
    )
    decision = str(answer.get("decision", ""))
    reviewer = str(answer.get("reviewer", "")).strip()
    note = str(answer.get("note", "")).strip()
    errors = []
    if decision not in {"approve", "escalate", "clarify"}:
        errors.append(f"unknown decision {decision!r}")
    if not reviewer:
        errors.append("reviewer name is required")
    flagged = state["summary"]["red"] or state["summary"]["tieout_breaks"]
    if decision == "approve" and flagged and len(note) < 20:
        errors.append("approving with red items or breaks needs a note (20+ characters)")
    log = _log(state)
    if errors:
        log.append(reviewer or "unknown", "decision refused", decision=decision, errors=errors)
        return Command(goto="review", update={"errors": errors})
    log.append(
        reviewer,
        f"decided: {decision}",
        note=note,
        pack_sha256=state["summary"]["pack_sha256"],
    )
    return Command(
        goto=decision,  # type: ignore[arg-type]
        update={"decision": decision, "reviewer": reviewer, "note": note, "errors": []},
    )


def approve(state: State) -> dict[str, Any]:
    _log(state).append(state["reviewer"], "signed off", note=state.get("note", ""))
    return {"status": "signed_off"}


def escalate(state: State) -> dict[str, Any]:
    s = state["summary"]
    _log(state).append(
        state["reviewer"],
        "escalated - potential breach requires trustee review",
        items=s["red"],
        note=state.get("note", ""),
    )
    return {"status": "escalated"}


def clarify(state: State) -> dict[str, Any]:
    s = state["summary"]
    lines = [
        f"To: {s['issuer']} - Compliance / Investor Relations",
        f"Re: Covenant compliance for the quarter ended {s['as_of']}",
        "",
        "In reviewing your filings for this quarter we could not confirm the following and "
        "would be grateful for the supporting figures or an explanation:",
        "",
    ]
    n = 1
    for item in s["red"] + s["amber"]:
        lines.append(f"{n}. {item}")
        n += 1
    for t in s["tieout_breaks"]:
        lines.append(
            f"{n}. {t['figure']} at {t['date']}: we compute {t['ours']} against your "
            f"{t['theirs']}. {t.get('explanation', '')}".strip()
        )
        n += 1
    for f in s["findings"]:
        lines.append(f"{n}. {f}")
        n += 1
    if state.get("note"):
        lines += ["", f"Reviewer's note: {state['note']}"]
    lines += ["", f"Reviewer: {state['reviewer']}"]
    letter = "\n".join(lines)
    _log(state).append(state["reviewer"], "drafted clarification request", items=n - 1)
    return {"status": "awaiting_issuer", "query_letter": letter}


def report(state: State) -> dict[str, Any]:
    from covenantdesk.report.pack import build_pack

    log = _log(state)
    paths = build_pack(
        _review(state),
        decision=state.get("status", ""),
        reviewer=state.get("reviewer", ""),
        note=state.get("note", ""),
        audit=log,
        out_dir=Path(state["out_dir"]),
        query_letter=state.get("query_letter"),
    )
    log.append("system", "built report pack", files=[p.name for p in paths], head=log.head())
    run_id = _store(state, log.head())
    return {"reports": [str(p) for p in paths], "run_id": run_id}


def _store(state: State, audit_head: str) -> int | None:
    """Save the run and the decision to the database, when the ``db`` extra is installed."""
    try:
        from covenantdesk.store.db import engine, init_db, record_signoff, save_run
    except ImportError:
        return None
    review = _review(state)
    eng = engine()
    init_db(eng)
    run_id = save_run(eng, review.issuer, review.as_of, review.digest(), review.tests,
                      review.tieout)  # fmt: skip
    record_signoff(eng, run_id, state.get("status", ""), state.get("reviewer", ""),
                   state.get("note", ""), audit_head)  # fmt: skip
    return run_id


def build_graph(checkpointer: Any | None = None) -> Any:
    g = StateGraph(State)
    g.add_node("assemble", assemble)
    g.add_node("triage", triage)
    g.add_node("review", review)
    g.add_node("approve", approve)
    g.add_node("escalate", escalate)
    g.add_node("clarify", clarify)
    g.add_node("report", report)
    g.add_edge(START, "assemble")
    g.add_edge("assemble", "triage")
    g.add_edge("triage", "review")
    for end in ("approve", "escalate", "clarify"):
        g.add_edge(end, "report")
    g.add_edge("report", END)
    return g.compile(checkpointer=checkpointer or InMemorySaver())
