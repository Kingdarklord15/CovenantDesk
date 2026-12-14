"""Words and their positions on a PDF page, from the text layer or from Tesseract.

Results statements are often scans with a ruled table whose cells are not all boxed (merged
"Not Applicable" cells, labels spanning columns), so grid detection is fragile. Word positions
are enough: numbers are right-aligned under their column headers, and each row's label sits at
the left. Positions are in pixels at ``dpi`` (or PDF points scaled to that dpi for text pages).

Requires the ``tesseract`` binary for scanned pages and the ``ocr`` extra (pymupdf).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

import pymupdf

DPI = 300


@dataclass(frozen=True)
class Word:
    text: str
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def middle(self) -> int:
        return self.top + self.height // 2

    @property
    def centre(self) -> int:
        return self.left + self.width // 2


def _tesseract_words(png: bytes) -> list[Word]:
    out = subprocess.run(
        ["tesseract", "stdin", "stdout", "--psm", "11", "tsv"],
        input=png,
        capture_output=True,
        check=True,
    ).stdout.decode(errors="replace")
    words = []
    for r in csv.DictReader(io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (r.get("text") or "").strip()
        if text:
            words.append(
                Word(text, int(r["left"]), int(r["top"]), int(r["width"]), int(r["height"]))
            )
    return words


def page_words(pdf: pymupdf.Document, index: int, dpi: int = DPI) -> list[Word]:
    """Words on one page: the text layer if the page has one, otherwise OCR."""
    page = pdf[index]
    scale = dpi / 72
    layer = page.get_text("words")  # type: ignore[no-untyped-call]
    if sum(len(w[4]) for w in layer) > 300:
        return [
            Word(
                str(w[4]),
                round(w[0] * scale),
                round(w[1] * scale),
                round((w[2] - w[0]) * scale),
                round((w[3] - w[1]) * scale),
            )
            for w in layer
        ]
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    return _tesseract_words(pix.tobytes("png"))  # type: ignore[no-untyped-call]


def lines(words: list[Word], tolerance: int = 18) -> list[list[Word]]:
    """Group words into visual lines (by vertical middle), each sorted left to right."""
    out: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (w.middle, w.left)):
        if out and abs(out[-1][0].middle - w.middle) < tolerance:
            out[-1].append(w)
        else:
            out.append([w])
    return [sorted(line, key=lambda w: w.left) for line in out]


def pdf_words(path: Path, cache: Path | None = None, dpi: int = DPI) -> dict[int, list[Word]]:
    """Words for every page (1-based keys). With ``cache``, kept per file hash."""
    target = None
    if cache is not None:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        target = cache / f"words_{digest}_{dpi}.json"
        if target.exists():
            raw = json.loads(target.read_text())
            return {int(k): [Word(**w) for w in v] for k, v in raw.items()}
    pdf = pymupdf.open(path)  # type: ignore[no-untyped-call]
    pages = {i + 1: page_words(pdf, i, dpi) for i in range(pdf.page_count)}
    if target is not None:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({k: [asdict(w) for w in v] for k, v in pages.items()}))
    return pages
