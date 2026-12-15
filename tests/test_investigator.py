import json

from covenantdesk.env.synthetic import REPORTED_QUARTERS, Planted, make_case
from covenantdesk.llm.client import FakeLLM
from covenantdesk.recon.investigator import Workbench, investigate, investigate_unscoped
from covenantdesk.recon.tieout import tie


def bench_for(kind: Planted, seed: int = 7) -> Workbench:
    case = make_case(seed, kind)
    for q in REPORTED_QUARTERS:
        wb = Workbench(case.covenant, case.history, case.reported, case.decimals, q)
        if tie("x", q, wb._value(case.covenant, q), case.reported[q], case.decimals).is_break:
            return wb
    raise AssertionError("planted case has no break")


def step(tool: str, **args: str) -> str:
    base = {"tool": tool, "term": "", "variant": "", "measurement": "", "basis": "", "kind": ""}
    return json.dumps({**base, **args})


def test_verified_conclusion_is_accepted() -> None:
    wb = bench_for(Planted.STALE_QUARTER)
    llm = FakeLLM([step("try_stale_quarter"), step("conclude", kind="stale_quarter")])
    result = investigate(llm, wb)
    assert result.label == "stale_quarter" and result.verified
    assert result.calls == 2 and result.rejected_conclusions == 0


def test_unverified_conclusion_is_rejected_with_feedback() -> None:
    wb = bench_for(Planted.TYPO)
    llm = FakeLLM(
        [
            step("try_rounding"),
            step("conclude", kind="definition"),  # never reproduced: verifier says no
            step("conclude", kind="unexplained"),
        ]
    )
    result = investigate(llm, wb)
    assert result.label == "unexplained"
    assert result.rejected_conclusions == 1


def test_budget_is_enforced() -> None:
    wb = bench_for(Planted.TYPO)
    llm = FakeLLM(lambda _messages: step("try_rounding"))
    result = investigate(llm, wb, max_calls=4)
    assert result.gave_up and len(llm.calls) == 4 and result.label == "unexplained"


def test_tools_report_errors_instead_of_raising() -> None:
    wb = bench_for(Planted.DEFINITION)
    assert "error" in wb.call("try_definition", {"term": "nope", "variant": "debt.gross"})
    assert "error" in wb.call("try_measurement", {"measurement": "weekly"})
    assert "error" in wb.call("drop_table", {})


def test_definition_tool_finds_the_planted_variant() -> None:
    wb = bench_for(Planted.DEFINITION)
    desc = wb.describe()
    hits = [
        (term, alt)
        for term in desc["terms"]
        for alt in wb.list_variants(term)["alternatives"]
        if wb.try_definition(term, alt)["reproduces_every_quarter"]
    ]
    assert hits and "definition" in wb.reproduced


def test_unscoped_takes_the_models_word() -> None:
    wb = bench_for(Planted.TYPO)
    llm = FakeLLM([json.dumps({"kind": "basis", "explanation": "looks consolidated"})])
    result = investigate_unscoped(llm, wb)
    assert result.label == "basis" and not result.verified  # nothing checks it


def test_variant_name_without_its_family_prefix_is_accepted() -> None:
    wb = bench_for(Planted.DEFINITION)
    term = next(iter(wb.describe()["terms"]))
    full = next(iter(wb.list_variants(term)["alternatives"]))
    short = full.split(".", 1)[1]
    assert "error" not in wb.try_definition(term, short)
