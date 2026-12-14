"""A hand-made Annex-VA certificate (₹ crore) whose figures are easy to check by hand.

Exclusive: assets C = 1,200 + 100 = 1,300; debt C = 1,000 + 40 interest = 1,040 -> 1.25x
Pari-passu book: assets F = 500; debt F = 300 + 100 other + 10 interest = 410 -> 1.2195x
Pari-passu market: M = 650 -> 650 / 410 = 1.5854x
"""

from datetime import date
from decimal import Decimal

from covenantdesk.certificate import Certificate, Col, ReportedCover, Row, RowKind, Section
from covenantdesk.metrics import Unit


def d(x: str | int) -> Decimal:
    return Decimal(str(x))


def row(label: str, section: Section, kind: RowKind = RowKind.LINE, **cols: str | int) -> Row:
    return Row(
        label=label, section=section, kind=kind, values={Col(k): d(v) for k, v in cols.items()}
    )


A, L = Section.ASSET, Section.LIABILITY

ROWS = (
    row("Loans / receivables", A, C=1200, H=300, J=1500, L=1200, O=1200),
    row("Cash and bank balances", A, C=100, H=50, J=150, L=100, O=100),
    row("Property", A, F=500, H=200, J=700, M=650, O=650),
    row("Total", A, RowKind.TOTAL, C=1300, F=500, H=550, J=2350, L=1300, M=650, O=1950),
    row(
        "Debt securities to which this certificate pertains",
        L,
        RowKind.COVERED_DEBT,
        C=1000,
        F=300,
        J=1300,
    ),
    row("Other debt sharing pari-passu charge", L, RowKind.PARI_PASSU_OTHER_DEBT, F=100, J=100),
    row("Interest accrued", L, RowKind.INTEREST_ACCRUED, C=40, F=10, J=50),
    row("Other debt", L, H=400, J=400),
    row("Total", L, RowKind.TOTAL, C=1040, F=410, H=400, J=1850),
)


def certificate(**overrides: object) -> Certificate:
    data: dict[str, object] = {
        "issuer": "DEMO",
        "isin": "INE000X07012",
        "period_end": date(2026, 9, 30),
        "unit": Unit.CRORE,
        "rows": ROWS,
        "reported": ReportedCover(
            exclusive_book=d("1.25"),
            exclusive_market=d("1.25"),
            pari_passu_book=d("1.22"),
            pari_passu_market=d("1.59"),
        ),
    }
    data.update(overrides)
    return Certificate.model_validate(data)
