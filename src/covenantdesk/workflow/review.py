"""The quarter's review pack for one issuer, assembled from the results files.

This is what a trustee's analyst looks at before signing off: every covenant with its status
and headroom, every tie-out break and how it was explained, and what couldn't be tested.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

ISSUERS = {"navi": "Navi Finserv", "muthoot": "Muthoot Finance", "ugro": "UGRO Capital"}


@dataclass
class Item:
    covenant: str
    limit: str
    value: str
    headroom: str
    tier: str  # red / amber / green
    reasons: list[str] = field(default_factory=list)


@dataclass
class Review:
    issuer: str
    as_of: str
    items: list[Item]
    tieout: list[dict[str, Any]]
    findings: list[str]  # for the issuer
    internal: list[str] = field(default_factory=list)  # our own caveats, not for the issuer
    tests: list[dict[str, Any]] = field(default_factory=list)  # raw covenant tests, all quarters

    @property
    def red(self) -> list[Item]:
        return [i for i in self.items if i.tier == "red"]

    @property
    def amber(self) -> list[Item]:
        return [i for i in self.items if i.tier == "amber"]

    def digest(self) -> str:
        """Fingerprint of exactly what the reviewer was shown."""
        raw = json.dumps(asdict(self), sort_keys=True, default=str).encode()
        return hashlib.sha256(raw).hexdigest()

    def summary(self) -> dict[str, Any]:
        return {
            "issuer": self.issuer,
            "as_of": self.as_of,
            "red": [f"{i.covenant}: {'; '.join(i.reasons)}" for i in self.red],
            "amber": [f"{i.covenant}: {'; '.join(i.reasons)}" for i in self.amber],
            "green": len(self.items) - len(self.red) - len(self.amber),
            "tieout_breaks": [t for t in self.tieout if t.get("status") == "break"],
            "findings": self.findings,
            "internal": self.internal,
            "pack_sha256": self.digest(),
        }


def _fmt(value: Any, pct: bool = False) -> str:
    if value is None:
        return "\u2013"
    return f"{float(value):.1%}" if pct else f"{float(value):,.4g}"


def load_review(issuer_key: str, results: Path) -> Review:
    issuer = ISSUERS[issuer_key]
    watch = json.loads((results / "watchlist.json").read_text())
    rows = [r for r in watch if r["issuer"] == issuer]
    items = [
        Item(
            r["covenant"],
            r["limit"],
            _fmt(r["value"]),
            _fmt(r["headroom"], pct=True),
            r["tier"],
            r["reasons"],
        )
        for r in rows
    ]
    as_of = max((r["as_of"] for r in rows if r["as_of"] != "\u2013"), default="\u2013")
    tieout: list[dict[str, Any]] = []
    findings: list[str] = []
    internal: list[str] = []
    tests: list[dict[str, Any]] = []
    if issuer_key == "navi":
        navi = json.loads((results / "recon_navi.json").read_text())
        tests = list(navi["tests"])
        tieout = navi["tieout"]
        for r in navi["restatements"]:
            why = ", ".join(r["explained_by"]) or "unexplained"
            values = " and ".join(dict.fromkeys(r["values"]))
            if "OCR" in why:
                internal.append(f"{r['date']}: our reading of the scan is ambiguous ({values})")
                continue
            findings.append(
                f"{r['date']}: net worth printed as {values} in different filings ({why})"
            )
        for st in navi.get("statement", []):
            if "different limit" in st["note"]:
                findings.append(
                    f"{st['covenant']}: the IM says {st['im_limit']}, your compliance statement "
                    f"says {st['stated_limit']} - which applies to INE342T07627?"
                )
        missing = [st["covenant"] for st in navi.get("statement", []) if not st["stated_limit"]]
        if missing:
            findings.append(
                "Your Sep 2026 compliance statement does not mention these IM covenants for "
                "INE342T07627: " + "; ".join(missing)
            )
        for t in navi["tests"]:
            if t["date"] == as_of and t["status"] == "not_auto_tested":
                findings.append(f"{t['covenant']}: not in results filings - needs trustee data")
    elif issuer_key == "ugro":
        ugro = json.loads((results / "recon_ugro.json").read_text())
        tests = list(ugro["tests"])
        tieout = ugro["tieout"]
        findings.append(
            "Capital adequacy and NPA covenants are tested on the consolidated balance sheet "
            "(NPAs as % of consolidated AUM), but your Reg 52(4) disclosures give them "
            "standalone and as % of loans. Please provide the consolidated figures before the "
            f"first test on {ugro['first_test_date']}."
        )
        findings.append("Please confirm the definition of net worth for the 5.5x covenant.")
    else:
        for q in json.loads((results / "recon_muthoot.json").read_text()):
            book = (q.get("trustee_copy") or {}).get("book") or (q.get("issuer_cert") or {}).get(
                "book"
            )
            if book:
                tests.append({"covenant": "muthoot-security-cover", "date": q["period_end"],
                              "status": "pass" if float(book) >= 1.0 else "potential_breach",
                              "value": book, "headroom": str(float(book) - 1.0),
                              "note": "book value cover vs 1.00x"})  # fmt: skip
            copy = q.get("trustee_copy") or {}
            if copy:
                tieout.append(
                    {
                        "figure": "security cover (book)",
                        "date": q["period_end"],
                        "ours": copy.get("book"),
                        "theirs": q.get("trustee_stated_market") or q.get("trustee_stated_book"),
                        "status": copy.get("tie_book"),
                        "explanation": copy.get("level", ""),
                    }
                )
    for t in tieout:
        if t.get("ours") not in (None, ""):
            t["ours"] = f"{float(t['ours']):.4f}"
    return Review(issuer, as_of, items, tieout, findings, internal, tests)
