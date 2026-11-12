# SPDX-License-Identifier: Apache-2.0
"""Scripts detached from lines set larger than the body text (_native_script_markers)."""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import replace

import pytest
import sailing_pdf
from sailing_pdf import _native_inline_scripts as scripts
from sailing_pdf import _native_script_markers as markers
from sailing_pdf import _ocr, _process
from sailing_pdf import paper_columnfix as core
from cache_files import cached

# Pinned in docs/web-real-two-column-corpus.json and docs/web-real-corpus.json.
DINO = ("dino-iccv2021.pdf", "fa218769e59512c0f2ffc73f2280ddfa2a2d23821837833082510b51b991daac")
TEMPO = ("tempo-paired.pdf", "628567964c4cec8c36fc1fe2a9d10de6321b9a7dbaffd9563bdea7a03caccee7")
KDI = ("kdi-outlook.pdf", "74150c4daad59d0e0cc54b84c75bbe3c36980bcf198c603d7d92df5078627b05")
SAMSUNG = ("samsung-korean.pdf", "488884ff61339ada35db6dd3c70316ee106d0d315aeac99bdf132474a88baca0")
MARKUP = set("_^{}")


def _source(item):
    path = cached("web-real-corpus", item[0])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == item[1]
    return path


@pytest.fixture
def no_ocr(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("script restoration started OCR")

    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    monkeypatch.setattr(_process, "run_bounded", forbidden)


def _page(path, number):
    """Blocks, words and the inline-script work of one page, OCR off."""
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[number - 1]
        result = page.extract()
        words = page.get_text("words")
        work = dict(page._memo.get("native_inline_script_work", {}))
    return result, words, work


def _characters(texts):
    return Counter(c for text in texts for c in text if not c.isspace())


def _without_large_pass(monkeypatch):
    monkeypatch.setattr(markers, "attach", lambda layout, chars=(): (layout, (), False))


def test_author_and_affiliation_marks_follow_their_words(no_ocr):
    # dino-iccv2021 p1: 12 pt author lines over a 10 pt body. The marks sit 3.5 pt above
    # the names' centres, beyond the 3.38 pt row tolerance of the 8.9 pt body glyphs, and
    # became lines of their own: "1,2 Mathilde Caron Hugo Touvron 2", "1,3", "1 2", "∗ 3".
    # Render: Caron^{1,2} Touvron^{1,3} Misra^1 Jegou^1 / Mairal^2 Bojanowski^1 Joulin^1 /
    # ^1 Facebook AI Research  ^2 Inria^∗  ^3 Sorbonne University, each affiliation mark
    # 3.5 pt before its name, the source holding a space or line break there.
    result, words, work = _page(_source(DINO), 1)
    texts = [block.content for block in result.blocks if block.type == "text"]
    expected = [
        "Mathilde Caron1,2 Hugo Touvron1,3",
        "Ishan Misra1 Herve´Jegou1",
        "Julien Mairal2",
        "Piotr Bojanowski1",
        "Armand Joulin1",
        "1 Facebook AI Research",
        "2 Inria∗",
        "3 Sorbonne University",
    ]
    start = texts.index(expected[0])
    assert texts[start:start + len(expected)] == expected
    sequence = [w[4] for w in words]
    start = sequence.index("Mathilde")
    assert sequence[start:start + 23] == [
        "Mathilde", "Caron1,2", "Hugo", "Touvron1,3", "Ishan", "Misra1", "Herve´Jegou1",
        "Julien", "Mairal2", "Piotr", "Bojanowski1", "Armand", "Joulin1",
        "1", "Facebook", "AI", "Research", "2", "Inria∗", "3", "Sorbonne", "University",
        sequence[start + 22],
    ]
    assert work["large_type"] == (74, 75, 76, 90, 91, 92, 106, 123, 139, 157, 172, 175, 198, 206, 208)
    assert "native_inline_scripts_restored" in result.diagnostics.warnings
    # The footnote mark of the smaller footnote text stays where it was, in its line.
    assert any(text.startswith("∗Univ. Grenoble Alpes, Inria") for text in texts)
    assert not MARKUP & set("".join(texts[:12]))


def test_restoration_moves_characters_without_changing_them(no_ocr, monkeypatch):
    path = _source(DINO)
    after, after_words, _ = _page(path, 1)
    _without_large_pass(monkeypatch)
    before, before_words, work = _page(path, 1)
    assert "large_type" not in work
    assert _characters(w[4] for w in after_words) == _characters(w[4] for w in before_words)
    assert _characters(b.content for b in after.blocks) == _characters(b.content for b in before.blocks)
    assert _characters([after.text]) == _characters(w[4] for w in after_words)
    assert len(after.blocks) == len(before.blocks) - 3  # "1,3", "1 2" and "∗ 3" joined their words


def test_native_analysis_reads_the_same_marks():
    path = _source(DINO)
    layout = next(iter(sailing_pdf.analyze_pdf(path, sailing_pdf.Settings(ocr="off"))))
    texts = [paragraph.text for paragraph in layout.paragraphs]
    assert "Mathilde Caron1,2 Hugo Touvron1,3" in texts
    assert "2 Inria∗" in texts and "1 Facebook AI Research" in texts
    words = [w.text for line in layout.lines for w in line.words]
    assert {"Caron1,2", "Touvron1,3", "Mairal2", "Inria∗"} <= set(words)


@pytest.mark.parametrize(
    "number, phrase, word",
    [(9, "Hourly NO2 surface concentration", "NO2"), (10, "NO2 over Los Angeles", "NO2")],
)
def test_slide_formula_subscripts_read_like_formulas(no_ocr, number, phrase, word):
    # tempo-paired p9: the subscript 2 of NO2 sits 5.8 pt below 17.9 pt bold caption
    # text, beyond the row tolerance capped at 4.5 pt; its host line "Hourly NO surface"
    # is too short for the body-text prose rule. p10: the same in the 32 pt title.
    result, words, work = _page(_source(TEMPO), number)
    assert phrase in result.text
    assert word in [w[4] for w in words]
    assert not MARKUP & set(result.text)
    assert work["large_type"] == ((69,) if number == 9 else (2,))


def test_korean_footnote_mark_follows_its_chart_title(no_ocr):
    # kdi-outlook p141: the chart title 주요 원자재가격 변화 with the raised footnote mark
    # "1)" (its note below reads "주: 1) 2023년 말 대비 …"). Before: "1) 주요 원자재가격 변화 …".
    result, words, work = _page(_source(KDI), 141)
    texts = [block.content for block in result.blocks]
    assert any(text.startswith("주요 원자재가격 변화1) 주요 기관의") for text in texts)
    assert any(text.startswith("주요 선진국의 물가1) ") or "주요 선진국의 물가1)" in text for text in texts)
    assert "주: 1) 2023년 말 대비 2024년 5월 10일 기준. 자료: 한국석유공사; 블룸버그; EIA; IMF." in texts
    assert "변화1)" in [w[4] for w in words]
    assert len(work["large_type"]) == 4


def test_math_scripts_keep_their_markup(no_ocr):
    # Body-size prose with inline math (dino p3) is the existing rule's domain: markup stays.
    result, words, work = _page(_source(DINO), 3)
    assert "global views, x_{1}^{g} and x_{2}^{g} and several" in result.text
    assert "network g_{θ_{s}} to match" in result.text
    assert "resolution 224^{2} covering" in result.text
    assert work["joined"] == (2325, 2378, 3715, 4216, 4229, 4726, 4846)
    assert work.get("large_type", ()) == ()


# ---------------------------------------------------------------- rule tests


def _glyphs(kind, text, x, y0, y1, start, width=5.0):
    return [kind(start + k, c, x + k * width, y0, x + (k + 1) * width, y1, True) for k, c in enumerate(text)]


def _line(groups):
    groups = tuple(tuple(g) for g in groups)
    flat = [g for group in groups for g in group]
    box = core.Box(min(g.x0 for g in flat), min(g.y0 for g in flat), max(g.x1 for g in flat), max(g.y1 for g in flat))
    return core.TextLine(" ".join("".join(g.char for g in group) for group in groups), box, groups)


def _layout(paragraph_lines):
    blocks = tuple(
        core.Paragraph(scripts._joined(lines), core.union_box([line.bbox for line in lines]), tuple(lines))
        for lines in paragraph_lines
    )
    lines = tuple(line for block in blocks for line in block.lines)
    return core.LayoutResult(1, "single_column", None, 0.9, "\n\n".join(b.text for b in blocks), lines, (), blocks)


GLYPHS = [core._PyGlyph] + ([core._native.Glyph] if core._native is not None else [])


def _page_with(kind, title_groups, extra=(), body_lines=8):
    """Body text of 10 pt glyphs plus a 14 pt title row (y 100-114) built from ``title_groups``."""
    body = []
    index = 1000
    for row in range(body_lines):
        y = 200 + row * 14
        words = [_glyphs(kind, "lorem", 50 + w * 40, y, y + 10, index + w * 10) for w in range(6)]
        index += 100
        body.append(_line(words))
    title = [_line(groups) for groups in title_groups]
    return title, body, [list(extra)]


@pytest.mark.parametrize("kind", GLYPHS)
def test_rule_attaches_a_raised_list_after_its_word_and_a_spaced_mark_before_its_word(kind):
    chars = [" "] * 1000
    caron = _glyphs(kind, "Caron", 100, 100, 114, 10, 7.0)
    for k, c in enumerate("Caron1,2 3Inria"):
        chars[10 + k] = c
    mark = _line([_glyphs(kind, "1,2", 135, 97.6, 106.8, 15, 3.0)])  # centre 102.2: 4.8 above 107
    affiliation = _line([_glyphs(kind, "3", 160, 97.6, 106.8, 19, 3.0)])  # 3.5 pt before Inria
    inria = _glyphs(kind, "Inria", 166.5, 100, 114, 21, 7.0)
    chars[20] = " "
    title = _line([caron])
    second = _line([inria])
    title, body, _ = _page_with(kind, [[caron]])
    layout = _layout([[mark, title[0]], [affiliation], [second], *[[line] for line in body]])
    memo = {}
    after = scripts.repair(layout, memo, chars=chars)
    texts = [block.text for block in after.paragraphs]
    assert texts[:2] == ["Caron1,2", "3 Inria"]
    assert memo["native_inline_script_work"]["large_type"] == (15, 16, 17, 19)
    assert Counter(id(g) for line in layout.lines for group in line._groups for g in group) == Counter(
        id(g) for line in after.lines for group in line._groups for g in group
    )
    assert scripts.repair(after, chars=chars) is after
    assert [w.text for w in after.paragraphs[1].lines[0].words] == ["3", "Inria"]


@pytest.mark.parametrize("kind", GLYPHS)
@pytest.mark.parametrize(
    "case", ["body_size", "far_source", "other_line_between", "too_high", "too_tall", "no_chars", "stacked"]
)
def test_rule_keeps_the_previous_result_without_full_evidence(kind, case):
    chars = [" "] * 1000
    size = 10.0 if case == "body_size" else 14.0
    word = _glyphs(kind, "Caron", 100, 100, 100 + size, 10, 7.0)
    for k, c in enumerate("Caron1"):
        chars[10 + k] = c
    centre = 100 + size / 2 - 0.33 * size
    height = 0.66 * size if case != "too_tall" else 0.9 * size
    if case == "too_high":
        centre = 100 + size / 2 - 0.6 * size
    start = 15 if case != "far_source" else 40
    mark = _line([_glyphs(kind, "1", 135, centre - height / 2, centre + height / 2, start, 3.0)])
    lines = [[mark, _line([word])]]
    if case == "other_line_between":
        chars[14] = "x"
        other = _line([_glyphs(kind, "x", 400, 300, 310, 14)])
        lines.append([other])
        word = _glyphs(kind, "Caro", 100, 100, 100 + size, 10, 7.0)
        lines[0][1] = _line([word])
        mark = _line([_glyphs(kind, "1", 128, centre - height / 2, centre + height / 2, 15, 3.0)])
        lines[0][0] = mark
    if case == "stacked":
        lower = 100 + size / 2 + 0.33 * size
        lines[0].append(_line([_glyphs(kind, "2", 135, lower - height / 2, lower + height / 2, 16, 3.0)]))
        chars[16] = "2"
    title, body, _ = _page_with(kind, [])
    layout = _layout([*lines, *[[line] for line in body]])
    memo = {}
    after = scripts.repair(layout, memo, chars=chars)
    if case == "no_chars":
        # Without the raw characters only direct source adjacency counts, which holds here.
        assert after.paragraphs[0].text.startswith("Caron1")
        moved = replace(mark, _groups=((kind(17, "1", *mark._groups[0][0].bbox.__dict__.values(), True),),))
        layout = _layout([[moved, lines[0][1]], *[[line] for line in body]])
        after = scripts.repair(layout, {}, chars=())
        assert after.paragraphs is layout.paragraphs
        return
    assert after.paragraphs is layout.paragraphs, after.paragraphs[0].text
    assert memo.get("native_inline_script_work", {}).get("large_type", ()) == ()
