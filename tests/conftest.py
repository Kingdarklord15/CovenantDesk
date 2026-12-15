from datetime import date
from decimal import Decimal

import pytest

from covenantdesk.metrics import Basis, Period, Unit, to_rupees


def cr(x: str | int) -> Decimal:
    """₹ crore → rupees."""
    return to_rupees(Decimal(x), Unit.CRORE)


def make_quarter(period_end: date = date(2026, 9, 30), **overrides: Decimal | None) -> Period:
    """A made-up NBFC quarter. Figures in ₹ crore; easy to check by hand."""
    values: dict[str, Decimal | None] = {
        "total_equity": cr(5000),
        "equity_share_capital": cr(400),
        "instruments_entirely_equity": cr(100),
        "other_equity": cr(4500),
        "prepaid_expenses": cr(10),
        "total_assets": cr(27000),
        "equity_investments": cr(40),
        "fldg_managed_portfolio": cr(20),
        "goodwill": cr(100),
        "intangible_assets": cr(50),
        "deferred_tax_assets": cr(30),
        "debt_securities": cr(8000),
        "borrowings_other": cr(12000),
        "subordinated_liabilities": cr(1000),
        "lease_liabilities": cr(200),
        "interest_accrued_on_borrowings": cr(300),
        "cash_and_equivalents": cr(1500),
        "bank_balances_other": cr(500),
        "liquid_investments": cr(700),
        "current_assets": cr(900),
        "current_liabilities": cr(600),
        "gross_stage3_assets": cr(600),
        "gross_advances": cr(20000),
        "net_stage3_assets": cr(300),
        "net_advances": cr(19500),
        "capital_adequacy_ratio": Decimal("0.21"),
        "tier1_ratio": Decimal("0.17"),
        "gross_stage3_ratio": Decimal("0.03"),
        "net_stage3_ratio": Decimal("0.0154"),
        "revenue": cr(2500),
        "other_income": cr(50),
        "finance_costs": cr(900),
        "depreciation_amortisation": cr(40),
        "exceptional_items": cr(20),
        "profit_before_tax": cr(800),
        "profit_after_tax": cr(600),
        "dividends_paid": cr(0),
        "principal_repayments": cr(1200),
    }
    values.update(overrides)
    return Period(
        issuer="DEMO",
        period_end=period_end,
        months=3,
        basis=Basis.STANDALONE,
        **values,
    )


@pytest.fixture
def quarter() -> Period:
    return make_quarter()


@pytest.fixture(autouse=True)
def _scratch_database(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep sign-off runs in tests out of the developer's database."""
    import os

    if "DATABASE_URL" not in os.environ:
        db = tmp_path_factory.mktemp("db") / "test.sqlite"
        monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db}")
