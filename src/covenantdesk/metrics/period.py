"""Financial data for one reporting period, in rupees.

Balance-sheet items are positions at period end. Flow items (P&L, repayments) cover the
period, whose length is ``months``. A missing item is ``None``, never zero: a metric that needs
it raises ``MissingInput`` so the engine can report "can't compute" instead of a wrong number.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from enum import StrEnum
from itertools import pairwise
from typing import ClassVar

from pydantic import BaseModel, ConfigDict


class Basis(StrEnum):
    STANDALONE = "standalone"
    CONSOLIDATED = "consolidated"


class Period(BaseModel):
    model_config = ConfigDict(frozen=True)

    issuer: str
    period_end: date
    months: int
    basis: Basis

    # Balance sheet (stock) items
    total_equity: Decimal | None = None
    equity_share_capital: Decimal | None = None
    instruments_entirely_equity: Decimal | None = None  # e.g. CCPS shown inside equity
    other_equity: Decimal | None = None
    prepaid_expenses: Decimal | None = None
    total_assets: Decimal | None = None
    equity_investments: Decimal | None = None  # investments in subsidiaries/equity-like
    fldg_managed_portfolio: Decimal | None = None  # first-loss guarantees given
    goodwill: Decimal | None = None
    intangible_assets: Decimal | None = None
    deferred_tax_assets: Decimal | None = None
    debt_securities: Decimal | None = None
    borrowings_other: Decimal | None = None
    deposits: Decimal | None = None
    subordinated_liabilities: Decimal | None = None
    lease_liabilities: Decimal | None = None
    interest_accrued_on_borrowings: Decimal | None = None
    cash_and_equivalents: Decimal | None = None
    bank_balances_other: Decimal | None = None
    liquid_investments: Decimal | None = None
    current_assets: Decimal | None = None
    current_liabilities: Decimal | None = None
    gross_stage3_assets: Decimal | None = None
    gross_advances: Decimal | None = None
    net_stage3_assets: Decimal | None = None
    net_advances: Decimal | None = None
    capital_adequacy_ratio: Decimal | None = None
    tier1_ratio: Decimal | None = None
    gross_stage3_ratio: Decimal | None = None  # as reported by the issuer, a fraction
    net_stage3_ratio: Decimal | None = None

    # Flow items over the period
    revenue: Decimal | None = None
    other_income: Decimal | None = None
    finance_costs: Decimal | None = None
    depreciation_amortisation: Decimal | None = None
    exceptional_items: Decimal | None = None  # charge in P&L; positive = loss
    profit_before_tax: Decimal | None = None
    profit_after_tax: Decimal | None = None
    dividends_paid: Decimal | None = None
    principal_repayments: Decimal | None = None

    FLOW_FIELDS: ClassVar[tuple[str, ...]] = (
        "revenue",
        "other_income",
        "finance_costs",
        "depreciation_amortisation",
        "exceptional_items",
        "profit_before_tax",
        "profit_after_tax",
        "dividends_paid",
        "principal_repayments",
    )
    # Reported ratios: neither stock amounts nor flows; never scaled.
    RATIO_FIELDS: ClassVar[tuple[str, ...]] = (
        "capital_adequacy_ratio",
        "tier1_ratio",
        "gross_stage3_ratio",
        "net_stage3_ratio",
    )

    @classmethod
    def line_items(cls) -> tuple[str, ...]:
        fixed = {"issuer", "period_end", "months", "basis"}
        return tuple(name for name in cls.model_fields if name not in fixed)

    def annualised(self) -> Period:
        """Scale flow items to 12 months (e.g. a quarter x 4). Stock items are unchanged."""
        if self.months == 12:
            return self
        scaled: dict[str, Decimal | None] = {}
        for name in self.FLOW_FIELDS:
            value = getattr(self, name)
            scaled[name] = value * 12 / self.months if value is not None else None
        return self.model_copy(update={**scaled, "months": 12})


def trailing_twelve_months(quarters: Sequence[Period]) -> Period:
    """Sum flow items over the last four quarters; take stock items from the latest one."""
    if len(quarters) != 4:
        raise ValueError(f"need exactly 4 quarters, got {len(quarters)}")
    ordered = sorted(quarters, key=lambda p: p.period_end)
    if any(q.months != 3 for q in ordered):
        raise ValueError("all periods must be quarters")
    if len({q.issuer for q in ordered}) != 1 or len({q.basis for q in ordered}) != 1:
        raise ValueError("quarters must share issuer and basis")
    for earlier, later in pairwise(ordered):
        gap = (later.period_end - earlier.period_end).days
        if not 85 <= gap <= 95:
            raise ValueError(
                f"quarters are not consecutive: {earlier.period_end} -> {later.period_end}"
            )

    latest = ordered[-1]
    sums: dict[str, Decimal | None] = {}
    for name in Period.FLOW_FIELDS:
        values = [getattr(q, name) for q in ordered]
        sums[name] = None if any(v is None for v in values) else sum(values, Decimal(0))
    return latest.model_copy(update={**sums, "months": 12})
