from decimal import Decimal

import pytest

from covenantdesk.covenants.expression import (
    Bin,
    ExpressionError,
    NotMeaningful,
    Num,
    Term,
    evaluate,
    parse,
    render,
    terms,
)


def test_parse_dotted_terms() -> None:
    e = parse("debt.incl_lease_liabilities / tnw")
    assert e == Bin("/", Term("debt.incl_lease_liabilities"), Term("tnw"))
    assert terms(e) == ["debt.incl_lease_liabilities", "tnw"]


def test_numbers_are_decimals() -> None:
    assert parse("0.1") == Num(Decimal("0.1"))


def test_terms_are_unique_and_ordered() -> None:
    assert terms(parse("(ebitda - capex) / (ebitda + debt_service)")) == [
        "ebitda",
        "capex",
        "debt_service",
    ]


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "__import__('os').system('ls')",
        "debt[0]",
        "debt ** 2",
        "debt < 3",
        "lambda: 1",
        "debt if tnw else 1",
        "'text'",
        "debt / ",
    ],
)
def test_rejects_anything_but_arithmetic(bad: str) -> None:
    with pytest.raises(ExpressionError):
        parse(bad)


def test_evaluate_with_mapping() -> None:
    assert evaluate(
        parse("-(a - b) * 2 + c / 4"), {"a": Decimal(1), "b": Decimal(3), "c": Decimal(2)}
    ) == Decimal("4.5")


@pytest.mark.parametrize("denominator", [Decimal(0), Decimal(-5)])
def test_zero_or_negative_denominator_is_not_meaningful(denominator: Decimal) -> None:
    with pytest.raises(NotMeaningful) as err:
        evaluate(parse("net_debt / ebitda"), {"net_debt": Decimal(100), "ebitda": denominator})
    assert err.value.denominator == "ebitda"


def test_render_round_trips() -> None:
    e = parse("(a - b) / c")
    assert parse(render(e)) == e
