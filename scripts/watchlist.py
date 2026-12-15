"""Build the watchlist: every tested covenant, its headroom, trend and breach probability.

Inputs are the results files (recon_muthoot.json, recon_navi.json) and the fitted calibration
map (calibrator.json). Each covenant gets a tier:

* red    - a potential breach, or a figure we couldn't test this quarter;
* amber  - headroom under 10%, or a calibrated next-quarter breach probability of 10%+,
           or the figure rests on an assumed definition with under 20% headroom;
* green  - everything else.

Wording follows the trustee's position: "potential breach - requires trustee review", never
"default".

    uv run python scripts/watchlist.py
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from covenantdesk.monitor.calibration import Isotonic
from covenantdesk.monitor.projection import project

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"


@dataclass
class Row:
    issuer: str
    covenant: str
    limit: str
    as_of: str
    value: float | None
    headroom: float | None
    trend: str
    probability: float | None
    tier: str
    reasons: list[str] = field(default_factory=list)
    history: list[tuple[str, float]] = field(default_factory=list)


def _calibrator() -> Isotonic | None:
    path = RESULTS / "calibrator.json"
    if not path.exists():
        return None
    raw = json.loads(path.read_text())
    return Isotonic(tuple(raw["knots"]), tuple(raw["values"]))


def _trend(values: list[float], ceiling: bool) -> str:
    if len(values) < 2:
        return "–"
    change = values[-1] - values[-2]
    worse = change > 0 if ceiling else change < 0
    return "worse" if worse and change else ("better" if change else "flat")


def build_row(
    issuer: str,
    covenant: str,
    limit: str,
    threshold: float,
    ceiling: bool,
    history: list[tuple[str, float]],
    iso: Isotonic | None,
    latest_status: str = "pass",
    assumed: bool = False,
    extra_reasons: list[str] | None = None,
) -> Row:
    values = [v for _, v in history]
    value = values[-1] if values else None
    headroom = None
    if value is not None:
        headroom = (threshold - value) / threshold if ceiling else (value - threshold) / threshold
    probability = None
    if len(values) >= 3:
        p = project(values, threshold, ceiling)
        if p is not None:
            probability = iso(p.raw_probability) if iso else p.raw_probability
    reasons = list(extra_reasons or [])
    if latest_status == "potential_breach":
        tier = "red"
        reasons.insert(0, "potential breach - requires trustee review")
    elif latest_status == "cannot_test":
        tier = "red"
        reasons.insert(0, "could not test the latest quarter")
    else:
        tier = "green"
        if headroom is not None and headroom < 0.10:
            tier = "amber"
            reasons.append(f"headroom {headroom:.1%} (under 10%)")
        if probability is not None and probability >= 0.10:
            tier = "amber"
            reasons.append(f"next-quarter breach probability {probability:.0%}")
        if assumed and headroom is not None and headroom < 0.20:
            tier = "amber"
            reasons.append("rests on an assumed definition with under 20% headroom")
    return Row(
        issuer, covenant, limit, history[-1][0] if history else "–", value, headroom,
        _trend(values, ceiling), probability, tier, reasons, history,
    )  # fmt: skip


def muthoot_rows(iso: Isotonic | None) -> list[Row]:
    path = RESULTS / "recon_muthoot.json"
    if not path.exists():
        return []
    history: list[tuple[str, float]] = []
    sources: list[str] = []
    for q in json.loads(path.read_text()):
        copy = q.get("trustee_copy") or {}
        cert = q.get("issuer_cert") or {}
        if copy.get("book"):
            history.append((q["period_end"], float(copy["book"])))
            sources.append("trustee")
        elif cert.get("book"):
            history.append((q["period_end"], float(cert["book"])))
            sources.append("issuer")
    reasons = []
    if sources and sources[-1] == "issuer":
        reasons.append("latest quarter from the issuer's certificate; trustee's not yet filed")
    reasons.append(
        "trustee's Jun 2026 copy leaves Rs 2,413 cr of debt out of the cover columns; issuer's figure used"
    )
    return [
        build_row(
            "Muthoot Finance",
            "Security cover (book value)",
            ">= 1.00x",
            1.00,
            False,
            history,
            iso,
            extra_reasons=reasons,
        )
    ]


NAVI_LIMITS: dict[str, tuple[str, float, bool, float]] = {
    # covenant id: (limit text, threshold in the value's units, ceiling?, scale for display)
    "navi-crar": (">= 20%", 0.20, False, 100),
    "navi-gnpa": ("<= 5%", 0.05, True, 100),
    "navi-nnpa": ("<= 3%", 0.03, True, 100),
    "navi-min-net-worth": (">= ₹2,800 cr", 2800e7, False, 1e-7),
    "navi-debt-tnw (proxy)": ("<= 4.0x", 4.0, True, 1),
}


def navi_rows(iso: Isotonic | None) -> list[Row]:
    path = RESULTS / "recon_navi.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text())
    by_cov: dict[str, list[dict[str, Any]]] = {}
    for t in data["tests"] + data.get("proxy", []):
        by_cov.setdefault(t["covenant"], []).append(t)
    rows = []
    for cid, tests in by_cov.items():
        tests.sort(key=lambda t: t["date"])
        latest = tests[-1]
        if cid not in NAVI_LIMITS:
            if latest["status"] == "cannot_test":
                rows.append(
                    Row(
                        "Navi Finserv",
                        cid,
                        "–",
                        latest["date"],
                        None,
                        None,
                        "–",
                        None,
                        "red",
                        [f"could not test: {latest['note']}"],
                    )
                )
            continue
        limit, threshold, ceiling, scale = NAVI_LIMITS[cid]
        history = [(t["date"], float(t["value"])) for t in tests if t["value"] is not None]
        assumed = any(t["assumptions"] for t in tests)
        reasons = ["proxy: TNW before equity investments and FLDG"] if "proxy" in cid else []
        row = build_row(
            "Navi Finserv", cid, limit, threshold, ceiling, history, iso,
            latest_status=latest["status"], assumed=assumed, extra_reasons=reasons,
        )  # fmt: skip
        if row.value is not None:
            row.value *= scale
        row.history = [(d, v * scale) for d, v in row.history]
        rows.append(row)
    return rows


def ugro_rows(iso: Isotonic | None) -> list[Row]:
    """A new issue: nothing is due until the first test date, so the tier reflects the pro
    forma figures - amber where the covenant can't be tested from public filings."""
    path = RESULTS / "recon_ugro.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text())
    first = data["first_test_date"]
    rows = []
    by_cov: dict[str, list[dict[str, Any]]] = {}
    for t in data["tests"]:
        by_cov.setdefault(t["covenant"], []).append(t)
    for cid, tests in by_cov.items():
        tests.sort(key=lambda t: t["date"])
        if cid == "ugro-debt-nw":
            history = [(t["date"], float(t["value"])) for t in tests if t["value"] is not None]
            row = build_row("UGRO Capital", cid, "<= 5.5x", 5.5, True, history, iso,
                            assumed=True,
                            extra_reasons=[f"not due until {first}; pro forma"])  # fmt: skip
            rows.append(row)
        elif tests[-1]["status"] == "cannot_test":
            rows.append(Row("UGRO Capital", cid, "-", tests[-1]["date"], None, None, "-", None,
                            "amber", [f"not due until {first}; not testable on the covenant's "
                                      "basis (consolidated / % of AUM) from public filings"]))  # fmt: skip
    return rows


def main() -> None:
    iso = _calibrator()
    rows = muthoot_rows(iso) + navi_rows(iso) + ugro_rows(iso)
    order = {"red": 0, "amber": 1, "green": 2}
    rows.sort(key=lambda r: (order[r.tier], r.headroom if r.headroom is not None else -1))
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "watchlist.json").write_text(json.dumps([asdict(r) for r in rows], indent=1) + "\n")
    md = [
        "# Watchlist",
        "",
        "Generated by `scripts/watchlist.py` from the reconciliation results. Probabilities "
        "are next-quarter breach probabilities from a damped trend, calibrated "
        "(results/calibration.md); they need at least three quarters of history.",
        "",
        "| Tier | Issuer | Covenant | Limit | As of | Value | Headroom | Trend | P(breach next qtr) | Why |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        value = "–" if r.value is None else f"{r.value:,.4g}"
        head = "–" if r.headroom is None else f"{r.headroom:.1%}"
        prob = "–" if r.probability is None else f"{r.probability:.1%}"
        md.append(
            f"| {r.tier} | {r.issuer} | {r.covenant} | {r.limit} | {r.as_of} | {value} | "
            f"{head} | {r.trend} | {prob} | {'; '.join(r.reasons) or '–'} |"
        )
    (RESULTS / "watchlist.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
