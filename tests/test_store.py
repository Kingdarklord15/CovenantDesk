from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from covenantdesk.store.db import engine, history, init_db, record_signoff, save_run


def test_run_and_signoff_round_trip(tmp_path: Path) -> None:
    eng = engine(f"sqlite:///{tmp_path / 'db.sqlite'}")
    init_db(eng)
    tests: list[dict[str, Any]] = [
        {
            "covenant": "x-crar",
            "date": "2026-09-30",
            "status": "pass",
            "value": "0.25",
            "headroom": "0.25",
            "note": "",
        },
        {
            "covenant": "x-tnw",
            "date": "2026-09-30",
            "status": "cannot_test",
            "value": None,
            "headroom": None,
            "note": "missing equity_investments",
        },
    ]
    ties: list[dict[str, Any]] = [
        {
            "figure": "de",
            "date": "2026-09-30",
            "ours": "3.19",
            "theirs": "3.19",
            "status": "match",
            "explanation": "",
        }
    ]
    run_id = save_run(eng, "X Ltd", "2026-09-30", "ab" * 32, tests, ties)
    record_signoff(eng, run_id, "escalated", "Keshav", "TNW untestable", "cd" * 32)
    [h] = history(eng, "X Ltd")
    assert h["tests"] == 2 and h["cannot_test"] == 1 and h["tieout_breaks"] == 0
    assert h["decision"] == "escalated" and h["audit_head"] == "cd" * 32


def test_signoff_graph_writes_to_the_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("langgraph")
    from langgraph.types import Command

    from covenantdesk.workflow.signoff import build_graph

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'db.sqlite'}")
    results = Path(__file__).resolve().parents[1] / "results"
    graph = build_graph()
    config = {"configurable": {"thread_id": "db-test"}}
    graph.invoke(
        {
            "issuer_key": "ugro",
            "results_dir": str(results),
            "audit_path": str(tmp_path / "a.jsonl"),
            "out_dir": str(tmp_path / "o"),
        },
        config,
    )
    out = graph.invoke(
        Command(resume={"decision": "clarify", "reviewer": "K", "note": "n"}), config
    )
    assert out["run_id"] == 1
    [h] = history(engine(), "UGRO Capital")
    assert h["decision"] == "awaiting_issuer" and h["tests"] > 0
