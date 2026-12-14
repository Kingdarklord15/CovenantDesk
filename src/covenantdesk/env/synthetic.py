"""Seeded synthetic issuers with planted reporting errors, for measuring detection and
explanation. Every case carries its ground-truth label.

The issuer's reported figures are computed by the same code as ours, then one realistic error is
planted. Cases whose error doesn't change any printed figure are regenerated, so every planted
error is visible at the printed precision.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum

from covenantdesk.covenants import expression
from covenantdesk.covenants.evaluate import check_covenant, resolve_variant
from covenantdesk.covenants.model import Binding, Covenant, Frequency, Measurement
from covenantdesk.metrics import Basis, Period, Unit, to_rupees
from covenantdesk.recon.playbook import (
    CauseKind,
    alternative_variants,
    quarter_before,
    rounded_value,
)
from covenantdesk.recon.tieout import round_to

QUARTERS = [
    date(2024, 12, 31),
    date(2025, 3, 31),
    date(2025, 6, 30),
    date(2025, 9, 30),
    date(2025, 12, 31),
    date(2026, 3, 31),
    date(2026, 6, 30),
    date(2026, 9, 30),
]
REPORTED_QUARTERS = QUARTERS[4:]


class Planted(StrEnum):
    CLEAN = "clean"
    DEFINITION = CauseKind.DEFINITION.value
    MEASUREMENT = CauseKind.MEASUREMENT.value
    BASIS = CauseKind.BASIS.value
    UNIT_SLIP = CauseKind.UNIT_SLIP.value
    STALE_QUARTER = CauseKind.STALE_QUARTER.value
    ROUNDING = CauseKind.ROUNDING.value  # benign: computed from amounts rounded to crore
    TYPO = "typo"  # an arbitrary wrong number: should be detected but not explained
    COMPOUND = "compound"  # two systematic changes at once: should stay unexplained


@dataclass
class Case:
    seed: int
    covenant: Covenant
    history: list[Period]
    reported: dict[date, Decimal]
    decimals: int
    planted: Planted
    affected: list[date] = field(default_factory=list)
    detail: str = ""


def _cr(rng: random.Random, low: float, high: float) -> Decimal:
    return to_rupees(Decimal(str(round(rng.uniform(low, high), 2))), Unit.CRORE)


def make_history(rng: random.Random) -> list[Period]:
    equity = rng.uniform(3000, 9000)
    leverage = rng.uniform(2.0, 5.0)
    group = rng.uniform(1.05, 1.35)  # consolidated / standalone scale
    out: list[Period] = []
    for i, q in enumerate(QUARTERS):
        e = equity * (1 + 0.02 * i) * rng.uniform(0.98, 1.02)
        debt = e * leverage * rng.uniform(0.95, 1.05)
        pbt = e * rng.uniform(0.02, 0.06)
        for basis, scale in ((Basis.STANDALONE, 1.0), (Basis.CONSOLIDATED, group)):
            s = scale
            out.append(
                Period(
                    issuer="SYN",
                    period_end=q,
                    months=3,
                    basis=basis,
                    total_equity=_cr(rng, e * s, e * s),
                    goodwill=_cr(rng, 0, e * 0.03 * s),
                    intangible_assets=_cr(rng, 10, e * 0.02 * s),
                    deferred_tax_assets=_cr(rng, 5, e * 0.02 * s),
                    debt_securities=_cr(rng, debt * 0.3 * s, debt * 0.5 * s),
                    borrowings_other=_cr(rng, debt * 0.4 * s, debt * 0.6 * s),
                    subordinated_liabilities=_cr(rng, 0, debt * 0.08 * s),
                    lease_liabilities=_cr(rng, 20, e * 0.05 * s),
                    interest_accrued_on_borrowings=_cr(rng, debt * 0.005 * s, debt * 0.02 * s),
                    cash_and_equivalents=_cr(rng, debt * 0.02 * s, debt * 0.08 * s),
                    bank_balances_other=_cr(rng, 0, debt * 0.03 * s),
                    liquid_investments=_cr(rng, 0, debt * 0.04 * s),
                    gross_stage3_assets=_cr(rng, debt * 0.01 * s, debt * 0.05 * s),
                    gross_advances=_cr(rng, debt * 1.05 * s, debt * 1.15 * s),
                    net_stage3_assets=_cr(rng, debt * 0.005 * s, debt * 0.02 * s),
                    net_advances=_cr(rng, debt * 1.0 * s, debt * 1.1 * s),
                    capital_adequacy_ratio=Decimal(str(round(rng.uniform(0.16, 0.26), 4))),
                    other_income=_cr(rng, 0, pbt * 0.2 * s),
                    finance_costs=_cr(rng, debt * 0.018 * s, debt * 0.025 * s),
                    depreciation_amortisation=_cr(rng, 5, e * 0.01 * s),
                    exceptional_items=_cr(rng, 0, pbt * 0.1 * s),
                    profit_before_tax=_cr(rng, pbt * s, pbt * s),
                )
            )
    return out


def _covenant(rng: random.Random, which: int) -> tuple[Covenant, int]:
    source = {"doc": "IM_SYN.pdf", "page": 12, "quote": "synthetic covenant for evaluation"}
    base = {
        "id": f"SYN/cov-{which}",
        "isin": "INE000S07011",
        "type": "financial_ratio",
        "source": source,
    }
    if which == 0:
        defs = {
            "debt": Binding(variant=rng.choice(["debt.gross", "debt.incl_lease_liabilities"])),
            "tnw": Binding(variant=rng.choice(["tnw.standard", "tnw.excl_deferred_tax_assets"])),
        }
        cov = {
            "expression": "debt / tnw",
            "comparator": "<=",
            "threshold": "6",
            "definitions": defs,
        }
        return Covenant.model_validate({**base, **cov}), 2
    if which == 1:
        cov = {
            "expression": "net_debt / ebitda",
            "comparator": "<=",
            "threshold": "40",
            "measurement": "ttm",
        }
        return Covenant.model_validate({**base, **cov}), 2
    if which == 2:
        cov = {
            "expression": "gnpa_ratio",
            "comparator": "<=",
            "threshold": "6",
            "threshold_kind": "percent",
        }
        return Covenant.model_validate({**base, **cov}), 4
    cov = {
        "expression": "capital_adequacy_ratio.reported",
        "comparator": ">=",
        "threshold": "15",
        "threshold_kind": "percent",
    }
    return Covenant.model_validate({**base, **cov}), 4


def _values(cov: Covenant, history: list[Period], decimals: int) -> dict[date, Decimal] | None:
    anytime = cov.model_copy(update={"frequency": Frequency.QUARTERLY})
    out: dict[date, Decimal] = {}
    for q in REPORTED_QUARTERS:
        v = check_covenant(anytime, history, q).value
        if v is None:
            return None
        out[q] = round_to(v, decimals)
    return out


def _plant(
    rng: random.Random,
    kind: Planted,
    cov: Covenant,
    history: list[Period],
    true: dict[date, Decimal],
    decimals: int,
) -> tuple[dict[date, Decimal], list[date], str] | None:
    if kind is Planted.CLEAN:
        return dict(true), [], ""

    if kind is Planted.ROUNDING:
        values: dict[date, Decimal] = {}
        for q in REPORTED_QUARTERS:
            v = rounded_value(cov, history, q)
            if v is None:
                return None
            values[q] = round_to(v, decimals)
        if values == true:
            return None
        return values, [q for q in true if values[q] != true[q]], "rounded to crore"

    if kind is Planted.COMPOUND:
        assert cov.expression is not None
        term = expression.terms(expression.parse(cov.expression))[0]
        current, _ = resolve_variant(cov, term)
        alternatives = alternative_variants(current)
        if not alternatives:
            return None
        other = Basis.CONSOLIDATED if cov.basis is Basis.STANDALONE else Basis.STANDALONE
        d = {**cov.definitions, term: Binding(variant=rng.choice(alternatives))}
        alt = cov.model_copy(update={"definitions": d, "basis": other})
        compound = _values(alt, history, decimals)
        if compound is None or compound == true:
            return None
        return compound, [q for q in true if compound[q] != true[q]], f"{d[term].variant}+{other}"

    if kind in (Planted.DEFINITION, Planted.MEASUREMENT, Planted.BASIS):
        options: list[tuple[Covenant, str]] = []
        if kind is Planted.DEFINITION:
            assert cov.expression is not None
            for term in expression.terms(expression.parse(cov.expression)):
                current, _ = resolve_variant(cov, term)
                for variant in alternative_variants(current):
                    d = {**cov.definitions, term: Binding(variant=variant)}
                    options.append((cov.model_copy(update={"definitions": d}), f"{term}={variant}"))
        elif kind is Planted.MEASUREMENT:
            options = [
                (cov.model_copy(update={"measurement": m}), str(m))
                for m in Measurement
                if m != cov.measurement
            ]
        else:
            other = Basis.CONSOLIDATED if cov.basis is Basis.STANDALONE else Basis.STANDALONE
            options = [(cov.model_copy(update={"basis": other}), str(other))]
        rng.shuffle(options)
        for alt, detail in options:
            planted = _values(alt, history, decimals)
            if planted is not None and planted != true:
                return planted, [q for q in true if planted[q] != true[q]], detail
        return None

    at = rng.choice(REPORTED_QUARTERS)
    reported = dict(true)
    if kind is Planted.STALE_QUARTER:
        anytime = cov.model_copy(update={"frequency": Frequency.QUARTERLY})
        v = check_covenant(anytime, history, quarter_before(at)).value
        if v is None:
            return None
        reported[at] = round_to(v, decimals)
        detail = f"{at} reports previous quarter"
    elif kind is Planted.UNIT_SLIP:
        anytime = cov.model_copy(update={"frequency": Frequency.QUARTERLY})
        result = check_covenant(anytime, history, at)
        terms = {t.term: t.value for t in result.terms if t.value is not None}
        term = rng.choice(sorted(terms))
        factor = rng.choice([Decimal(100), Decimal("0.01")])
        assert cov.expression is not None
        try:
            v = expression.evaluate(
                expression.parse(cov.expression), {**terms, term: terms[term] * factor}
            )
        except expression.NotMeaningful:
            return None
        reported[at] = round_to(v, decimals)
        detail = f"{term} x{factor} at {at}"
    else:  # TYPO
        step = Decimal(1).scaleb(-decimals)
        reported[at] = true[at] + step * rng.choice([-1, 1]) * rng.randint(1, 40)
        detail = f"typo at {at}"
    if reported[at] == true[at]:
        return None
    return reported, [at], detail


def make_case(seed: int, kind: Planted | None = None) -> Case:
    """Deterministic for a given seed (and kind)."""
    rng = random.Random(seed)
    for _ in range(200):
        chosen = kind or rng.choice(list(Planted))
        history = make_history(rng)
        cov, decimals = _covenant(rng, rng.randrange(4))
        true = _values(cov, history, decimals)
        if true is None:
            continue
        planted = _plant(rng, chosen, cov, history, true, decimals)
        if planted is None:
            continue
        reported, affected, detail = planted
        return Case(seed, cov, history, reported, decimals, chosen, affected, detail)
    raise RuntimeError(f"couldn't build a {kind} case for seed {seed}")
