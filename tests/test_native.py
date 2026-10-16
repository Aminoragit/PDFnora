# SPDX-License-Identifier: Apache-2.0
"""The optional native core must give exactly the pure-Python results."""
from __future__ import annotations

import json
import os
import pickle
import subprocess
import sys
from pathlib import Path

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

import sailing_pdf
from sailing_pdf import paper_columnfix
from builders import HEIGHT, korean_font, paper, ruled_table, single_column

native = pytest.mark.skipif(paper_columnfix._native is None, reason="native core not built")

SNAPSHOT = """
import json, sys
sys.path.insert(0, sys.argv[1])
import sailing_pdf

def box(b):
    return [b.x0, b.y0, b.x1, b.y1]

out = []
for path in sys.argv[2:]:
    for page in sailing_pdf.analyze_pdf(path):
        out.append([page.kind, page.split_x, page.confidence, page.markdown, list(page.warnings),
                    [[line.text, box(line.bbox), [[w.text, box(w.bbox)] for w in line.words]]
                     for line in page.lines],
                    [[p.text, box(p.bbox)] for p in page.paragraphs]])
    for page in sailing_pdf.extract(path).pages:
        out.append([[b.type, b.content, b.rows and [list(r) for r in b.rows], box(b.rect)]
                    for b in page.blocks])
    with sailing_pdf.open(path) as document:
        out.append([document[0].get_text("words")])
print(json.dumps({"native": sailing_pdf.paper_columnfix._native is not None, "results": out}))
"""


def snapshot(paths: list[Path], pure: bool) -> list:
    env = dict(os.environ)
    env.pop("SAILING_PDF_PURE_PYTHON", None)
    if pure:
        env["SAILING_PDF_PURE_PYTHON"] = "1"
    package_root = str(Path(sailing_pdf.__file__).resolve().parents[1])
    process = subprocess.run([sys.executable, "-c", SNAPSHOT, package_root, *map(str, paths)],
                             capture_output=True, text=True, env=env, check=True)
    result = json.loads(process.stdout)
    assert result["native"] is not pure  # each side really ran its own implementation
    return result["results"]


def rotated_and_sideways(path: Path) -> Path:
    document = canvas.Canvas(str(path), pagesize=A4)
    document.setFont("Helvetica", 10)
    for row in range(12):
        document.drawString(70, HEIGHT - 80 - row * 15, f"Body line {row:02d} beside a margin stamp.")
    document.saveState()
    document.translate(30, 200)
    document.rotate(90)
    document.drawString(0, 0, "Sideways margin stamp text")
    document.restoreState()
    document.showPage()
    document.setPageRotation(90)
    for row in range(8):
        document.drawString(60, HEIGHT - 90 - row * 15, f"Rotated page line {row:02d}.")
    document.showPage()
    document.save()
    return path


def three_columns(path: Path) -> Path:
    document = canvas.Canvas(str(path), pagesize=A4)
    document.setFont("Helvetica", 8)
    for column, x in enumerate((40, 220, 400)):
        for row in range(14):
            document.drawString(x, HEIGHT - 80 - row * 14,
                                f"Column {column} row {row:02d} has several words here.")
    document.save()
    return path


def korean(path: Path, font: Path) -> Path:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    pdfmetrics.registerFont(TTFont("TestKorean", str(font)))
    document = canvas.Canvas(str(path), pagesize=A4)
    document.setFont("TestKorean", 11)
    for row in range(10):
        document.drawString(60, HEIGHT - 80 - row * 18, f"{row}. 한글 문장이 줄마다 이어집니다, 쉼표와 마침표.")
    document.save()
    return path


@native
def test_native_core_matches_pure_python(tmp_path):
    paths = [paper(tmp_path / "paper.pdf", pages=2, form=True, separator=True),
             single_column(tmp_path / "single.pdf"),
             ruled_table(tmp_path / "table.pdf"),
             rotated_and_sideways(tmp_path / "rotated.pdf"),
             three_columns(tmp_path / "three.pdf")]
    font = korean_font()
    if font is not None:
        paths.append(korean(tmp_path / "korean.pdf", font))
    assert snapshot(paths, pure=False) == snapshot(paths, pure=True)


@native
def test_native_glyph_behaves_like_the_python_glyph():
    glyph = paper_columnfix.Glyph(3, "a", 1.0, 2.0, 3.0, 5.0)
    python = paper_columnfix._PyGlyph(3, "a", 1.0, 2.0, 3.0, 5.0)
    fields = ("index", "char", "x0", "y0", "x1", "y1", "cy", "upright")
    assert [getattr(glyph, f) for f in fields] == [getattr(python, f) for f in fields]
    assert glyph.bbox == python.bbox == paper_columnfix.Box(1.0, 2.0, 3.0, 5.0)
    glyph.upright = False
    clone = pickle.loads(pickle.dumps(glyph))
    assert type(clone) is type(glyph) and clone.upright is False and clone.cy == 3.5


@native
def test_native_lines_keep_words_as_glyph_runs():
    glyphs = [paper_columnfix.Glyph(i, c, 10.0 * i, 0.0, 10.0 * i + 8, 10.0)
              for i, c in enumerate("ab cd") if c != " "]
    line, = paper_columnfix._get_lines(glyphs, list("ab cd"), paper_columnfix.Settings())
    runs = line._groups
    expected = ((glyphs[0], glyphs[1]), (glyphs[2], glyphs[3]))
    assert type(runs).__name__ == "WordRuns"
    assert len(runs) == 2 and tuple(runs) == expected and runs[-1] == expected[1]
    assert repr(runs) == repr(expected)
    with pytest.raises(IndexError):
        runs[2]
    assert [w.text for w in line.words] == ["ab", "cd"]
    clone = pickle.loads(pickle.dumps(line))
    assert clone == line and type(clone._groups) is tuple  # pickles as the tuple it stands for
    assert [[g.index for g in word] for word in clone._groups] == [[0, 1], [3, 4]]
