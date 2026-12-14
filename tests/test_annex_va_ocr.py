"""Parsing of OCR'd Annex-VA cells. Uses the cell text OCR'd from Muthoot Finance's
security cover certificate for 30 Sep 2026 (Annexure A, pp.25-26 of the results filing), so it
runs without Tesseract."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from covenantdesk.certificate import (
    Charge,
    Col,
    RowKind,
    Section,
    ValueBasis,
    arithmetic_issues,
    cover,
)
from covenantdesk.certificate.cover import assets, debt
from covenantdesk.ingest.annex_va_ocr import (
    PageRead,
    ParsedCertificate,
    canonical_row,
    parse_amount,
    reads_from_json,
    reads_to_json,
    to_certificate,
)
from covenantdesk.metrics import Unit

FIXTURE = Path(__file__).parent / "fixtures" / "muthoot_2026-09-30_annex_va_cells.json"


def parsed() -> ParsedCertificate:
    reads = reads_from_json(FIXTURE.read_text())
    return to_certificate(
        reads,
        issuer="Muthoot Finance",
        isin="INE414G07000",
        period_end=date(2026, 9, 30),
        unit=Unit.MILLION,
        source_doc="2026-09-30.pdf",
    )


@pytest.mark.parametrize(
    ("text", "value", "repaired"),
    [
        ("17,26,245.32", Decimal("1726245.32"), False),
        ("(976.83)", Decimal("-976.83"), False),
        ("(874,33)", Decimal("-874.33"), True),  # decimal point read as a comma
        ("158854158", Decimal("1588541.58"), True),  # decimal point dropped
        ("4.484.73", Decimal("4484.73"), False),  # dots read as thousands separators
        ("“1, 35,367.07", Decimal("135367.07"), False),
        ("-", None, False),
        ("", None, False),
    ],
)
def test_parse_amount(text: str, value: Decimal | None, repaired: bool) -> None:
    assert parse_amount(text) == (value, repaired)


@pytest.mark.parametrize("bad", ["ae", "SsoUA™N", "yes", "1.00/1.25"])
def test_non_amounts_are_rejected(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_amount(bad)


@pytest.mark.parametrize(
    ("label", "section", "name"),
    [
        ("Yotal", Section.ASSET, "Total"),
        ("\u2018rade Receivables ne |", Section.ASSET, "Trade Receivables"),
        ("inventories ae", Section.ASSET, "Inventories"),
        (
            "Other debt sharing pan-passu charge with above debt",
            Section.LIABILITY,
            "Other debt sharing pari-passu charge with above debt",
        ),
        ("Total Lo", Section.LIABILITY, "Total"),
    ],
)
def test_canonical_row_names(label: str, section: Section, name: str) -> None:
    match = canonical_row(label, section)
    assert match is not None and match[0] == name


def test_unrecognisable_label() -> None:
    assert canonical_row("zzqx wvvk", Section.ASSET) is None


def test_real_certificate_adds_up_after_ocr() -> None:
    p = parsed()
    cert = p.certificate
    assert arithmetic_issues(cert) == []
    assert len(cert.rows) == 27
    assert sum(r.section is Section.ASSET for r in cert.rows) == 14
    # Every repair is recorded, including the stamp mark read as "55" in column C.
    assert any("dropped 55" in r for r in p.repairs)


def test_real_certificate_rows_and_flags() -> None:
    rows = {(r.section, r.label): r for r in parsed().certificate.rows}
    covered = rows[(Section.LIABILITY, "Debt securities to which this certificate pertains")]
    assert covered.kind is RowKind.COVERED_DEBT
    assert covered.this_certificate is True
    other = rows[(Section.LIABILITY, "Other debt sharing pari-passu charge with above debt")]
    assert other.kind is RowKind.PARI_PASSU_OTHER_DEBT
    assert other.this_certificate is False
    assert covered.page == 26


def test_real_certificate_cover() -> None:
    cert = parsed().certificate
    pp = Charge.PARI_PASSU
    assert assets(cert, pp, ValueBasis.BOOK) == Decimal("1726245.32")
    assert debt(cert, pp) == Decimal("1600627.74")
    book = cover(cert, pp, ValueBasis.BOOK)
    assert book is not None and book.quantize(Decimal("0.0001")) == Decimal("1.0785")
    # Printed as a pair of required covers, not as one ratio.
    assert cert.reported_text["pari_passu_ratio"].startswith("1.00/1")


def test_reads_json_round_trip() -> None:
    reads = reads_from_json(FIXTURE.read_text())
    assert reads_from_json(reads_to_json(reads)) == reads


# --- Repair rules -------------------------------------------------------------------------


def _read(*rows: list[str]) -> PageRead:
    return PageRead(page=1, rotate=0, cells=[r + [""] * (16 - len(r)) for r in rows])


def _row(label: str, **cols: str) -> list[str]:
    names = ["A", "B", "C", "D", "E", "F", "G", "H_debt", "H", "I", "J", "K", "L", "M", "N", "O"]
    cells = [""] * 16
    cells[0] = label
    for k, v in cols.items():
        cells[names.index(k)] = v
    return cells


def _cert(read: PageRead) -> ParsedCertificate:
    return to_certificate(
        [read],
        issuer="X",
        isin="INE414G07000",
        period_end=date(2026, 6, 30),
        unit=Unit.MILLION,
        source_doc="x.pdf",
    )


def test_ocr_slips_in_section_headers_are_recognised() -> None:
    p = _cert(_read(_row("LIARILITIFS"), _row("Other Debt", H_debt="10.00", J="10.00")))
    assert [r.section for r in p.certificate.rows] == [Section.LIABILITY]


def test_label_under_a_seal_is_inferred_from_row_order() -> None:
    p = _cert(
        _read(
            _row("ASSETS"),
            _row("Investments", H="5.00", J="5.00"),
            _row("eS MSG", F="100.00", J="100.00"),
            _row("Inventories"),
        )
    )
    assert [r.label for r in p.certificate.rows] == ["Investments", "Loans", "Inventories"]
    assert any("from its position" in r for r in p.repairs)


def test_unlabelled_row_after_others_is_the_total() -> None:
    p = _cert(
        _read(
            _row("ASSETS"),
            _row("Others", F="7.00", J="7.00"),
            _row("|", F="7.00", J="7.00"),
        )
    )
    total = p.certificate.rows[-1]
    assert (total.label, total.kind) == ("Total", RowKind.TOTAL)


def test_one_misread_digit_in_a_total_is_repaired_from_its_parts() -> None:
    p = _cert(
        _read(
            _row("ASSETS"),
            _row(
                "Cash and Cash Equivalents",
                F="1,34,193.26",
                J="1,34,193.26",
                N="1,34,193.20",
                O="1,54,193.20",
            ),
        )
    )
    row = p.certificate.rows[0]
    # N must equal the book value F (one digit apart, F confirmed by J).
    assert row.values[Col.N] == Decimal("134193.26")
    # O was misread in two digits relative to that, so it is left for a person.
    assert [i.check for i in arithmetic_issues(p.certificate)] == ["O = K+L+M+N"]


def test_two_digits_apart_is_not_repaired() -> None:
    p = _cert(
        _read(
            _row("ASSETS"),
            _row("Cash and Cash Equivalents", F="100.00", J="100.00", N="100.00", O="900.99"),
        )
    )
    assert arithmetic_issues(p.certificate)  # left for a person
