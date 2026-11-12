# SPDX-License-Identifier: Apache-2.0
"""Fragments of one visual row read left to right (reading-order audit 2026-11-11, defect 1).

A running header, a contents line, a table row or two chart titles side by side are
separate line fragments of one row. Their centres differ by font metrics or float noise,
and sorting by centre put a right part first when it sat a hair higher. Lines whose
centres differ by at most 0.5 pt and 0.15 of the smaller line height now share a row and
read left to right, in _get_lines and in paragraph_blocks, in both cores.

Real pages are the hash-pinned published corpus (skipped when it is not downloaded).
The negative controls hold the order of rows the rule must leave alone: tight leading,
CJK prose with tall boxes, a superscript, two columns and labels staggered by 0.76 pt.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

import sailing_pdf
from sailing_pdf import paper_columnfix as pc
from cache_files import cached

SHA256 = {  # as pinned in docs/web-real-*.json
    "boe-stability.pdf": "92d2f525e03a101f67cc29614551dbcae9491155cf61e623ab8f325bd8f97b92",
    "dino-iccv2021.pdf": "fa218769e59512c0f2ffc73f2280ddfa2a2d23821837833082510b51b991daac",
    "ipcc-synthesis.pdf": "f5258cf9434fd8887848e334197b6397ad6e107a6f06ddf21a00b2bce3f5dee6",
    "kdi-outlook.pdf": "74150c4daad59d0e0cc54b84c75bbe3c36980bcf198c603d7d92df5078627b05",
    "samsung-korean.pdf": "488884ff61339ada35db6dd3c70316ee106d0d315aeac99bdf132474a88baca0",
    "tempo-paired.pdf": "628567964c4cec8c36fc1fe2a9d10de6321b9a7dbaffd9563bdea7a03caccee7",
}
OFF = sailing_pdf.Settings(ocr="off")


def corpus_pdf(name: str) -> Path:
    path = cached("web-real-corpus", name)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == SHA256[name]
    return path


def block_texts(name: str, number: int) -> list[str]:
    with sailing_pdf.open(corpus_pdf(name), settings=OFF) as document:
        return [block.content for block in document[number - 1].extract().blocks]


def layout(name: str, number: int) -> pc.LayoutResult:
    with sailing_pdf.open(corpus_pdf(name), settings=OFF) as document:
        page = document._load(number - 1)
        try:
            return pc.analyze_page(page, number, OFF)
        finally:
            page.close()


# ------------------------------------------------------------- traced rows

def test_running_header_reads_left_to_right_on_every_page():
    with sailing_pdf.open(corpus_pdf("boe-stability.pdf"), settings=OFF) as document:
        count = len(document)
        headers = [document[index].extract().blocks[0].content for index in range(1, count)]
    # "Page N" sits 0.15 pt higher than "Bank of England" and used to come first.
    assert headers == [f"Bank of England Page {number}" for number in range(1, count)]


def test_contents_rows_read_left_to_right():
    texts = block_texts("boe-stability.pdf", 5)
    # The three fragments of this row tie to 1e-4 pt; float noise reversed them.
    assert "4: In focus – Contributing to sustainable growth 44" in texts
    assert texts[2].startswith("Financial Stability Report Summary 6 1: Developments in financial markets 14")


def test_table_rows_read_left_to_right():
    texts = block_texts("dino-iccv2021.pdf", 5)
    assert "Method Arch. Param. im/s Linear k-NN" in texts
    rows = next(text for text in texts if text.startswith("Supervised RN50"))
    # Centres 205.694 (RN50), 205.712 (numbers) and 205.739 (SCLR [11]).
    assert rows.startswith("Supervised RN50 23 1237 79.3 79.3 SCLR [11] RN50 23 1237 69.1 60.7 MoCov2 [13] RN50")


def test_side_by_side_chart_titles_read_left_to_right():
    texts = block_texts("kdi-outlook.pdf", 19)
    # The right title is 0.04 pt higher. Each title now stays with its own chart.
    assert texts.index("국내 주요 시장금리") < texts.index("실질구매력과 실질임금 증가율 추이")


def test_analyze_lines_keep_a_visual_row_together_left_to_right():
    lines = [line for line in layout("boe-stability.pdf", 5).lines if 440 < line.y < 450]
    assert [line.text for line in lines] == ["4:", "In focus – Contributing to sustainable growth", "44"]


PURE = """
import json, sys
sys.path.insert(0, sys.argv[1])
import sailing_pdf
assert sailing_pdf.paper_columnfix._native is None
out = []
for path, number in zip(sys.argv[2::2], sys.argv[3::2]):
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        out.append([block.content for block in document[int(number) - 1].extract().blocks])
print(json.dumps(out))
"""


def test_pure_python_reference_gives_the_same_rows():
    pages = [("boe-stability.pdf", 5), ("dino-iccv2021.pdf", 5), ("kdi-outlook.pdf", 19),
             ("tempo-paired.pdf", 21)]
    arguments = [str(item) for name, number in pages for item in (corpus_pdf(name), number)]
    env = dict(os.environ, SAILING_PDF_PURE_PYTHON="1")
    process = subprocess.run([sys.executable, "-c", PURE, str(Path(sailing_pdf.__file__).resolve().parents[1]),
                              *arguments], capture_output=True, text=True, encoding="utf-8", env=env,
                             timeout=600, check=True)
    assert json.loads(process.stdout) == [block_texts(name, number) for name, number in pages]


# ------------------------------------------------------- negative controls

def test_tight_leading_paragraph_keeps_its_lines():
    # Line pitch 6.85 pt, boxes 8.9 pt tall: the boxes overlap, the centres are far apart.
    assert ("Implemented policies result in projected emissions that lead to warming of 3.2°C, "
            "with a range of 2.2°C to 3.5°C (mediumconfidence)") in block_texts("ipcc-synthesis.pdf", 38)


def test_cjk_paragraph_with_tall_boxes_keeps_its_lines():
    texts = block_texts("samsung-korean.pdf", 5)
    assert ("삼성전자는 제품 특성에 따라 DX(Device eXperience)와 DS(Device Solutions) 2개 부문으로 나뉘어 "
            "독립적으로 운영되고 있습니다. DX부문은 스마트폰, 네트워크 시스템, 컴퓨터, TV, 냉장고, 세탁기, "
            "에어컨, 의료기기 등 완제품을 생산/판매하고 있으며, DS부문은 메모리 반도체 사업, Foundry 사업, "
            "System LSI 사업으로 구성되어 DRAM, NAND Flash, 모바일AP 등의 반도체 부품을 생산/판매하고 있습니다. "
            "삼성전자는 2023년 말 기준 전 세계에 232개의 생산거점, 판매거점, R&D 센터, 디자인 센터를 보유하고 "
            "있습니다.") in texts


def test_superscript_does_not_join_its_base_row():
    paragraph = next(p for p in layout("ipcc-synthesis.pdf", 73).paragraphs if "implementation gap" in p.text)
    texts = [line.text for line in paragraph.lines]
    # The note mark is 1.47 pt above its base line (0.24 of its height): its own row,
    # ahead of the base line, not moved after it by x.
    position = texts.index("94")
    assert texts[position + 1].startswith("indicating an ‘implementation gap")
    assert "(Table 2.2, 94" not in paragraph.text


def test_two_column_page_keeps_its_column_order():
    with sailing_pdf.open(corpus_pdf("dino-iccv2021.pdf"), settings=OFF) as document:
        result = document[2].extract()
    split = result.diagnostics.split_x
    assert result.diagnostics.kind == "two_column" and split is not None
    body = [block for block in result.blocks if block.rect.x1 <= split or block.rect.x0 >= split]
    sides = [block.rect.x0 >= split for block in body]
    assert sides == sorted(sides) and sides.count(True) == 7  # left column, then right column
    assert body[0].content.startswith("loss and uses the exact same architecture")
    assert body[sides.index(True)].content == "Algorithm 1 DINO PyTorch pseudocode w/o multi-crop."


def test_labels_staggered_beyond_the_row_limit_keep_their_order():
    # "TEMPO" sits 0.76 pt below the second line of the "Sentinel-4" label: two boxes,
    # not one row. Reading them by x would split both labels.
    assert "Sentinel-4 (hourly) TEMPO (hourly) GEMS (hourly)" in block_texts("tempo-paired.pdf", 21)


# ------------------------------------------------------------ rule contract

NATIVE = pc._native


@contextmanager
def core(kind: str):
    if kind == "native" and NATIVE is None:
        pytest.skip("native core not built")
    if kind == "python":
        pc._native = None
    try:
        yield pc.Glyph if kind == "native" else pc._PyGlyph
    finally:
        pc._native = NATIVE


def row_glyphs(glyph, fragments):
    """Glyphs of text fragments ``(text, x, top, height)``, 6 pt advance per character;
    spaces only advance (PDFium has no glyph for them) and stay in the char array."""
    glyphs, raw = [], []
    for text, x, top, height in fragments:
        for char in text:
            if char != " ":
                glyphs.append(glyph(len(raw), char, x, top, x + 5.0, top + height))
            raw.append(char)
            x += 6.0
        raw.append(" ")
    return glyphs, raw


CORES = ("native", "python")


@pytest.mark.parametrize("kind", CORES)
def test_fragments_a_hair_apart_read_left_to_right(kind):
    with core(kind) as glyph:
        glyphs, raw = row_glyphs(glyph, [("left", 50.0, 100.04, 10.0), ("middle", 200.0, 100.02, 10.0),
                                         ("right", 400.0, 100.0, 10.0)])
        lines = pc._get_lines(glyphs, raw, OFF)
        assert [line.text for line in lines] == ["left", "middle", "right"]
        assert [p.text for p in pc.paragraph_blocks(lines[::-1], OFF)] == ["left middle right"]


@pytest.mark.parametrize("kind", CORES)
@pytest.mark.parametrize("offset, height, expected", [
    (0.5, 10.0, ["left", "right"]),     # at the 0.5 pt cap
    (0.51, 10.0, ["right", "left"]),    # beyond it: top to bottom
    (0.3, 3.0, ["left", "right"]),      # small type: 0.15 x 3 pt = 0.45 pt
    (0.46, 3.0, ["right", "left"]),
])
def test_row_limit(kind, offset, height, expected):
    with core(kind) as glyph:
        glyphs, raw = row_glyphs(glyph, [("left", 50.0, 100.0 + offset, height), ("right", 400.0, 100.0, height)])
        lines = pc._get_lines(glyphs, raw, OFF)
        assert [line.text for line in lines] == expected
        assert [line.text for p in pc.paragraph_blocks(lines[::-1], OFF) for line in p.lines] == expected


@pytest.mark.parametrize("kind", CORES)
def test_scripts_and_tight_lines_stay_rows_of_their_own(kind):
    with core(kind) as glyph:
        # A note mark 1.5 pt above a 10 pt line, right of its base; then a line 8 pt
        # below whose box overlaps the first (tight leading) and starts further left.
        glyphs, raw = row_glyphs(glyph, [("Base text", 60.0, 100.0, 10.0), ("12", 140.0, 99.0, 6.0),
                                         ("Next", 40.0, 108.0, 10.0)])
        lines = pc._get_lines(glyphs, raw, OFF, rows=pc._text_rows(glyphs))
        texts = [line.text for p in pc.paragraph_blocks(lines, OFF) for line in p.lines]
        assert texts.index("12") < texts.index("Base text") < texts.index("Next")


@pytest.mark.parametrize("kind", CORES)
def test_row_order_does_not_depend_on_input_order(kind):
    with core(kind) as glyph:
        rng = random.Random(11)
        fragments = [(f"c{column}r{row}", 40.0 + 120 * column, 100.0 + 14 * row + rng.choice((0, 0.01, 0.2, 0.45)),
                      10.0) for row in range(6) for column in range(4)]
        glyphs, raw = row_glyphs(glyph, fragments)
        expected = [f"c{column}r{row}" for row in range(6) for column in range(4)]
        lines = pc._get_lines(glyphs, raw, OFF)
        assert [line.text for line in lines] == expected
        for _ in range(5):
            shuffled = glyphs[:]
            rng.shuffle(shuffled)
            assert [line.text for line in pc._get_lines(shuffled, raw, OFF)] == expected
            shuffled = lines[:]
            rng.shuffle(shuffled)
            assert [line.text for p in pc.paragraph_blocks(shuffled, OFF) for line in p.lines] == expected
