"""Test one covenant for one quarter.

The result always says *why*: which metric variant each term used, whether that variant was an
assumption, and the value of every term. Statuses never say "default"; the strongest outcome is
``POTENTIAL_BREACH``, which means a person has to review it.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from covenantdesk.covenants import expression
from covenantdesk.covenants.model import AUTO_TESTED, Covenant, Measurement
from covenantdesk.metrics import DEFAULTS, MissingInput, Period, compute, trailing_twelve_months


class Status(StrEnum):
    PASS = "pass"
    POTENTIAL_BREACH = "potential_breach"
    NOT_MEANINGFUL = "not_meaningful"  # e.g. negative EBITDA in a Debt/EBITDA test
    CANNOT_TEST = "cannot_test"  # missing inputs or missing quarters
    NOT_DUE = "not_due"
    NOT_AUTO_TESTED = "not_auto_tested"


NEEDS_REVIEW = {Status.POTENTIAL_BREACH, Status.NOT_MEANINGFUL, Status.CANNOT_TEST}


class TermValue(BaseModel):
    model_config = ConfigDict(frozen=True)

    term: str
    variant: str
    assumed: bool
    value: Decimal | None


class CovenantTest(BaseModel):
    model_config = ConfigDict(frozen=True)

    covenant_id: str
    period_end: date
    status: Status
    value: Decimal | None = None
    threshold: Decimal | None = None
    headroom: Decimal | None = None  # fraction of the threshold still available
    terms: tuple[TermValue, ...] = ()
    note: str = ""

    @property
    def needs_review(self) -> bool:
        return self.status in NEEDS_REVIEW

    @property
    def assumptions(self) -> list[str]:
        return [f"{t.term} = {t.variant}" for t in self.terms if t.assumed]


def resolve_variant(covenant: Covenant, term: str) -> tuple[str, bool]:
    """Return (variant name, assumed?) for a term in the formula."""
    if term in covenant.definitions:
        b = covenant.definitions[term]
        return b.variant, b.assumed
    if term in DEFAULTS:
        return DEFAULTS[term], True
    return term, False  # already a full variant name, e.g. finance_costs.reported


def measurement_period(covenant: Covenant, history: Sequence[Period], as_of: date) -> Period:
    same_basis = [p for p in history if p.basis == covenant.basis and p.issuer == history[0].issuer]
    current = [p for p in same_basis if p.period_end == as_of]
    if not current:
        raise LookupError(f"no {covenant.basis} figures for {as_of}")
    match covenant.measurement:
        case Measurement.AS_REPORTED:
            return current[0]
        case Measurement.ANNUALISED:
            return current[0].annualised()
        case Measurement.TTM:
            quarters = sorted(
                (p for p in same_basis if p.months == 3 and p.period_end <= as_of),
                key=lambda p: p.period_end,
            )[-4:]
            if len(quarters) < 4:
                raise LookupError(f"TTM needs 4 quarters up to {as_of}, found {len(quarters)}")
            return trailing_twelve_months(quarters)


def _headroom(covenant: Covenant, value: Decimal, threshold: Decimal) -> Decimal | None:
    if threshold == 0:
        return None
    assert covenant.comparator is not None
    gap = threshold - value if covenant.comparator.is_ceiling else value - threshold
    return gap / abs(threshold)


def check_covenant(covenant: Covenant, history: Sequence[Period], as_of: date) -> CovenantTest:
    base = {"covenant_id": covenant.id, "period_end": as_of}

    if covenant.type not in AUTO_TESTED:
        return CovenantTest(**base, status=Status.NOT_AUTO_TESTED, note=f"{covenant.type} covenant")
    if covenant.first_test_date and as_of < covenant.first_test_date:
        return CovenantTest(**base, status=Status.NOT_DUE, note="before first test date")
    if not covenant.frequency.due_on(as_of):
        return CovenantTest(**base, status=Status.NOT_DUE, note=f"tested {covenant.frequency}")

    assert covenant.expression and covenant.comparator
    threshold = covenant.threshold_value()

    try:
        period = measurement_period(covenant, history, as_of)
    except (LookupError, ValueError) as e:
        return CovenantTest(**base, status=Status.CANNOT_TEST, threshold=threshold, note=str(e))

    parsed = expression.parse(covenant.expression)
    values: list[TermValue] = []
    missing: list[str] = []
    for term in expression.terms(parsed):
        variant, assumed = resolve_variant(covenant, term)
        try:
            v: Decimal | None = compute(variant, period)
        except MissingInput as e:
            v = None
            missing.append(e.field)
        values.append(TermValue(term=term, variant=variant, assumed=assumed, value=v))

    if missing:
        return CovenantTest(
            **base,
            status=Status.CANNOT_TEST,
            threshold=threshold,
            terms=tuple(values),
            note="missing " + ", ".join(sorted(set(missing))),
        )

    known = {t.term: t.value for t in values if t.value is not None}
    try:
        value = expression.evaluate(parsed, known)
    except expression.NotMeaningful as e:
        return CovenantTest(
            **base,
            status=Status.NOT_MEANINGFUL,
            threshold=threshold,
            terms=tuple(values),
            note=f"{e}; ratio is not meaningful - requires trustee review",
        )

    ok = covenant.comparator.holds(value, threshold)
    return CovenantTest(
        **base,
        status=Status.PASS if ok else Status.POTENTIAL_BREACH,
        value=value,
        threshold=threshold,
        headroom=_headroom(covenant, value, threshold),
        terms=tuple(values),
        note="" if ok else "potential breach - requires trustee review",
    )
