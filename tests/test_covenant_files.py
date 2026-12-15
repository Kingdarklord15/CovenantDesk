"""Every covenant file loads, and every quote appears verbatim in its source document."""

import re
from pathlib import Path

import pytest

from covenantdesk.covenants.load import load_covenant_file

ROOT = Path(__file__).resolve().parents[1]
FILES = sorted(
    p for p in (ROOT / "data" / "covenants").glob("*.json") if "_statement_" not in p.name
)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("​", "")).strip()


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_covenant_file_loads(path: Path) -> None:
    _, covenants = load_covenant_file(path)
    assert covenants
    assert len({c.id for c in covenants}) == len(covenants)


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_quotes_are_verbatim(path: Path) -> None:
    pymupdf = pytest.importorskip("pymupdf")
    meta, covenants = load_covenant_file(path)
    doc = ROOT / meta["doc"]
    if not doc.exists():
        pytest.skip(f"{doc} not downloaded (data/raw is not in git)")
    pdf = pymupdf.open(doc)
    for c in covenants:
        page = _norm(pdf[c.source.page - 1].get_text())
        assert _norm(c.source.quote) in page, f"{c.id}: quote not on p.{c.source.page}"


def test_issuer_statement_quotes_are_verbatim() -> None:
    import json

    pymupdf = pytest.importorskip("pymupdf")
    raw = json.loads((ROOT / "data/covenants/navi_statement_2026-09-30.json").read_text())
    doc = ROOT / raw["doc"]
    if not doc.exists():
        pytest.skip(f"{doc} not downloaded")
    page = _norm(pymupdf.open(doc)[raw["page"] - 1].get_text())
    for s in raw["stated"]:
        assert _norm(s["quote"]) in page
        assert _norm(s["response"]) in page
    for q in raw["definition_quotes"]:
        assert _norm(q) in page
