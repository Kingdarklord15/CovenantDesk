from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from covenantdesk.covenants import (
    Covenant,
    Frequency,
    Status,
    check_covenant,
)
from covenantdesk.metrics import Period
from tests.conftest import cr, make_quarter

AS_OF = date(2026, 9, 30)


def covenant(**overrides: Any) -> Covenant:
    data: dict[str, Any] = {
        "id": "DEMO-NCD-2024-A/cov-01",
        "isin": "INE000X07012",
        "type": "financial_ratio",
        "expression": "debt / tnw",
        "comparator": "<=",
        "threshold": "4.5",
        "source": {
            "doc": "IM_DEMO_2024.pdf",
            "page": 47,
            "quote": (
                "The Issuer shall maintain Total Debt to Tangible Net Worth "
                "of not more than 4.5 times"
            ),
        },
    }
    data.update(overrides)
    return Covenant.model_validate(data)


def history() -> list[Period]:
    ends = [date(2025, 12, 31), date(2026, 3, 31), date(2026, 6, 30), date(2026, 9, 30)]
    return [make_quarter(e) for e in ends]


# --- Model validation -------------------------------------------------------------------------


def test_example_from_the_design_doc_validates() -> None:
    c = covenant(
        expression="total_debt / tangible_net_worth",
        threshold="4.0",
        basis="consolidated",
        definitions={
            "total_debt": {"variant": "debt.incl_lease_liabilities"},
            "tangible_net_worth": {"variant": "tnw.excl_deferred_tax_assets"},
        },
        first_test_date="2024-06-30",
        cure_period_days=30,
        consequence="step-up of coupon by 50 bps",
        confidence=0.91,
    )
    assert c.threshold_value() == Decimal("4.0")


def test_financial_covenant_needs_formula_comparator_threshold() -> None:
    with pytest.raises(ValidationError, match="needs comparator, threshold"):
        covenant(comparator=None, threshold=None)


def test_rating_covenant_needs_no_formula() -> None:
    c = covenant(type="rating", expression=None, comparator=None, threshold=None)
    assert check_covenant(c, history(), AS_OF).status is Status.NOT_AUTO_TESTED


def test_unknown_term_is_rejected() -> None:
    with pytest.raises(ValidationError, match="unknown term 'ebitdaa'"):
        covenant(expression="debt / ebitdaa")


def test_unknown_variant_is_rejected() -> None:
    with pytest.raises(ValidationError, match="unknown metric variant"):
        covenant(expression="x / tnw", definitions={"x": {"variant": "debt.made_up"}})


def test_definition_for_unused_term_is_rejected() -> None:
    with pytest.raises(ValidationError, match="doesn't use"):
        covenant(definitions={"ebitda": {"variant": "ebitda.standard"}})


def test_bad_isin_is_rejected() -> None:
    with pytest.raises(ValidationError):
        covenant(isin="US0000000001")


def test_short_quote_is_rejected() -> None:
    with pytest.raises(ValidationError):
        covenant(source={"doc": "x.pdf", "page": 1, "quote": "4.5x"})


def test_amount_threshold_needs_unit() -> None:
    with pytest.raises(ValidationError, match="threshold_unit"):
        covenant(
            type="financial_amount",
            expression="tnw",
            comparator=">=",
            threshold="4000",
            threshold_kind="amount",
        )


# --- Evaluation -------------------------------------------------------------------------------


def test_pass_with_headroom_and_default_definitions_marked_as_assumed() -> None:
    # debt.gross 21000 / tnw.standard 4850 = 4.3299 <= 4.5
    r = check_covenant(covenant(), history(), AS_OF)
    assert r.status is Status.PASS
    assert r.value == cr(21000) / cr(4850)
    assert r.headroom == (Decimal("4.5") - r.value) / Decimal("4.5")
    assert r.assumptions == ["debt = debt.gross", "tnw = tnw.standard"]
    assert not r.needs_review


def test_definition_choice_changes_the_outcome() -> None:
    # Including lease liabilities and deducting DTA: 21200 / 4820 = 4.398 - still passes 4.5,
    # but fails a 4.35 covenant that the default definitions pass (4.33).
    strict = covenant(
        threshold="4.35",
        definitions={
            "debt": {"variant": "debt.incl_lease_liabilities"},
            "tnw": {"variant": "tnw.excl_deferred_tax_assets"},
        },
    )
    loose = covenant(threshold="4.35")
    assert check_covenant(loose, history(), AS_OF).status is Status.PASS
    r = check_covenant(strict, history(), AS_OF)
    assert r.status is Status.POTENTIAL_BREACH
    assert r.assumptions == []
    assert "requires trustee review" in r.note
    assert r.headroom is not None and r.headroom < 0


def test_floor_covenant_percent_threshold() -> None:
    # CAR must be at least 15%: reported 21%.
    c = covenant(
        expression="capital_adequacy_ratio.reported",
        comparator=">=",
        threshold="15",
        threshold_kind="percent",
    )
    r = check_covenant(c, history(), AS_OF)
    assert r.status is Status.PASS
    assert r.threshold == Decimal("0.15")
    assert r.headroom == (Decimal("0.21") - Decimal("0.15")) / Decimal("0.15")


def test_gnpa_ceiling() -> None:
    c = covenant(
        expression="gnpa_ratio", comparator="<=", threshold="2.5", threshold_kind="percent"
    )
    r = check_covenant(c, history(), AS_OF)
    assert r.status is Status.POTENTIAL_BREACH  # 3% > 2.5%
    assert r.value == Decimal("0.03")


def test_amount_covenant_in_crore() -> None:
    c = covenant(
        type="financial_amount",
        expression="tnw",
        comparator=">=",
        threshold="4000",
        threshold_kind="amount",
        threshold_unit="CRORE",
    )
    assert check_covenant(c, history(), AS_OF).status is Status.PASS


def test_annualised_vs_ttm_measurement() -> None:
    hist = history()
    hist[0] = make_quarter(date(2025, 12, 31), profit_before_tax=cr(200))  # weak quarter
    expr = {"expression": "net_debt / ebitda", "threshold": "2.8"}
    annualised = check_covenant(covenant(**expr, measurement="annualised"), hist, AS_OF)
    ttm = check_covenant(covenant(**expr, measurement="ttm"), hist, AS_OF)
    # Annualised latest quarter: 19000 / (1740 * 4) = 2.73 -> pass.
    assert annualised.status is Status.PASS
    # TTM: 19000 / (1140 + 1740 * 3) = 2.997 -> breach. Same issuer, same quarter.
    assert ttm.status is Status.POTENTIAL_BREACH
    assert ttm.value == cr(19000) / cr(1140 + 1740 * 3)


def test_ttm_without_four_quarters_cannot_be_tested() -> None:
    r = check_covenant(
        covenant(expression="net_debt / ebitda", measurement="ttm"), history()[2:], AS_OF
    )
    assert r.status is Status.CANNOT_TEST
    assert "found 2" in r.note


def test_negative_ebitda_is_flagged_not_passed() -> None:
    hist = history()
    hist[-1] = make_quarter(AS_OF, profit_before_tax=cr(-2000))  # EBITDA = -1060
    c = covenant(expression="net_debt / ebitda", threshold="3.5")
    r = check_covenant(c, hist, AS_OF)
    assert r.status is Status.NOT_MEANINGFUL
    assert r.needs_review
    assert "ebitda" in r.note


def test_missing_input_cannot_be_tested_and_names_the_field() -> None:
    hist = history()
    hist[-1] = make_quarter(AS_OF, lease_liabilities=None)
    c = covenant(definitions={"debt": {"variant": "debt.incl_lease_liabilities"}})
    r = check_covenant(c, hist, AS_OF)
    assert r.status is Status.CANNOT_TEST
    assert r.note == "missing lease_liabilities"
    assert r.needs_review


def test_wrong_basis_cannot_be_tested() -> None:
    r = check_covenant(covenant(basis="consolidated"), history(), AS_OF)
    assert r.status is Status.CANNOT_TEST
    assert "consolidated" in r.note


@pytest.mark.parametrize(
    ("frequency", "as_of", "due"),
    [
        ("annual", date(2026, 9, 30), False),
        ("annual", date(2026, 3, 31), True),
        ("half_yearly", date(2026, 9, 30), True),
        ("half_yearly", date(2025, 12, 31), False),
        ("quarterly", date(2025, 12, 31), True),
    ],
)
def test_frequency(frequency: str, as_of: date, due: bool) -> None:
    assert Frequency(frequency).due_on(as_of) is due
    r = check_covenant(covenant(frequency=frequency), history(), as_of)
    assert (r.status is not Status.NOT_DUE) is due


def test_not_due_before_first_test_date() -> None:
    r = check_covenant(covenant(first_test_date="2027-03-31"), history(), AS_OF)
    assert r.status is Status.NOT_DUE
