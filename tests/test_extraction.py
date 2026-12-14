import json
from decimal import Decimal

import pytest

from covenantdesk.extract import llm_extract, regex_baseline, retrieve
from covenantdesk.extract.common import normalise, number_in_quote, verify_quote
from covenantdesk.llm.client import FakeLLM, LLMError, from_env, parse_json

PAGE = normalise(
    """Financial Covenants 1)​ The capital adequacy ratio (as defined in NBFC Regulations)
    shall be 20% and Tier I CAR shall be ≥18%, as per RBI regulations 2)​ Gross NPA shall
    not exceed 5% (Five Percent). 3)​ Net NPA net shall not exceed 3% (Three Percent).
    4) Total Debt to Tangible Net worth shall not exceed 4 times. 6) Minimum standalone net
    worth of INR 2800 Crs"""
)
REGULATION = normalise(
    """Capital Adequacy Norms. Every systemically important ND-NBFC should maintain a minimum
    capital ratio consisting of Tier I and Tier II capital which shall not be less than 15%
    of its aggregate risk weighted assets."""
)


def test_verify_quote_exact_and_whitespace() -> None:
    assert verify_quote("Gross NPA shall  not exceed 5%", PAGE) == "Gross NPA shall not exceed 5%"


def test_verify_quote_rejects_paraphrase() -> None:
    assert verify_quote("Gross non-performing assets must stay under 5%", PAGE) is None
    assert verify_quote("short", PAGE) is None


def test_verify_quote_repairs_a_small_typo() -> None:
    got = verify_quote("Total Debt to Tangible Networth shall not exceed 4 times.", PAGE)
    assert got == "Total Debt to Tangible Net worth shall not exceed 4 times."


@pytest.mark.parametrize(
    ("value", "quote", "ok"),
    [
        (Decimal(2800), "Minimum net worth of INR 2,800 Crs", True),
        (Decimal("1.10"), "Minimum Security Cover 1.10x", True),
        (Decimal("1.1"), "Minimum Security Cover 1.10x", True),
        (Decimal(5), "shall not exceed 4 times", False),
    ],
)
def test_number_in_quote(value: Decimal, quote: str, ok: bool) -> None:
    assert number_in_quote(value, quote) is ok


def test_regex_baseline_finds_the_covenant_list() -> None:
    found = {(e.metric, e.comparator, e.threshold) for e in regex_baseline.extract_page(PAGE, 80)}
    assert ("gnpa", "<=", Decimal(5)) in found
    assert ("nnpa", "<=", Decimal(3)) in found
    assert ("debt_tnw", "<=", Decimal(4)) in found
    assert ("net_worth_min", ">=", Decimal(2800)) in found


def test_regex_baseline_is_fooled_by_regulation() -> None:
    # The weakness the LLM has to fix: a quoted RBI rule looks like a covenant.
    assert regex_baseline.extract_page(REGULATION, 258)


def test_retrieval_prefers_the_covenant_page() -> None:
    pages = ["Risk factors about gold prices. " * 20, PAGE, "Statement of profit and loss " * 20]
    assert retrieve.top_pages(pages, 1) == [2]


def _reply(items: list[dict[str, str]]) -> str:
    return json.dumps({"covenants": items})


def _item(metric: str, comparator: str, threshold: str, kind: str, quote: str) -> dict[str, str]:
    return {"metric": metric, "comparator": comparator, "threshold": threshold,
            "threshold_kind": kind, "threshold_unit": "", "quote": quote}  # fmt: skip


def test_llm_extract_keeps_verified_items_and_rejects_the_rest() -> None:
    llm = FakeLLM(
        [
            _reply(
                [
                    _item("gnpa", "<=", "5", "percent", "Gross NPA shall not exceed 5%"),
                    # invented quote
                    _item("dscr", ">=", "1.2", "ratio", "DSCR shall be at least 1.2 times"),
                    # threshold not in its quote
                    _item("nnpa", "<=", "4", "percent", "Net NPA net shall not exceed 3%"),
                ]
            )
        ]
    )
    result = llm_extract.extract(llm, [PAGE], [1])
    assert [(e.metric, e.threshold) for e in result.extracted] == [("gnpa", Decimal(5))]
    assert sorted(r.reason for r in result.rejected) == [
        "quote not on page",
        "threshold not in quote",
    ]
    assert len(llm.calls) == 1


def test_llm_extract_survives_garbage() -> None:
    result = llm_extract.extract(FakeLLM(["not json at all"]), [PAGE], [1])
    assert result.extracted == [] and result.errors


def test_parse_json_tolerates_fences_and_prose() -> None:
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Sure! {"a": [1, 2]} hope that helps') == {"a": [1, 2]}


def test_from_env_needs_a_spec(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COVENANTDESK_LLM", raising=False)
    with pytest.raises(LLMError):
        from_env()
    assert from_env("ollama:qwen2.5:3b").name == "qwen2.5:3b"
    assert from_env("openai-compatible:http://127.0.0.1:8080/v1|q").name == "q"
