from datetime import date
from decimal import Decimal

import pytest

from covenantdesk.covenants import Frequency, check_covenant
from covenantdesk.env.synthetic import REPORTED_QUARTERS, Planted, make_case
from covenantdesk.recon.playbook import CauseKind, explain_break, quarter_before
from covenantdesk.recon.tieout import round_to, tie
from tests.conftest import make_quarter
from tests.test_covenants import covenant, history

AS_OF = date(2026, 9, 30)


def test_definition_cause_found_on_hand_made_figures() -> None:
    hist = history()
    # Issuer included lease liabilities: 21200 / 4850 = 4.37 (we compute 21000 / 4850 = 4.33).
    reported = {q.period_end: round_to(Decimal(21200) / Decimal(4850), 2) for q in hist}
    causes = explain_break(covenant(), hist, reported, AS_OF)
    assert [c.kind for c in causes] == [CauseKind.DEFINITION]
    assert "debt.incl_lease_liabilities" in causes[0].description
    assert set(causes[0].recomputed) == set(reported)  # checked in every quarter


def test_systematic_cause_must_hold_in_every_quarter() -> None:
    hist = history()
    reported = {q.period_end: round_to(Decimal(21000) / Decimal(4850), 2) for q in hist}
    reported[AS_OF] = round_to(Decimal(21200) / Decimal(4850), 2)  # only one quarter differs
    causes = explain_break(covenant(), hist, reported, AS_OF)
    assert CauseKind.DEFINITION not in {c.kind for c in causes}


def test_stale_quarter_on_hand_made_figures() -> None:
    hist = history()
    hist[-1] = make_quarter(AS_OF, total_equity=Decimal(6000) * 10**7)
    prev = round_to(Decimal(21000) / Decimal(4850), 2)
    reported = {AS_OF: prev}
    assert tie("debt/tnw", AS_OF, Decimal(21000) / Decimal(5850), prev).is_break
    kinds = {c.kind for c in explain_break(covenant(), hist, reported, AS_OF)}
    assert CauseKind.STALE_QUARTER in kinds


def test_quarter_before() -> None:
    assert quarter_before(date(2026, 3, 31)) == date(2025, 12, 31)
    assert quarter_before(date(2026, 12, 31)) == date(2026, 9, 30)


def test_cases_are_deterministic() -> None:
    a, b = make_case(7), make_case(7)
    assert (a.planted, a.reported, a.affected) == (b.planted, b.reported, b.affected)


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize(
    "kind",
    [
        Planted.DEFINITION,
        Planted.MEASUREMENT,
        Planted.BASIS,
        Planted.UNIT_SLIP,
        Planted.STALE_QUARTER,
    ],
)
def test_planted_cause_is_recovered(kind: Planted, seed: int) -> None:
    case = make_case(seed, kind)
    at = case.affected[0]
    causes = explain_break(case.covenant, case.history, case.reported, at, case.decimals)
    assert kind.value in {c.kind.value for c in causes}, case.detail


def test_clean_case_has_no_breaks() -> None:
    case = make_case(3, Planted.CLEAN)
    anytime = case.covenant.model_copy(update={"frequency": Frequency.QUARTERLY})
    for q in REPORTED_QUARTERS:
        value = check_covenant(anytime, case.history, q).value
        assert not tie("x", q, value, case.reported[q], case.decimals).is_break
