"""The Annex-VA security cover certificate (SEBI DT Master Circular, 28 Sep 2026, p.61-64).

Rows run down the balance sheet (assets, then liabilities); columns C-O split each line by the
kind of charge. Only the columns the recomputation needs are modelled with meaning; the
certificate's own printed totals are kept so they can be checked.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from covenantdesk.metrics import Unit


class Col(StrEnum):
    C = "C"  # exclusive charge: debt for which this certificate is issued
    D = "D"  # exclusive charge: other secured debt
    # Column E ("pari-passu: debt for which this certificate is issued") is a Yes/No flag in the
    # SEBI format, not an amount, so it lives on Row.this_certificate rather than here.
    F = "F"  # pari-passu: assets shared by pari-passu debt holders (incl. this debt)
    G = "G"  # other assets with a pari-passu charge (excluding F)
    H_DEBT = "H_debt"  # column H, first part: debt not backed by any assets offered as security
    H = "H"  # column H, second part: assets not offered as security
    I = "I"  # noqa: E741 - elimination of amounts counted more than once (negative)
    J = "J"  # total, C to H (plus I)
    K = "K"  # market value, exclusive-charge assets
    L = "L"  # book value, exclusive-charge assets where market value isn't available
    M = "M"  # market value, pari-passu assets
    N = "N"  # book value, pari-passu assets where market value isn't available
    O = "O"  # noqa: E741 - total value = K + L + M + N


class Section(StrEnum):
    ASSET = "asset"
    LIABILITY = "liability"


class RowKind(StrEnum):
    LINE = "line"  # an ordinary asset or liability line
    TOTAL = "total"  # the certificate's printed total for the section
    COVERED_DEBT = "covered_debt"  # "debt securities to which this certificate pertains"
    PARI_PASSU_OTHER_DEBT = "pari_passu_other_debt"  # other debt sharing the pari-passu charge
    INTEREST_ACCRUED = "interest_accrued"


class Row(BaseModel):
    model_config = ConfigDict(frozen=True)

    label: str
    section: Section
    kind: RowKind = RowKind.LINE
    values: dict[Col, Decimal] = Field(default_factory=dict)
    this_certificate: bool | None = None  # column E, Yes/No
    page: int | None = None  # where the row is printed, for citations

    def get(self, col: Col) -> Decimal:
        return self.values.get(col, Decimal(0))


class ReportedCover(BaseModel):
    """Cover ratios as printed on the certificate."""

    model_config = ConfigDict(frozen=True)

    exclusive_book: Decimal | None = None
    exclusive_market: Decimal | None = None
    pari_passu_book: Decimal | None = None
    pari_passu_market: Decimal | None = None


class Certificate(BaseModel):
    model_config = ConfigDict(frozen=True)

    issuer: str
    isin: str
    period_end: date
    unit: Unit
    rows: tuple[Row, ...]
    reported: ReportedCover = ReportedCover()
    reported_text: dict[str, str] = Field(default_factory=dict)  # cover cells exactly as printed
    decimals: int = Field(default=2, ge=0, le=6)  # precision the ratios are printed to
    source_doc: str | None = None

    def rows_in(self, section: Section, *kinds: RowKind) -> list[Row]:
        wanted = set(kinds) if kinds else {RowKind.LINE}
        return [r for r in self.rows if r.section is section and r.kind in wanted]
