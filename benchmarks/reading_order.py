# SPDX-License-Identifier: Apache-2.0
"""Reading-order accuracy on synthetic pages with known ground truth.

Each line carries a unique token (L0001, L0002, ...) in reading order. Pages
are drawn twice: in reading order (column by column, the easy case) and in an
order unrelated to it (shuffled lines), as some PDF producers emit, where the
content-stream order is no help.

Score: longest common subsequence of the extracted token order and the true
order, divided by the number of lines (1.0 = perfect order, nothing lost).

    python benchmarks/reading_order.py            # needs reportlab
    pip install pymupdf                           # optional comparison
"""
from __future__ import annotations

import io
import random
import re
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sailing_pdf  # noqa: E402

WIDTH, HEIGHT = A4
WORDS = ("data model signal layer method result sample error value system order paper "
         "column reading figure measure network table study analysis").split()


def _line(token: str, rng: random.Random, words: int = 6) -> str:
    return " ".join([token] + rng.sample(WORDS, words))


def _page(layout: str, rng: random.Random, counter: list[int], shuffled: bool):
    """Return draw operations [(x, y, size, text)] and the true token order."""
    ops, truth = [], []

    def token() -> str:
        counter[0] += 1
        return f"L{counter[0]:04d}"

    def column_block(x_positions, top, rows, size=9, leading=13, words=6):
        blocks = []
        for x in x_positions:
            lines = []
            for row in range(rows):
                t = token()
                truth.append(t)
                lines.append((x, top - row * leading, size, _line(t, rng, words)))
            blocks.append(lines)
        return blocks

    title = token()
    truth.append(title)
    ops.append((WIDTH / 2 - 120, HEIGHT - 40, 15, f"{title} Synthetic reading order study"))
    if layout == "two_column":
        blocks = column_block((50, 310), HEIGHT - 80, 24)
    elif layout == "separator":
        blocks = column_block((50, 310), HEIGHT - 80, 12)
        sep = token()
        truth.append(sep)
        ops.append((150, HEIGHT - 80 - 12 * 13 - 10, 12, f"{sep} Full width section heading spans both columns"))
        blocks += column_block((50, 310), HEIGHT - 80 - 12 * 13 - 34, 12)
    elif layout == "narrow_gutter":
        blocks = column_block((48, 302), HEIGHT - 80, 26, size=9.5)
    elif layout == "three_column":
        blocks = column_block((40, 225, 410), HEIGHT - 80, 30, size=8, leading=12, words=4)
    else:  # single column
        blocks = []
        lines = []
        for row in range(40):
            t = token()
            truth.append(t)
            lines.append((60, HEIGHT - 80 - row * 15, 10, _line(t, rng) + " " + " ".join(rng.sample(WORDS, 4))))
        blocks.append(lines)
    lines = [line for block in blocks for line in block]
    if shuffled:
        rng.shuffle(lines)
    return ops + lines, truth


def build(shuffled: bool, pages: int = 25, seed: int = 7) -> tuple[bytes, list[list[str]]]:
    rng = random.Random(seed)
    buffer = io.BytesIO()
    document = canvas.Canvas(buffer, pagesize=A4)
    counter = [0]
    truths = []
    layouts = ("two_column", "separator", "narrow_gutter", "three_column", "single")
    for number in range(pages):
        ops, truth = _page(layouts[number % len(layouts)], rng, counter, shuffled)
        for x, y, size, text in ops:
            document.setFont("Helvetica", size)
            document.drawString(x, y, text)
        document.showPage()
        truths.append(truth)
    document.save()
    return buffer.getvalue(), truths


def _lcs(a: list[str], b: list[str]) -> int:
    previous = [0] * (len(b) + 1)
    for item in a:
        current = [0]
        for k, other in enumerate(b):
            current.append(previous[k] + 1 if item == other else max(previous[k + 1], current[k]))
        previous = current
    return previous[-1]


def score(pages_text: list[str], truths: list[list[str]]) -> float:
    total = matched = 0
    for text, truth in zip(pages_text, truths):
        found = re.findall(r"L\d{4}", text)
        matched += _lcs(found, truth)
        total += len(truth)
    return matched / total


def engines() -> dict:
    found = {"sailing_pdf": lambda data: [p.text for p in sailing_pdf.extract(data).pages]}
    try:
        import pypdfium2 as pdfium

        def content_order(data):
            pdf = pdfium.PdfDocument(data)
            return [pdf[i].get_textpage().get_text_bounded() for i in range(len(pdf))]
        found["pypdfium2 (content order)"] = content_order
    except ImportError:
        pass
    try:
        import pymupdf
        found["PyMuPDF get_text()"] = lambda data: [p.get_text() for p in pymupdf.open(stream=data)]
        found["PyMuPDF get_text(sort=True)"] = lambda data: [p.get_text(sort=True)
                                                             for p in pymupdf.open(stream=data)]
    except ImportError:
        pass
    return found


def main() -> None:
    cases = {name: build(shuffled) for name, shuffled in (("in order", False), ("shuffled", True))}
    print(f"{'engine':30}" + "".join(f"{name:>12}" for name in cases))
    for engine, run in engines().items():
        scores = [score(run(data), truths) for data, truths in cases.values()]
        print(f"{engine:30}" + "".join(f"{value:12.4f}" for value in scores))


if __name__ == "__main__":
    main()
