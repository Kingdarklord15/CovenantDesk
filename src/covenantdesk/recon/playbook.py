"""Explain a covenant break by recomputation.

When our figure doesn't match the issuer's, each candidate cause is tried by recomputing the
figure that way. A cause is accepted only if the recomputed figure equals the issuer's at the
precision they printed. Nothing is accepted on plausibility alone.

Causes are of two kinds:

* **Systematic** - a choice the issuer makes every quarter (which definition of a term, TTM vs
  annualised, standalone vs consolidated). It must reproduce the issuer's figure in *every*
  reported quarter, not just the one that broke.
* **One-off** - a slip in a single quarter (a term entered in lakh instead of crore, last
  quarter's figure carried forward). It must reproduce the broken quarter only.

Only one change is tried at a time. If two changes are needed together, the break stays
unexplained and goes to a person, which is better than a confident wrong story.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from covenantdesk.covenants import expression
from covenantdesk.covenants.evaluate import check_covenant, resolve_variant
from covenantdesk.covenants.model import Binding, Covenant, Frequency, Measurement
from covenantdesk.metrics import VARIANTS, Basis, Period
from covenantdesk.recon.tieout import matches_at, printed_decimals


class CauseKind(StrEnum):
    DEFINITION = "definition"
    MEASUREMENT = "measurement"
    BASIS = "basis"
    UNIT_SLIP = "unit_slip"
    STALE_QUARTER = "stale_quarter"
    ROUNDING = "rounding"  # benign: issuer computed from figures rounded to whole crore


SYSTEMATIC = {CauseKind.DEFINITION, CauseKind.MEASUREMENT, CauseKind.BASIS, CauseKind.ROUNDING}
BENIGN = {CauseKind.ROUNDING}
RATIO_VARIANTS = {
    "gnpa_ratio.stage3",
    "nnpa_ratio.stage3",
    "capital_adequacy_ratio.reported",
    "tier1_ratio.reported",
    "gross_stage3_ratio.reported",
    "net_stage3_ratio.reported",
}
CRORE = Decimal(10_000_000)
UNIT_FACTORS = (Decimal(100), Decimal("0.01"))  # crore entered as lakh, and the reverse


class Cause(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: CauseKind
    description: str
    recomputed: dict[date, Decimal]  # the figure recomputed this way, per quarter checked


def _value(cov: Covenant, history: Sequence[Period], at: date) -> Decimal | None:
    # Frequency and first test date don't matter when reproducing a reported figure.
    anytime = cov.model_copy(update={"frequency": Frequency.QUARTERLY, "first_test_date": None})
    return check_covenant(anytime, history, at).value


def quarter_before(day: date) -> date:
    return {
        (3, 31): date(day.year - 1, 12, 31),
        (6, 30): date(day.year, 3, 31),
        (9, 30): date(day.year, 6, 30),
        (12, 31): date(day.year, 9, 30),
    }[(day.month, day.day)]


def alternative_variants(variant: str) -> list[str]:
    family = variant.split(".")[0]
    return sorted(
        v
        for v in VARIANTS
        if v.startswith(f"{family}.") and v != variant and not v.endswith(".reported")
    )


def _systematic_candidates(cov: Covenant) -> Iterator[tuple[CauseKind, str, Covenant]]:
    assert cov.expression is not None
    for term in expression.terms(expression.parse(cov.expression)):
        current, _ = resolve_variant(cov, term)
        for alt in alternative_variants(current):
            definitions = {**cov.definitions, term: Binding(variant=alt)}
            yield (
                CauseKind.DEFINITION,
                f"issuer used {term} = {alt} (we used {current})",
                cov.model_copy(update={"definitions": definitions}),
            )
    for m in Measurement:
        if m is not cov.measurement:
            yield (
                CauseKind.MEASUREMENT,
                f"issuer measured {m} (covenant says {cov.measurement})",
                cov.model_copy(update={"measurement": m}),
            )
    for b in Basis:
        if b is not cov.basis:
            yield (
                CauseKind.BASIS,
                f"issuer used {b} figures (covenant says {cov.basis})",
                cov.model_copy(update={"basis": b}),
            )


def rounded_value(cov: Covenant, history: Sequence[Period], at: date) -> Decimal | None:
    """The figure recomputed from rupee amounts rounded to whole crore, as many issuers do."""
    result = check_covenant(
        cov.model_copy(update={"frequency": Frequency.QUARTERLY, "first_test_date": None}),
        history,
        at,
    )
    if not result.terms or any(t.value is None for t in result.terms):
        return None
    assert cov.expression is not None
    rounded: dict[str, Decimal] = {}
    for t in result.terms:
        assert t.value is not None
        if t.variant in RATIO_VARIANTS:
            rounded[t.term] = t.value
        else:
            rounded[t.term] = (t.value / CRORE).quantize(Decimal(1), rounding=ROUND_HALF_UP) * CRORE
    try:
        return expression.evaluate(expression.parse(cov.expression), rounded)
    except expression.NotMeaningful:
        return None


def _unit_slip_values(
    cov: Covenant, history: Sequence[Period], at: date
) -> Iterator[tuple[str, Decimal]]:
    result = check_covenant(
        cov.model_copy(update={"frequency": Frequency.QUARTERLY, "first_test_date": None}),
        history,
        at,
    )
    if any(t.value is None for t in result.terms) or not result.terms:
        return
    assert cov.expression is not None
    parsed = expression.parse(cov.expression)
    base = {t.term: t.value for t in result.terms if t.value is not None}
    for term in base:
        for factor in UNIT_FACTORS:
            scaled = {**base, term: base[term] * factor}
            try:
                value = expression.evaluate(parsed, scaled)
            except expression.NotMeaningful:
                continue
            label = "x100 (lakh read as crore)" if factor > 1 else "/100 (crore read as lakh)"
            yield f"{term} entered {label} in {at:%b %Y}", value


def explain_break(
    cov: Covenant,
    history: Sequence[Period],
    reported: Mapping[date, Decimal],
    at: date,
    decimals: int | None = None,
) -> list[Cause]:
    """Causes that reproduce the issuer's figure for quarter ``at``, simplest first."""
    places = decimals if decimals is not None else printed_decimals(reported[at])
    causes: list[Cause] = []

    for kind, description, alt in _systematic_candidates(cov):
        recomputed: dict[date, Decimal] = {}
        for day, theirs in reported.items():
            value = _value(alt, history, day)
            if value is None or not matches_at(value, theirs, places):
                break
            recomputed[day] = value
        else:
            causes.append(Cause(kind=kind, description=description, recomputed=recomputed))

    rounded: dict[date, Decimal] = {}
    for day, theirs in reported.items():
        value = rounded_value(cov, history, day)
        if value is None or not matches_at(value, theirs, places):
            break
        rounded[day] = value
    else:
        causes.append(
            Cause(
                kind=CauseKind.ROUNDING,
                description="issuer computed from amounts rounded to whole crore (benign)",
                recomputed=rounded,
            )
        )

    for description, value in _unit_slip_values(cov, history, at):
        if matches_at(value, reported[at], places):
            causes.append(
                Cause(kind=CauseKind.UNIT_SLIP, description=description, recomputed={at: value})
            )

    try:
        previous = quarter_before(at)
    except KeyError:
        previous = None
    if previous is not None:
        value = _value(cov, history, previous)
        if value is not None and matches_at(value, reported[at], places):
            causes.append(
                Cause(
                    kind=CauseKind.STALE_QUARTER,
                    description=f"{at:%b %Y} figure equals the {previous:%b %Y} figure",
                    recomputed={at: value},
                )
            )
    return causes


def explain_restatement(
    earlier: Decimal, later: Decimal, period: Period, decimals: int = 2
) -> list[str]:
    """Line items whose value equals the gap between two printings of the same figure.

    Issuers sometimes change a definition and restate the comparative (e.g. stop deducting
    deferred tax assets from net worth). If the gap equals one balance-sheet line exactly,
    that line is the likely change. Amounts are in the period's own units.
    """
    gap = later - earlier
    step = Decimal(1).scaleb(-decimals)
    found = []
    for name in Period.line_items():
        value = getattr(period, name)
        if value is None or value == 0 or name in Period.RATIO_FIELDS:
            continue
        if abs(abs(gap) - value) <= step:
            found.append(f"{'added back' if gap > 0 else 'newly deducted'} {name}")
    return found
