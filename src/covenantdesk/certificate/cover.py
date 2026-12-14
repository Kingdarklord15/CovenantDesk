"""Recompute security cover and check the certificate's own arithmetic.

Formula (DT Master Circular, Chapter V §3, p.59), for exclusive and pari-passu charges alike:

    security cover = value of assets having the charge
                     / (outstanding value of corresponding debt + interest accrued)

Exclusive: assets in column C over debt in column C. Pari-passu: assets in column F over debt in
column F (F includes this certificate's debt and other debt sharing the charge). Book cover uses
those columns; market cover uses K + L (exclusive) or M + N (pari-passu) for the assets.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from covenantdesk.certificate.model import Certificate, Col, RowKind, Section


class Charge(StrEnum):
    EXCLUSIVE = "exclusive"
    PARI_PASSU = "pari_passu"


class ValueBasis(StrEnum):
    BOOK = "book"
    MARKET = "market"


ASSET_COLS: dict[tuple[Charge, ValueBasis], tuple[Col, ...]] = {
    (Charge.EXCLUSIVE, ValueBasis.BOOK): (Col.C,),
    (Charge.EXCLUSIVE, ValueBasis.MARKET): (Col.K, Col.L),
    (Charge.PARI_PASSU, ValueBasis.BOOK): (Col.F,),
    (Charge.PARI_PASSU, ValueBasis.MARKET): (Col.M, Col.N),
}
DEBT_COL = {Charge.EXCLUSIVE: Col.C, Charge.PARI_PASSU: Col.F}
DEBT_KINDS = (RowKind.COVERED_DEBT, RowKind.PARI_PASSU_OTHER_DEBT, RowKind.INTEREST_ACCRUED)


def assets(cert: Certificate, charge: Charge, basis: ValueBasis) -> Decimal:
    cols = ASSET_COLS[(charge, basis)]
    return sum(
        (row.get(c) for row in cert.rows_in(Section.ASSET) for c in cols),
        Decimal(0),
    )


def debt(cert: Certificate, charge: Charge, *, include_interest: bool = True) -> Decimal:
    kinds = DEBT_KINDS if include_interest else DEBT_KINDS[:2]
    col = DEBT_COL[charge]
    return sum((row.get(col) for row in cert.rows_in(Section.LIABILITY, *kinds)), Decimal(0))


def cover(
    cert: Certificate,
    charge: Charge,
    basis: ValueBasis,
    *,
    include_interest: bool = True,
) -> Decimal | None:
    """None when there is no debt under that charge (nothing to cover)."""
    d = debt(cert, charge, include_interest=include_interest)
    if d <= 0:
        return None
    return assets(cert, charge, basis) / d


def reported_cover(cert: Certificate, charge: Charge, basis: ValueBasis) -> Decimal | None:
    field = f"{charge.value}_{basis.value}"
    value = getattr(cert.reported, field)
    return value if isinstance(value, Decimal) else None


# --- The certificate's own arithmetic -------------------------------------------------------


@dataclass(frozen=True)
class ArithmeticIssue:
    row: str
    check: str
    printed: Decimal
    expected: Decimal

    @property
    def difference(self) -> Decimal:
        return self.printed - self.expected


SUM_C_TO_I = (Col.C, Col.D, Col.F, Col.G, Col.H_DEBT, Col.H, Col.I)
SUM_K_TO_N = (Col.K, Col.L, Col.M, Col.N)


def arithmetic_issues(cert: Certificate) -> list[ArithmeticIssue]:
    """Row totals (J, O) and section totals that don't add up, compared exactly.

    Certificates print amounts in their stated unit, usually to two decimals, so a correct
    certificate adds up exactly in those printed figures.
    """
    issues: list[ArithmeticIssue] = []
    for row in cert.rows:
        if Col.J in row.values:
            expected = sum((row.get(c) for c in SUM_C_TO_I), Decimal(0))
            if row.values[Col.J] != expected:
                issues.append(
                    ArithmeticIssue(row.label, "J = C..H + I", row.values[Col.J], expected)
                )
        if Col.O in row.values:
            expected = sum((row.get(c) for c in SUM_K_TO_N), Decimal(0))
            if row.values[Col.O] != expected:
                issues.append(
                    ArithmeticIssue(row.label, "O = K+L+M+N", row.values[Col.O], expected)
                )

    for section in Section:
        for total in cert.rows_in(section, RowKind.TOTAL):
            lines = [r for r in cert.rows if r.section is section and r.kind is not RowKind.TOTAL]
            for col, printed in total.values.items():
                expected = sum((r.get(col) for r in lines), Decimal(0))
                if printed != expected:
                    issues.append(
                        ArithmeticIssue(total.label, f"column {col} total", printed, expected)
                    )
    return issues
