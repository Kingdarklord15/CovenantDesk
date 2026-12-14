import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from covenantdesk.ingest import results_table as rt
from covenantdesk.ingest.ocr_words import Word

FIXTURE = Path(__file__).parent / "fixtures" / "navi_2026-09-30_words.json"


def _pages() -> dict[int, list[Word]]:
    raw = json.loads(FIXTURE.read_text())
    return {int(k): [Word(**w) for w in v] for k, v in raw.items()}


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("45,870.55", Decimal("45870.55")),
        ("1,54,658.20", Decimal("154658.20")),
        ("1.31%)", Decimal("1.31")),
        ("3.11]", Decimal("3.11")),
        ("(9,515.00)", Decimal("-9515.00")),
        ("-", Decimal(0)),
        ("Applicable", None),
        ("2026.11.13", None),
    ],
)
def test_parse_number(text: str, value: Decimal | None) -> None:
    assert rt.parse_number(text) == value


def test_expected_dates_follow_the_sebi_layout() -> None:
    kinds = ["quarter", "quarter", "quarter", "half", "half", "year"]
    assert rt.expected_dates(kinds, date(2026, 9, 30)) == [
        date(2026, 9, 30), date(2026, 6, 30), date(2025, 9, 30),
        date(2026, 9, 30), date(2025, 9, 30), date(2026, 3, 31),
    ]  # fmt: skip
    assert rt.expected_dates(["as_at", "as_at"], date(2026, 3, 31)) == [
        date(2026, 3, 31),
        date(2025, 3, 31),
    ]
    assert rt.expected_dates(["quarter", "nine", "nine", "year"], date(2025, 12, 31)) == [
        date(2025, 12, 31), date(2025, 12, 31), date(2024, 12, 31), date(2025, 3, 31)
    ]  # fmt: skip
    assert rt.expected_dates(["", "quarter"], date(2026, 9, 30)) is None


def test_reads_the_real_reg52_ratio_table() -> None:
    tables = rt.read_tables(_pages(), date(2026, 9, 30))
    figs = {(f.key, f.day, f.kind): f.value for f in rt.figures(tables, rt.RATIO_KEYS, "x")}
    sep26, jun26, mar26 = date(2026, 9, 30), date(2026, 6, 30), date(2026, 3, 31)
    assert figs[("debt_equity", sep26, "quarter")] == Decimal("3.19")
    assert figs[("debt_equity", mar26, "year")] == Decimal("2.99")
    assert figs[("net_worth", sep26, "quarter")] == Decimal("45870.55")
    assert figs[("net_worth", jun26, "quarter")] == Decimal("40443.17")
    assert figs[("crar", sep26, "quarter")] == Decimal("25.01")
    assert figs[("gross_stage3_pct", sep26, "quarter")] == Decimal("1.31")
    assert figs[("net_stage3_pct", mar26, "year")] == Decimal("0.16")


def test_reads_the_real_balance_sheet() -> None:
    tables = rt.read_tables(_pages(), date(2026, 9, 30))
    figs: dict[tuple[str, date], Decimal] = {}
    for f in rt.figures(tables, rt.BALANCE_SHEET_KEYS, "x"):
        figs.setdefault((f.key, f.day), f.value)
    sep26, mar26 = date(2026, 9, 30), date(2026, 3, 31)
    assert figs[("debt_securities", sep26)] == Decimal("82575.76")
    assert figs[("borrowings_other", sep26)] == Decimal("56136.68")
    assert figs[("subordinated_liabilities", mar26)] == Decimal("2415.12")
    assert figs[("instruments_entirely_equity", sep26)] == Decimal("500.00")
    assert figs[("total_equity", sep26)] == Decimal("45875.55")
    assert figs[("total_assets", mar26)] == Decimal("159414.82")
    # The parts add up to the printed total: the read is internally consistent.
    parts = ("equity_share_capital", "instruments_entirely_equity", "other_equity")
    for day in (sep26, mar26):
        assert sum(figs[(k, day)] for k in parts) == figs[("total_equity", day)]


@pytest.mark.parametrize(
    ("label", "key"),
    [
        ("Borrowings (other than debt securities)", "borrowings_other"),
        ("Debt secutities", "debt_securities"),  # OCR slip
        ("Instruments entirely equity in nature", "instruments_entirely_equity"),
        ("Bank balance other than cash and cash equivalents", "bank_balances_other"),
        ("Total Liabilities and Equity", None),
        ("Total Liabilities", None),
    ],
)
def test_canonical_balance_sheet_labels(label: str, key: str | None) -> None:
    assert rt.canonical(label, rt.BALANCE_SHEET_KEYS) == key


def test_agreement_flags_conflicting_printings() -> None:
    d = date(2025, 9, 30)
    figs = [
        rt.Figure("net_worth", d, "quarter", Decimal("30427.32"), "a.pdf#p9"),
        rt.Figure("net_worth", d, "quarter", Decimal("31298.76"), "b.pdf#p10"),
        rt.Figure("crar", d, "quarter", Decimal("26.20"), "a.pdf#p9"),
        rt.Figure("crar", d, "quarter", Decimal("26.20"), "b.pdf#p10"),
    ]
    agreed = rt.agreement(figs, ("quarter",))
    assert agreed[("net_worth", d)].value is None
    assert agreed[("crar", d)].value == Decimal("26.20")
    assert agreed[("crar", d)].confirmed
