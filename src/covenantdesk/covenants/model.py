"""Typed representation of a covenant.

Categories follow SEBI's guidance list (DT Master Circular, Annex-VIA). Only free text lives in
``consequence`` and ``source.quote``; everything the engine tests is typed and validated here.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from covenantdesk.covenants import expression
from covenantdesk.metrics import DEFAULTS, VARIANTS, Basis, Unit


class CovenantType(StrEnum):
    FINANCIAL_RATIO = "financial_ratio"
    FINANCIAL_AMOUNT = "financial_amount"
    SECURITY_COVER = "security_cover"
    RESERVE = "reserve"
    RATING = "rating"
    AFFIRMATIVE = "affirmative"
    NEGATIVE = "negative"
    OTHER = "other"


AUTO_TESTED = {CovenantType.FINANCIAL_RATIO, CovenantType.FINANCIAL_AMOUNT}


class Comparator(StrEnum):
    LE = "<="
    LT = "<"
    GE = ">="
    GT = ">"

    def holds(self, value: Decimal, threshold: Decimal) -> bool:
        match self:
            case Comparator.LE:
                return value <= threshold
            case Comparator.LT:
                return value < threshold
            case Comparator.GE:
                return value >= threshold
            case Comparator.GT:
                return value > threshold

    @property
    def is_ceiling(self) -> bool:
        return self in (Comparator.LE, Comparator.LT)


class ThresholdKind(StrEnum):
    RATIO = "ratio"  # 3.5 means 3.5x
    PERCENT = "percent"  # 5 means 5% = 0.05
    AMOUNT = "amount"  # needs threshold_unit


class Measurement(StrEnum):
    AS_REPORTED = "as_reported"  # the period's own figures (balance-sheet tests)
    ANNUALISED = "annualised"  # flows scaled to 12 months
    TTM = "ttm"  # last four quarters


class Frequency(StrEnum):
    QUARTERLY = "quarterly"
    HALF_YEARLY = "half_yearly"
    ANNUAL = "annual"

    def due_on(self, period_end: date) -> bool:
        """Indian financial year ends 31 March; half-years end 30 September and 31 March."""
        md = (period_end.month, period_end.day)
        match self:
            case Frequency.QUARTERLY:
                return md in {(3, 31), (6, 30), (9, 30), (12, 31)}
            case Frequency.HALF_YEARLY:
                return md in {(3, 31), (9, 30)}
            case Frequency.ANNUAL:
                return md == (3, 31)


class Source(BaseModel):
    model_config = ConfigDict(frozen=True)

    doc: str
    page: int = Field(ge=1)
    quote: str = Field(min_length=10)


class Binding(BaseModel):
    """Which metric variant a term in the formula means, and whether that was assumed."""

    model_config = ConfigDict(frozen=True)

    variant: str
    assumed: bool = False

    @model_validator(mode="after")
    def _known(self) -> Self:
        if self.variant not in VARIANTS:
            raise ValueError(f"unknown metric variant {self.variant!r}")
        return self


class Covenant(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    isin: str = Field(pattern=r"^INE[A-Z0-9]{9}$")
    type: CovenantType
    description: str | None = None

    expression: str | None = None
    comparator: Comparator | None = None
    threshold: Decimal | None = None
    threshold_kind: ThresholdKind = ThresholdKind.RATIO
    threshold_unit: Unit | None = None

    basis: Basis = Basis.STANDALONE
    measurement: Measurement = Measurement.AS_REPORTED
    frequency: Frequency = Frequency.QUARTERLY
    definitions: dict[str, Binding] = Field(default_factory=dict)
    first_test_date: date | None = None
    cure_period_days: int | None = Field(default=None, ge=0)
    consequence: str | None = None

    source: Source
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("threshold_unit", mode="before")
    @classmethod
    def _unit_from_text(cls, v: object) -> object:
        """Accept 'crore', 'CRORE' or '(₹ in lakhs)' as well as a Unit."""
        if isinstance(v, str):
            return Unit[v.upper()] if v.upper() in Unit.__members__ else Unit.parse(v)
        return v

    @model_validator(mode="after")
    def _testable_ones_are_complete(self) -> Self:
        if self.type in AUTO_TESTED:
            missing = [
                name
                for name in ("expression", "comparator", "threshold")
                if getattr(self, name) is None
            ]
            if missing:
                raise ValueError(f"{self.type} covenant needs {', '.join(missing)}")
        if self.threshold_kind is ThresholdKind.AMOUNT and self.threshold_unit is None:
            raise ValueError("amount thresholds need threshold_unit")
        if self.expression is not None:
            for term in expression.terms(expression.parse(self.expression)):
                if term not in self.definitions and term not in DEFAULTS and term not in VARIANTS:
                    raise ValueError(f"formula uses unknown term {term!r}")
        for term in self.definitions:
            if self.expression is None or term not in expression.terms(
                expression.parse(self.expression)
            ):
                raise ValueError(f"definition given for {term!r}, which the formula doesn't use")
        return self

    def threshold_value(self) -> Decimal:
        """Threshold in the same units the formula produces (fraction, ratio or rupees)."""
        if self.threshold is None:
            raise ValueError(f"{self.id} has no threshold")
        match self.threshold_kind:
            case ThresholdKind.RATIO:
                return self.threshold
            case ThresholdKind.PERCENT:
                return self.threshold / 100
            case ThresholdKind.AMOUNT:
                assert self.threshold_unit is not None
                return self.threshold * self.threshold_unit.value
