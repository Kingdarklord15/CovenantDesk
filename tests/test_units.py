from decimal import Decimal

import pytest

from covenantdesk.metrics import Unit, from_rupees, to_rupees


@pytest.mark.parametrize(
    ("header", "unit"),
    [
        ("(₹ in crore)", Unit.CRORE),
        ("Rs. in Crores", Unit.CRORE),
        ("(₹ in lakhs)", Unit.LAKH),
        ("Rs in lacs", Unit.LAKH),
        ("(INR in million)", Unit.MILLION),
        ("₹ mn", Unit.MILLION),
        ("(₹ '000)", Unit.THOUSAND),
        ("Amount in Rupees", Unit.RUPEES),
    ],
)
def test_parse_unit_from_header(header: str, unit: Unit) -> None:
    assert Unit.parse(header) is unit


def test_unknown_unit_is_an_error() -> None:
    with pytest.raises(ValueError):
        Unit.parse("in billions of dollars")


def test_lakh_crore_round_trip() -> None:
    assert to_rupees(Decimal("1"), Unit.CRORE) == to_rupees(Decimal("100"), Unit.LAKH)
    assert from_rupees(to_rupees(Decimal("123.45"), Unit.LAKH), Unit.CRORE) == Decimal("1.2345")
