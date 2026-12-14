from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("openpyxl")
pytest.importorskip("pymupdf")

from langgraph.types import Command

from covenantdesk.audit.log import AuditLog
from covenantdesk.workflow.signoff import build_graph

RESULTS = Path(__file__).resolve().parents[1] / "results"


def start(tmp_path: Path, issuer: str = "navi") -> tuple[Any, Any, Path]:
    graph = build_graph()
    config = {"configurable": {"thread_id": f"{issuer}-test"}}
    audit = tmp_path / "audit.jsonl"
    state = {
        "issuer_key": issuer,
        "results_dir": str(RESULTS),
        "audit_path": str(audit),
        "out_dir": str(tmp_path / "out"),
    }
    out = graph.invoke(state, config)
    assert "__interrupt__" in out  # paused for a person
    return graph, config, audit


def test_graph_pauses_and_refuses_bare_approval_of_red_items(tmp_path: Path) -> None:
    graph, config, audit = start(tmp_path)
    out = graph.invoke(
        Command(resume={"decision": "approve", "reviewer": "Keshav", "note": ""}), config
    )
    assert "__interrupt__" in out  # asked again
    payload = out["__interrupt__"][0].value
    assert any("needs a note" in e for e in payload["errors"])
    actions = [e["action"] for e in AuditLog(audit).entries()]
    assert "decision refused" in actions


def test_clarify_drafts_a_letter_and_builds_the_pack(tmp_path: Path) -> None:
    graph, config, audit = start(tmp_path)
    out = graph.invoke(
        Command(resume={"decision": "clarify", "reviewer": "Keshav", "note": "Need TNW."}),
        config,
    )
    assert out["status"] == "awaiting_issuer"
    assert "Navi Finserv" in out["query_letter"]
    files = [Path(p) for p in out["reports"]]
    assert {p.suffix for p in files} == {".xlsx", ".pdf"} and all(p.exists() for p in files)
    log = AuditLog(audit)
    assert log.verify() == []
    assert [e["action"] for e in log.entries()][-1] == "built report pack"


def test_approval_with_a_note_signs_off(tmp_path: Path) -> None:
    graph, config, _ = start(tmp_path, "muthoot")
    out = graph.invoke(
        Command(
            resume={
                "decision": "approve",
                "reviewer": "Keshav",
                "note": "Cover 1.08x on issuer's certificate; trustee copy pending.",
            }
        ),
        config,
    )
    assert out["status"] == "signed_off"
