"""Project a covenant metric one quarter ahead and estimate the chance it breaches.

Deliberately simple and explainable: a damped linear trend over the last few quarters, with
the spread taken from the series' own quarter-on-quarter changes. The raw probability that
comes out assumes normal errors, which real covenant series don't have (they jump), so it is
calibrated with isotonic regression on simulated histories before anyone sees it.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

MIN_HISTORY = 3


@dataclass(frozen=True)
class Projection:
    last: float
    projected: float
    spread: float  # one-quarter standard deviation used
    raw_probability: float  # P(breach next quarter), normal approximation
    quarters_used: int


def _slope(values: Sequence[float]) -> float:
    n = len(values)
    xs = range(n)
    mx, my = (n - 1) / 2, sum(values) / n
    den = sum((x - mx) ** 2 for x in xs)
    return (
        0.0 if den == 0 else sum((x - mx) * (y - my) for x, y in zip(xs, values, strict=True)) / den
    )


def _phi(z: float) -> float:
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def project(
    history: Sequence[float],
    threshold: float,
    ceiling: bool,
    window: int = 4,
    damping: float = 0.5,
    floor_spread: float = 0.0,
) -> Projection | None:
    """``ceiling``: the covenant is "value <= threshold" (a breach is going above it)."""
    if len(history) < MIN_HISTORY:
        return None
    recent = list(history[-window:])
    slope = _slope(recent) * damping
    projected = recent[-1] + slope
    changes = [b - a for a, b in pairwise(recent)]
    spread = math.sqrt(sum(c * c for c in changes) / len(changes)) if changes else 0.0
    spread = max(spread, floor_spread, 1e-9)
    z = (threshold - projected) / spread
    p = 1 - _phi(z) if ceiling else _phi(z)
    return Projection(recent[-1], projected, spread, p, len(recent))
