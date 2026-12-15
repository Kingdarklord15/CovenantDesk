"""Named metric definitions.

A bond document's "Debt" or "EBITDA" often isn't the same as any line in the results, and two
people can reasonably compute it differently. So each term has several named variants, e.g.
``debt.gross`` and ``debt.incl_lease_liabilities``. Covenants refer to a variant by name; when
the document doesn't say which one, the covenant records the variant it *assumed*.

Every raw line item is also available as ``<field>.reported``.

All functions are pure: Period in, Decimal out. Nothing is rounded here.
"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from covenantdesk.metrics.period import Period

MetricFn = Callable[[Period], Decimal]


class MissingInput(Exception):
    def __init__(self, field: str, period: Period) -> None:
        super().__init__(f"{period.issuer} {period.period_end} ({period.basis}): missing {field}")
        self.field = field
        self.period = period


class UnknownMetric(KeyError):
    pass


def need(p: Period, field: str) -> Decimal:
    value = getattr(p, field)
    if value is None:
        raise MissingInput(field, p)
    assert isinstance(value, Decimal)
    return value


def optional(p: Period, field: str) -> Decimal:
    """For items that are genuinely absent for many issuers (e.g. deposits): None counts as 0."""
    value = getattr(p, field)
    return value if isinstance(value, Decimal) else Decimal(0)


# --- Debt -------------------------------------------------------------------------------------


def debt_gross(p: Period) -> Decimal:
    """Debt securities + other borrowings + subordinated liabilities + deposits."""
    return (
        optional(p, "debt_securities")
        + need(p, "borrowings_other")
        + optional(p, "subordinated_liabilities")
        + optional(p, "deposits")
    )


def debt_incl_lease_liabilities(p: Period) -> Decimal:
    """Gross debt + lease liabilities (Ind AS 116 leases counted as debt)."""
    return debt_gross(p) + need(p, "lease_liabilities")


def debt_incl_interest_accrued(p: Period) -> Decimal:
    """Gross debt + interest accrued on borrowings (as SEBI cover certificates count it)."""
    return debt_gross(p) + need(p, "interest_accrued_on_borrowings")


def debt_excl_subordinated(p: Period) -> Decimal:
    """Gross debt without subordinated liabilities (often treated as quasi-equity)."""
    return debt_gross(p) - optional(p, "subordinated_liabilities")


# --- Net debt ---------------------------------------------------------------------------------


def net_debt_cash_only(p: Period) -> Decimal:
    """Gross debt - cash and cash equivalents."""
    return debt_gross(p) - need(p, "cash_and_equivalents")


def net_debt_cash_and_bank(p: Period) -> Decimal:
    """Gross debt - cash - other bank balances (e.g. fixed deposits)."""
    return net_debt_cash_only(p) - optional(p, "bank_balances_other")


def net_debt_cash_bank_liquid(p: Period) -> Decimal:
    """Gross debt - cash - bank balances - liquid investments."""
    return net_debt_cash_and_bank(p) - need(p, "liquid_investments")


# --- Earnings ---------------------------------------------------------------------------------


def ebitda_standard(p: Period) -> Decimal:
    """PBT + finance costs + depreciation & amortisation, for the period as reported."""
    return (
        need(p, "profit_before_tax")
        + need(p, "finance_costs")
        + need(p, "depreciation_amortisation")
    )


def ebitda_excl_other_income(p: Period) -> Decimal:
    """Standard EBITDA without other income (operating earnings only)."""
    return ebitda_standard(p) - need(p, "other_income")


def ebitda_excl_exceptional(p: Period) -> Decimal:
    """Adds back exceptional charges (exceptional_items is positive for a loss)."""
    return ebitda_standard(p) + optional(p, "exceptional_items")


def ebit_standard(p: Period) -> Decimal:
    """PBT + finance costs."""
    return need(p, "profit_before_tax") + need(p, "finance_costs")


def debt_service_standard(p: Period) -> Decimal:
    """Finance costs + scheduled principal repayments over the period."""
    return need(p, "finance_costs") + need(p, "principal_repayments")


# --- Net worth --------------------------------------------------------------------------------


def net_worth_total_equity(p: Period) -> Decimal:
    """Total equity as reported (share capital + instruments in equity + other equity)."""
    return need(p, "total_equity")


def net_worth_capital_plus_other_equity(p: Period) -> Decimal:
    """Equity share capital + other equity, the literal wording of many Reg 52(4) notes.

    Leaves out instruments entirely equity in nature (e.g. CCPS) even though they sit in equity.
    """
    return need(p, "equity_share_capital") + need(p, "other_equity")


def net_worth_less_prepaid_and_dta(p: Period) -> Decimal:
    """Total equity - prepaid expenses - deferred tax assets."""
    return net_worth_less_prepaid(p) - need(p, "deferred_tax_assets")


def net_worth_less_prepaid(p: Period) -> Decimal:
    """Total equity - prepaid expenses (some NBFCs strip prepaids from net worth)."""
    return need(p, "total_equity") - need(p, "prepaid_expenses")


def tnw_standard(p: Period) -> Decimal:
    """Total equity - goodwill - other intangible assets."""
    return need(p, "total_equity") - optional(p, "goodwill") - need(p, "intangible_assets")


def tnw_excl_deferred_tax_assets(p: Period) -> Decimal:
    """Tangible net worth that also deducts deferred tax assets."""
    return tnw_standard(p) - need(p, "deferred_tax_assets")


def tnw_incl_ccps_less_dta(p: Period) -> Decimal:
    """Share capital + compulsorily convertible instruments + other equity
    - goodwill - intangibles - deferred tax assets (the parts a results filing shows)."""
    return (
        need(p, "equity_share_capital")
        + optional(p, "instruments_entirely_equity")
        + need(p, "other_equity")
        - optional(p, "goodwill")
        - optional(p, "intangible_assets")
        - need(p, "deferred_tax_assets")
    )


def tnw_full_deductions(p: Period) -> Decimal:
    """As above, also less equity-like investments and first-loss guarantees (FLDG).

    Neither appears on the face of the balance sheet, so this usually raises MissingInput.
    """
    return (
        tnw_incl_ccps_less_dta(p)
        - need(p, "equity_investments")
        - need(p, "fldg_managed_portfolio")
    )


# --- Asset quality (lenders) ------------------------------------------------------------------


def gnpa_ratio_stage3(p: Period) -> Decimal:
    """Gross stage 3 assets ÷ gross advances, as a fraction."""
    return need(p, "gross_stage3_assets") / need(p, "gross_advances")


def nnpa_ratio_stage3(p: Period) -> Decimal:
    """Net stage 3 assets ÷ net advances, as a fraction."""
    return need(p, "net_stage3_assets") / need(p, "net_advances")


VARIANTS: dict[str, MetricFn] = {
    "debt.gross": debt_gross,
    "debt.incl_lease_liabilities": debt_incl_lease_liabilities,
    "debt.incl_interest_accrued": debt_incl_interest_accrued,
    "debt.excl_subordinated": debt_excl_subordinated,
    "net_debt.cash_only": net_debt_cash_only,
    "net_debt.cash_and_bank": net_debt_cash_and_bank,
    "net_debt.cash_bank_liquid": net_debt_cash_bank_liquid,
    "ebitda.standard": ebitda_standard,
    "ebitda.excl_other_income": ebitda_excl_other_income,
    "ebitda.excl_exceptional": ebitda_excl_exceptional,
    "ebit.standard": ebit_standard,
    "debt_service.standard": debt_service_standard,
    "net_worth.total_equity": net_worth_total_equity,
    "net_worth.capital_plus_other_equity": net_worth_capital_plus_other_equity,
    "net_worth.less_prepaid": net_worth_less_prepaid,
    "net_worth.less_prepaid_and_dta": net_worth_less_prepaid_and_dta,
    "tnw.standard": tnw_standard,
    "tnw.excl_deferred_tax_assets": tnw_excl_deferred_tax_assets,
    "tnw.incl_ccps_less_dta": tnw_incl_ccps_less_dta,
    "tnw.full_deductions": tnw_full_deductions,
    "gnpa_ratio.stage3": gnpa_ratio_stage3,
    "nnpa_ratio.stage3": nnpa_ratio_stage3,
}

# Default variant for each term when a document doesn't define it. Using a default is always
# recorded as an assumption by the covenant layer.
DEFAULTS: dict[str, str] = {
    "debt": "debt.gross",
    "net_debt": "net_debt.cash_and_bank",
    "ebitda": "ebitda.standard",
    "ebit": "ebit.standard",
    "debt_service": "debt_service.standard",
    "net_worth": "net_worth.total_equity",
    "tnw": "tnw.standard",
    "gnpa_ratio": "gnpa_ratio.stage3",
    "nnpa_ratio": "nnpa_ratio.stage3",
}


def _reported(field: str) -> MetricFn:
    def fn(p: Period) -> Decimal:
        return need(p, field)

    fn.__name__ = f"{field}_reported"
    fn.__doc__ = f"{field} as reported."
    return fn


for _field in Period.line_items():
    VARIANTS[f"{_field}.reported"] = _reported(_field)


def get(name: str) -> MetricFn:
    """Look up a variant by full name (``debt.gross``) or term (``debt`` → its default)."""
    if name in VARIANTS:
        return VARIANTS[name]
    if name in DEFAULTS:
        return VARIANTS[DEFAULTS[name]]
    raise UnknownMetric(name)


def compute(name: str, period: Period) -> Decimal:
    return get(name)(period)
