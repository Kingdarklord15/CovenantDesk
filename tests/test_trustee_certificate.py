from datetime import date
from decimal import Decimal

import pytest

from covenantdesk.ingest.trustee_certificate import parse_text

HEAD = "Security Coverage certificate ... Security Cover Certificate as on June 30, 2026"


@pytest.mark.parametrize(
    ("conclusion", "market", "book"),
    [
        (
            "The security cover provided by the Company is 1.12 times (Market value) of the amount "
            "borrowed through non-convertible debentures",
            Decimal("1.12"),
            None,
        ),
        (
            "The security cover provided by the Company on standalone is 1.1 times (market value) "
            "and 1.1 times (Book value) of the amount borrowed through",
            Decimal("1.1"),
            Decimal("1.1"),
        ),
        (
            "The security cover provided by the Company is 1.10 times (market value) and\n1.10 "
            "times (Book value) of the amount borrowed",
            Decimal("1.10"),
            Decimal("1.10"),
        ),
    ],
)
def test_conclusion(conclusion: str, market: Decimal, book: Decimal | None) -> None:
    t = parse_text(f"{HEAD} ... {conclusion} ...")
    assert t.as_on == date(2026, 6, 30)
    assert (t.market, t.book) == (market, book)


def test_missing_conclusion_is_an_error() -> None:
    with pytest.raises(ValueError, match="conclusion"):
        parse_text(HEAD)
