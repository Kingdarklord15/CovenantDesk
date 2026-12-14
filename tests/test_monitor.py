from itertools import pairwise

import pytest
from hypothesis import given
from hypothesis import strategies as st

from covenantdesk.monitor.calibration import brier, ece, fit_isotonic
from covenantdesk.monitor.projection import project
from covenantdesk.monitor.simulate import make_set


def test_isotonic_is_monotone_and_matches_frequencies() -> None:
    scores = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]
    outcomes = [0, 1, 0, 0, 1, 1]
    iso = fit_isotonic(scores, outcomes)
    assert list(iso.values) == sorted(iso.values)
    assert iso(0.05) == pytest.approx(0.0)
    assert iso(0.99) == pytest.approx(1.0)


@given(st.lists(st.tuples(st.floats(0, 1), st.integers(0, 1)), min_size=1, max_size=60))
def test_isotonic_output_is_a_probability_and_non_decreasing(
    pairs: list[tuple[float, int]],
) -> None:
    iso = fit_isotonic([p for p, _ in pairs], [y for _, y in pairs])
    grid = [i / 20 for i in range(21)]
    out = [iso(x) for x in grid]
    assert all(0.0 <= v <= 1.0 for v in out)
    assert all(a <= b + 1e-12 for a, b in pairwise(out))


def test_ece_and_brier_on_known_values() -> None:
    assert ece([0.0, 1.0], [0, 1]) == 0.0
    assert ece([0.9, 0.9], [0, 0]) == pytest.approx(0.9)
    assert brier([0.5, 0.5], [0, 1]) == pytest.approx(0.25)


def test_projection_direction() -> None:
    rising = [2.0, 2.5, 3.0, 3.5]
    p = project(rising, threshold=4.0, ceiling=True)
    assert p is not None and p.projected > 3.5
    assert p.raw_probability > project([3.5, 3.0, 2.5, 2.0], 4.0, True).raw_probability  # type: ignore[union-attr]
    assert project([1.0, 2.0], 4.0, True) is None  # too short


def test_calibration_helps_on_simulated_histories() -> None:
    def scored(seed: int) -> tuple[list[float], list[int]]:
        raw, ys = [], []
        for s in make_set(1500, seed):
            p = project(s.history, s.threshold, s.ceiling)
            ok = p is not None and (p.last <= s.threshold if s.ceiling else p.last >= s.threshold)
            if p is not None and ok:
                raw.append(p.raw_probability)
                ys.append(int(s.breached_next))
        return raw, ys

    train, ytrain = scored(11)
    test, ytest = scored(12)
    iso = fit_isotonic(train, ytrain)
    assert ece([iso(p) for p in test], ytest) <= ece(test, ytest) + 0.005


def test_simulation_is_seeded() -> None:
    a, b = make_set(5, 3), make_set(5, 3)
    assert [s.next_value for s in a] == [s.next_value for s in b]
    assert [s.next_value for s in make_set(5, 4)] != [s.next_value for s in a]
