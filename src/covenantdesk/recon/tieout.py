"""Compare our figure with the issuer's at the precision the issuer printed.

If the issuer prints 2.41, our 2.4149 matches and our 2.4151 doesn't. A fixed tolerance
(say 1%) would hide small but real errors and flag rounding noise on small numbers; comparing at
the printed precision does neither.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class TieStatus(StrEnum):
    MATCH = "match"
    BREAK = "break"
    OURS_MISSING = "ours_missing"  # we couldn't compute it
    THEIRS_MISSING = "theirs_missing"  # the issuer didn't report it


def printed_decimals(value: Decimal) -> int:
    """Decimal places as printed: Decimal('2.40') -> 2, Decimal('3') -> 0."""
    exponent = value.as_tuple().exponent
    assert isinstance(exponent, int), "not a finite number"
    return max(0, -exponent)


def round_to(value: Decimal, decimals: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)


class TieOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    figure: str
    period_end: date
    ours: Decimal | None
    theirs: Decimal | None
    decimals: int | None
    status: TieStatus
    difference: Decimal | None = None  # ours (rounded) - theirs

    @property
    def is_break(self) -> bool:
        return self.status is TieStatus.BREAK


def tie(
    figure: str,
    period_end: date,
    ours: Decimal | None,
    theirs: Decimal | None,
    decimals: int | None = None,
) -> TieOut:
    if theirs is None:
        return TieOut(
            figure=figure,
            period_end=period_end,
            ours=ours,
            theirs=None,
            decimals=decimals,
            status=TieStatus.THEIRS_MISSING,
        )
    places = printed_decimals(theirs) if decimals is None else decimals
    if ours is None:
        return TieOut(
            figure=figure,
            period_end=period_end,
            ours=None,
            theirs=theirs,
            decimals=places,
            status=TieStatus.OURS_MISSING,
        )
    diff = round_to(ours, places) - round_to(theirs, places)
    return TieOut(
        figure=figure,
        period_end=period_end,
        ours=ours,
        theirs=theirs,
        decimals=places,
        status=TieStatus.MATCH if diff == 0 else TieStatus.BREAK,
        difference=diff,
    )


def matches_at(value: Decimal, theirs: Decimal, decimals: int) -> bool:
    return round_to(value, decimals) == round_to(theirs, decimals)
