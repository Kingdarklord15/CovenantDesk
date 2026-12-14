"""Isotonic calibration and expected calibration error, in plain Python.

A raw score (e.g. a normal-approximation breach probability) is only useful if "0.3" means
"breaches about 30% of the time". Isotonic regression (pool adjacent violators) learns the
monotone map from score to observed frequency; ECE measures how far a set of probabilities is
from the frequencies it claims.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Isotonic:
    """A fitted non-decreasing step function from score to probability."""

    knots: tuple[float, ...]  # right edge (largest score) of each block
    values: tuple[float, ...]  # probability for scores up to that edge

    def __call__(self, score: float) -> float:
        if not self.knots:
            return score
        i = bisect_right(self.knots, score)
        if i == 0:
            return self.values[0]
        if i >= len(self.knots):
            return self.values[-1]
        # Interpolate between block edges so the map isn't needlessly coarse.
        x0, x1 = self.knots[i - 1], self.knots[i]
        y0, y1 = self.values[i - 1], self.values[i]
        return y0 if x1 == x0 else y0 + (y1 - y0) * (score - x0) / (x1 - x0)


def fit_isotonic(scores: Sequence[float], outcomes: Sequence[int]) -> Isotonic:
    """Pool adjacent violators on (score, 0/1 outcome) pairs."""
    pairs = sorted(zip(scores, outcomes, strict=True))
    blocks: list[list[float]] = []  # [sum of outcomes, count, max score]
    for s, y in pairs:
        blocks.append([float(y), 1.0, s])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] >= blocks[-1][0] / blocks[-1][1]:
            total, count, edge = blocks.pop()
            blocks[-1][0] += total
            blocks[-1][1] += count
            blocks[-1][2] = edge
    return Isotonic(tuple(b[2] for b in blocks), tuple(b[0] / b[1] for b in blocks))


def ece(probs: Sequence[float], outcomes: Sequence[int], bins: int = 10) -> float:
    """Expected calibration error with equal-width bins."""
    n = len(probs)
    if n == 0:
        return 0.0
    total = 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        idx = [i for i, p in enumerate(probs) if lo <= p < hi or (b == bins - 1 and p == 1.0)]
        if idx:
            conf = sum(probs[i] for i in idx) / len(idx)
            freq = sum(outcomes[i] for i in idx) / len(idx)
            total += len(idx) / n * abs(conf - freq)
    return total


def brier(probs: Sequence[float], outcomes: Sequence[int]) -> float:
    return sum((p - y) ** 2 for p, y in zip(probs, outcomes, strict=True)) / max(1, len(probs))
