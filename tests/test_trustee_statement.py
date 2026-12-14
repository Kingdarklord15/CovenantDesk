from decimal import Decimal

import pytest

from covenantdesk.certificate import Col, Row, RowKind, arithmetic_issues
from covenantdesk.ingest.trustee_statement import (
    LAYOUT_BY_LETTERS,
    _column_for,
    _join_fragments,
    parse_number,
)
from tests.sample_certificate import certificate, d


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("1,41,844.64", Decimal("141844.64")),
        ("-1,982.76", Decimal("-1982.76")),  # in the trustee's copy a minus sign is real
        ("(1,706.84)", Decimal("-1706.84")),
        ("-", None),
        ("NIL", None),
        ("`", None),
    ],
)
def test_parse_number(text: str, value: Decimal | None) -> None:
    assert parse_number(text) == value


def test_number_fragments_are_joined() -> None:
    # '1 31 804 74' printed as separate words with the separators lost.
    frags = [
        (237.0, 238.0, "1"),
        (239.0, 241.0, "31"),
        (242.0, 245.0, "804"),
        (246.0, 248.0, "74"),
        (267.0, 269.0, "31"),
    ]
    assert [t for _, _, t in _join_fragments(frags)] == ["1,31,804.74", "31"]


@pytest.mark.parametrize(
    ("header", "col"),
    [
        (
            "Pari-Passu Charge Assets shared by pari passu debt holder (includes debt for which "
            "this certificate is issued)",
            Col.F,
        ),
        ("Pari-Passu Charge Debt for which this certificate being issued Yes/No", "E"),
        ("Exclusive Charge Debt for which this certificate being issued", Col.C),
        ("Debt not backed by any asset offered as security", Col.H_DEBT),
        ("(Total C to J)", Col.J),
        ("Carrying/ book value for pari passu charge assets", Col.N),
    ],
)
def test_columns_are_identified_by_header_text(header: str, col: object) -> None:
    assert _column_for(header, 0, False) == col


def test_known_layouts() -> None:
    assert len(LAYOUT_BY_LETTERS[16]) == 16 and LAYOUT_BY_LETTERS[16][9] is Col.H_DEBT
    assert len(LAYOUT_BY_LETTERS[15]) == 15 and LAYOUT_BY_LETTERS[15][9] is Col.J


def test_rounding_allowance_for_copies_in_a_larger_unit() -> None:
    rows = list(certificate().rows)
    total = next(i for i, r in enumerate(rows) if r.kind is RowKind.TOTAL)
    t = rows[total]
    rows[total] = Row(
        label=t.label,
        section=t.section,
        kind=t.kind,
        values={**t.values, Col.C: t.values[Col.C] + d("0.01")},
    )
    cert = certificate(rows=tuple(rows))
    assert arithmetic_issues(cert)  # exact: off by a paisa
    assert arithmetic_issues(cert, Decimal("0.01")) == []  # 2 items summed, 0.01 each allowed
    rows[total] = Row(
        label=t.label,
        section=t.section,
        kind=t.kind,
        values={**t.values, Col.C: t.values[Col.C] + d("0.05")},
    )
    assert arithmetic_issues(certificate(rows=tuple(rows)), Decimal("0.01"))  # more than that
