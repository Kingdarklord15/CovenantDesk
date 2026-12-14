from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from covenantdesk.metrics import (
    DEFAULTS,
    VARIANTS,
    MissingInput,
    Period,
    UnknownMetric,
    compute,
    trailing_twelve_months,
)
from tests.conftest import cr, make_quarter

# Expected values worked out by hand from make_quarter() (₹ crore).
EXPECTED: dict[str, Decimal] = {
    "debt.gross": cr(21000),  # 8000 + 12000 + 1000 + 0 deposits
    "debt.incl_lease_liabilities": cr(21200),
    "debt.incl_interest_accrued": cr(21300),
    "debt.excl_subordinated": cr(20000),
    "net_debt.cash_only": cr(19500),
    "net_debt.cash_and_bank": cr(19000),
    "net_debt.cash_bank_liquid": cr(18300),
    "ebitda.standard": cr(1740),  # 800 + 900 + 40
    "ebitda.excl_other_income": cr(1690),
    "ebitda.excl_exceptional": cr(1760),
    "ebit.standard": cr(1700),
    "debt_service.standard": cr(2100),
    "net_worth.total_equity": cr(5000),
    "tnw.standard": cr(4850),  # 5000 - 100 - 50
    "tnw.excl_deferred_tax_assets": cr(4820),
    "net_worth.capital_plus_other_equity": cr(4900),  # 400 + 4500, CCPS left out
    "net_worth.less_prepaid": cr(4990),
    "net_worth.less_prepaid_and_dta": cr(4960),
    "tnw.incl_ccps_less_dta": cr(4820),  # 400 + 100 + 4500 - 100 - 50 - 30
    "tnw.full_deductions": cr(4760),  # less 40 equity investments, 20 FLDG
    "gnpa_ratio.stage3": Decimal("0.03"),
    "nnpa_ratio.stage3": Decimal(300) / Decimal(19500),
}


@pytest.mark.parametrize(("name", "expected"), sorted(EXPECTED.items()))
def test_variant_value(quarter: Period, name: str, expected: Decimal) -> None:
    assert compute(name, quarter) == expected


def test_every_named_variant_has_a_hand_checked_value() -> None:
    named = {n for n in VARIANTS if not n.endswith(".reported")}
    assert named == set(EXPECTED)


def test_every_line_item_is_available_as_reported(quarter: Period) -> None:
    for field in Period.line_items():
        value = getattr(quarter, field)
        if value is None:
            with pytest.raises(MissingInput):
                compute(f"{field}.reported", quarter)
        else:
            assert compute(f"{field}.reported", quarter) == value


def test_defaults_point_at_real_variants() -> None:
    assert all(v in VARIANTS for v in DEFAULTS.values())
    assert compute("ebitda", make_quarter()) == EXPECTED["ebitda.standard"]


def test_unknown_metric() -> None:
    with pytest.raises(UnknownMetric):
        compute("ebitdaa", make_quarter())


def test_missing_input_is_an_error_not_zero() -> None:
    q = make_quarter(lease_liabilities=None)
    with pytest.raises(MissingInput) as err:
        compute("debt.incl_lease_liabilities", q)
    assert err.value.field == "lease_liabilities"
    # The base definition doesn't need it.
    assert compute("debt.gross", q) == cr(21000)


def test_optional_items_count_as_zero_when_absent() -> None:
    q = make_quarter(subordinated_liabilities=None, goodwill=None)
    assert compute("debt.gross", q) == cr(20000)
    assert compute("tnw.standard", q) == cr(4950)


# --- Periods ----------------------------------------------------------------------------------


def test_annualised_quarter_scales_flows_only(quarter: Period) -> None:
    a = quarter.annualised()
    assert a.months == 12
    assert a.finance_costs == cr(3600)
    assert a.total_equity == quarter.total_equity
    assert a.capital_adequacy_ratio == quarter.capital_adequacy_ratio
    assert compute("ebitda.standard", a) == cr(1740) * 4


def test_annualising_a_full_year_is_a_no_op() -> None:
    year = make_quarter().model_copy(update={"months": 12})
    assert year.annualised() is year


def _four_quarters() -> list[Period]:
    ends = [date(2025, 12, 31), date(2026, 3, 31), date(2026, 6, 30), date(2026, 9, 30)]
    return [make_quarter(e, profit_before_tax=cr(100 * (i + 1))) for i, e in enumerate(ends)]


def test_ttm_sums_flows_and_takes_latest_balance_sheet() -> None:
    qs = _four_quarters()
    ttm = trailing_twelve_months(list(reversed(qs)))  # order shouldn't matter
    assert ttm.months == 12
    assert ttm.period_end == date(2026, 9, 30)
    assert ttm.profit_before_tax == cr(1000)  # 100 + 200 + 300 + 400
    assert ttm.finance_costs == cr(3600)
    assert ttm.total_equity == cr(5000)


def test_ttm_is_none_if_any_quarter_is_missing_an_item() -> None:
    qs = _four_quarters()
    qs[1] = qs[1].model_copy(update={"other_income": None})
    assert trailing_twelve_months(qs).other_income is None


def test_ttm_rejects_gaps() -> None:
    qs = _four_quarters()
    qs[0] = qs[0].model_copy(update={"period_end": date(2025, 9, 30)})
    with pytest.raises(ValueError, match="consecutive"):
        trailing_twelve_months(qs)


def test_ttm_rejects_mixed_basis() -> None:
    qs = _four_quarters()
    qs[2] = qs[2].model_copy(update={"basis": "consolidated"})
    with pytest.raises(ValueError, match="basis"):
        trailing_twelve_months(qs)


# --- Properties -------------------------------------------------------------------------------

amounts = st.decimals(min_value=0, max_value=10**6, places=2, allow_nan=False, allow_infinity=False)


@given(cash=amounts, bank=amounts, liquid=amounts)
def test_net_debt_never_exceeds_gross_debt(cash: Decimal, bank: Decimal, liquid: Decimal) -> None:
    q = make_quarter(
        cash_and_equivalents=cr(1) * cash,
        bank_balances_other=cr(1) * bank,
        liquid_investments=cr(1) * liquid,
    )
    gross = compute("debt.gross", q)
    a = compute("net_debt.cash_only", q)
    b = compute("net_debt.cash_and_bank", q)
    c = compute("net_debt.cash_bank_liquid", q)
    assert gross >= a >= b >= c


@given(dta=amounts, intangibles=amounts)
def test_tnw_variants_are_ordered(dta: Decimal, intangibles: Decimal) -> None:
    q = make_quarter(deferred_tax_assets=cr(1) * dta, intangible_assets=cr(1) * intangibles)
    assert compute("net_worth.total_equity", q) >= compute("tnw.standard", q)
    assert compute("tnw.standard", q) >= compute("tnw.excl_deferred_tax_assets", q)


@given(months=st.sampled_from([3, 6, 9, 12]), fc=amounts)
def test_annualised_flow_equals_rate_times_twelve(months: int, fc: Decimal) -> None:
    q = make_quarter(finance_costs=cr(1) * fc).model_copy(update={"months": months})
    assert q.annualised().finance_costs == cr(1) * fc * 12 / months
