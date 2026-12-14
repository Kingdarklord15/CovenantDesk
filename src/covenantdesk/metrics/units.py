"""Units used in Indian filings and conversion to rupees.

Results are printed in rupees, thousands, lakhs, millions or crores, and the unit can change
between an issuer's filings. Everything inside CovenantDesk is held in rupees as Decimal.
"""

from __future__ import annotations

from decimal import Decimal
from enum import Enum


class Unit(Enum):
    RUPEES = Decimal(1)
    THOUSAND = Decimal(1_000)
    LAKH = Decimal(100_000)
    MILLION = Decimal(1_000_000)
    CRORE = Decimal(10_000_000)

    @classmethod
    def parse(cls, text: str) -> Unit:
        """Read a unit from the wording used in a filing header, e.g. '(₹ in crore)'."""
        t = text.lower().replace(".", "").replace("₹", " ").replace("rs", " ")
        if "crore" in t or " cr" in f" {t}":
            return cls.CRORE
        if "lakh" in t or "lac" in t:
            return cls.LAKH
        if "million" in t or "mn" in t.split():
            return cls.MILLION
        if "thousand" in t or "'000" in t or "000s" in t:
            return cls.THOUSAND
        if "rupees" in t or "inr" in t or t.strip() == "":
            return cls.RUPEES
        raise ValueError(f"unknown unit: {text!r}")


def to_rupees(value: Decimal, unit: Unit) -> Decimal:
    return value * unit.value


def from_rupees(value: Decimal, unit: Unit) -> Decimal:
    return value / unit.value
