"""Fail if any evaluation score drops below results/eval_baseline.json.

uv run python scripts/eval_gate.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def flatten(d: dict[str, object], prefix: str = "") -> dict[str, float]:
    out: dict[str, float] = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flatten(v, f"{key}."))
        elif isinstance(v, int | float) and not isinstance(v, bool):
            out[key] = float(v)
    return out


def main() -> int:
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "eval_playbook.py")],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    summary = json.loads((RESULTS / "playbook_eval.json").read_text())["summary"]
    current = flatten(summary)
    baseline = json.loads((RESULTS / "eval_baseline.json").read_text())

    failures = []
    for key, rule in baseline.items():
        value = current.get(key)
        if value is None:
            failures.append(f"{key}: missing")
        elif "min" in rule and value < rule["min"]:
            failures.append(f"{key}: {value:.3f} < {rule['min']}")
        elif "max" in rule and value > rule["max"]:
            failures.append(f"{key}: {value:.3f} > {rule['max']}")
    for f in failures:
        print("FAIL", f)
    print("eval gate:", "failed" if failures else "passed", f"({len(baseline)} checks)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
