"""Simulated covenant histories for calibrating breach probabilities.

Each series is a ratio drifting towards or away from its covenant limit with quarter-to-
quarter noise, plus occasional jumps (an asset-quality shock, a large write-off, a capital
raise). Jumps are what make the normal approximation wrong, which is the point.
"""

from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Series:
    history: list[float]
    threshold: float
    ceiling: bool
    next_value: float

    @property
    def breached_next(self) -> bool:
        return (
            self.next_value > self.threshold if self.ceiling else self.next_value < self.threshold
        )


def make_series(rng: random.Random, quarters: int = 8, jump_rate: float = 0.08) -> Series:
    ceiling = rng.random() < 0.5
    threshold = rng.choice([3.0, 4.0, 5.0, 1.10, 20.0, 15.0])
    headroom = rng.uniform(0.02, 0.45)
    sigma = threshold * rng.uniform(0.01, 0.06)
    drift = threshold * rng.gauss(0.0, 0.015)
    value = threshold * (1 - headroom) if ceiling else threshold * (1 + headroom)
    path = []
    for _ in range(quarters + 1):
        step = drift + rng.gauss(0.0, sigma)
        if rng.random() < jump_rate:
            size = threshold * rng.uniform(0.05, 0.2)
            step += size if ceiling else -size  # jumps hurt
        value += step
        path.append(value)
    return Series(path[:-1], threshold, ceiling, path[-1])


def make_set(n: int, seed: int) -> list[Series]:
    rng = random.Random(seed)
    return [make_series(rng) for _ in range(n)]
