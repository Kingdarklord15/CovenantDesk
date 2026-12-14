from datetime import date
from decimal import Decimal

import pytest

from covenantdesk.certificate import (
    Charge,
    Col,
    Row,
    ValueBasis,
    arithmetic_issues,
    cover,
    reported_cover,
)
from covenantdesk.recon.tieout import TieStatus, matches_at, printed_decimals, round_to, tie
from tests.sample_certificate import ROWS, certificate, d

EXCL, PP = Charge.EXCLUSIVE, Charge.PARI_PASSU
BOOK, MKT = ValueBasis.BOOK, ValueBasis.MARKET


@pytest.mark.parametrize(
    ("charge", "basis", "expected"),
    [
        (EXCL, BOOK, d(1300) / d(1040)),
        (EXCL, MKT, d(1300) / d(1040)),  # all exclusive assets at book (column L)
        (PP, BOOK, d(500) / d(410)),
        (PP, MKT, d(650) / d(410)),
    ],
)
def test_cover(charge: Charge, basis: ValueBasis, expected: Decimal) -> None:
    assert cover(certificate(), charge, basis) == expected


def test_interest_accrued_is_in_the_denominator() -> None:
    assert cover(certificate(), EXCL, BOOK, include_interest=False) == d(1300) / d(1000)


def test_no_debt_means_no_cover() -> None:
    rows = tuple(r for r in ROWS if r.section == "asset")
    assert cover(certificate(rows=rows), EXCL, BOOK) is None


def test_printed_cover_ties_out_at_two_decimals() -> None:
    cert = certificate()
    for charge in Charge:
        for basis in ValueBasis:
            result = tie(
                f"{charge}/{basis}",
                cert.period_end,
                cover(cert, charge, basis),
                reported_cover(cert, charge, basis),
            )
            assert result.status is TieStatus.MATCH, result


def test_clean_certificate_adds_up() -> None:
    assert arithmetic_issues(certificate()) == []


def test_bad_row_total_is_caught() -> None:
    bad = list(ROWS)
    bad[0] = Row(
        label=bad[0].label, section=bad[0].section, values={**bad[0].values, Col.J: d(1510)}
    )
    issues = arithmetic_issues(certificate(rows=tuple(bad)))
    # The row's own total is wrong, and so the section's column J total no longer adds up.
    assert [(i.row, i.check, i.difference) for i in issues] == [
        ("Loans / receivables", "J = C..H + I", d(10)),
        ("Total", "column J total", d(-10)),
    ]


def test_unit_slip_on_one_line_breaks_the_section_total() -> None:
    # Cash entered in lakh (100 crore = 10,000 lakh) while the rest is in crore.
    bad = list(ROWS)
    bad[1] = Row(
        label=bad[1].label,
        section=bad[1].section,
        values={k: v * 100 for k, v in bad[1].values.items()},
    )
    issues = arithmetic_issues(certificate(rows=tuple(bad)))
    assert {i.check for i in issues} >= {"column C total", "column J total"}


# --- Tie-out ----------------------------------------------------------------------------------


def test_printed_decimals() -> None:
    assert printed_decimals(d("2.40")) == 2
    assert printed_decimals(d("3")) == 0
    assert printed_decimals(Decimal("1E+2")) == 0


def test_round_half_up() -> None:
    assert round_to(d("2.405"), 2) == d("2.41")
    assert round_to(d("-2.405"), 2) == d("-2.41")


def test_tie_statuses() -> None:
    day = date(2026, 9, 30)
    assert tie("x", day, d("2.4149"), d("2.41")).status is TieStatus.MATCH
    b = tie("x", day, d("2.4151"), d("2.41"))
    assert b.status is TieStatus.BREAK
    assert b.difference == d("0.01")
    assert tie("x", day, None, d("2.41")).status is TieStatus.OURS_MISSING
    assert tie("x", day, d("2.41"), None).status is TieStatus.THEIRS_MISSING


def test_explicit_decimals_override_printed() -> None:
    assert tie("x", date(2026, 9, 30), d("2.4"), d("2"), decimals=0).status is TieStatus.MATCH
    assert matches_at(d("1.2195"), d("1.22"), 2)
