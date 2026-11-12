# SPDX-License-Identifier: Apache-2.0
"""Single-Han phonetic-guide ordering, using pinned original geometry."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
import json
from pathlib import Path

import pytest

from sailing_pdf import Settings
from sailing_pdf.paper_columnfix import Glyph, Paragraph, TextLine, _upright_layout
from sailing_pdf._native_ruby import order_lines
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def ruby_source():
    record = json.loads((ROOT / "docs/web-cjk-ruby-before.json").read_text(encoding="utf-8"))
    glyphs = [Glyph(*v) for v in record["geometry"]]
    chars = record["raw_chars"]
    _, _, _, lines, _, blocks = _upright_layout(glyphs, chars, Settings(ocr="off"), 595.32)
    block = next(block for block in blocks if block.text.startswith("はつ １ 撥音"))
    ruby = next(line for line in block.lines if line.text == "はつ")
    body = next(line for line in block.lines if line.text.startswith("１ 撥音"))
    return blocks, lines, chars, block, ruby, body


def test_original_ruby_follows_whole_body_line_with_exact_ownership_and_boxes(ruby_source):
    blocks, lines, chars, block, ruby, body = ruby_source
    work = {}
    result, ordered = order_lines(blocks, lines, chars, _work=work)
    revised = next(p for p in result if p.bbox == block.bbox)
    assert revised.text == body.text + " はつ"
    assert revised.lines == (body, ruby)
    assert ordered.index(body) + 1 == ordered.index(ruby)
    old = [g for line in lines for group in line._groups for g in group]
    new = [g for line in ordered for group in line._groups for g in group]
    assert Counter(g.index for g in old) == Counter(g.index for g in new)
    assert {g.index: (g.char, g.x0, g.y0, g.x1, g.y1) for g in old} == {
        g.index: (g.char, g.x0, g.y0, g.x1, g.y1) for g in new
    }
    assert Counter("".join("".join(p.text.split()) for p in result)) == Counter(
        "".join("".join(p.text.split()) for p in blocks)
    )
    assert work["moved"] == 1 and work["spent"] <= work["limit"]


@pytest.mark.parametrize(
    "defect",
    ["large_guide", "off_base", "source_text", "ambiguous", "budget", "latin", "custom_join"],
)
def test_uncertain_guide_preserves_original_lines(ruby_source, defect):
    blocks, lines, chars, block, ruby, body = ruby_source
    if defect == "source_text":
        chars = list(chars)
        chars[55] = "X"
    elif defect == "custom_join":
        block = replace(block, text=block.text.replace(" ", "\n", 1))
    elif defect == "ambiguous":
        duplicate = TextLine(body.text, body.bbox, body._groups)
        lines = (*lines, duplicate)
        block = replace(
            block, lines=(*block.lines, duplicate), text=block.text + " " + duplicate.text
        )
    elif defect in ("large_guide", "off_base", "latin"):
        modified = []
        for index, g in enumerate(g for group in ruby._groups for g in group):
            modified.append(
                Glyph(
                    g.index,
                    ("a", "b")[index] if defect == "latin" else g.char,
                    g.x0 + (40 if defect == "off_base" else 0),
                    g.y0,
                    g.x1 + (40 if defect == "off_base" else 0),
                    g.y0 + 11 if defect == "large_guide" else g.y1,
                    g.upright,
                )
            )
        revised = TextLine(
            "ab" if defect == "latin" else ruby.text,
            replace(
                ruby.bbox,
                x0=ruby.bbox.x0 + (40 if defect == "off_base" else 0),
                x1=ruby.bbox.x1 + (40 if defect == "off_base" else 0),
                y1=ruby.bbox.y0 + 11 if defect == "large_guide" else ruby.bbox.y1,
            ),
            (tuple(modified),),
        )
        lines = tuple(revised if line is ruby else line for line in lines)
        local = tuple(revised if line is ruby else line for line in block.lines)
        block = Paragraph(" ".join(line.text for line in local), block.bbox, local)
    blocks = tuple(block if p.bbox == block.bbox else p for p in blocks)
    work = {}
    result, ordered = order_lines(
        blocks, lines, chars, limit=0 if defect == "budget" else 200000, _work=work
    )
    assert result is blocks and ordered is lines
    assert work["moved"] == 0
    if defect == "budget":
        assert work["limited"] and work["spent"] == 0


def test_source_budget_spent_after_an_earlier_match_keeps_all_original_results(ruby_source):
    blocks, lines, chars, block, ruby, body = ruby_source
    duplicate = TextLine(body.text, body.bbox, body._groups)
    lines = (*lines, duplicate)
    local = (*block.lines, duplicate)
    revised = Paragraph(" ".join(line.text for line in local), block.bbox, local)
    blocks = tuple(revised if p is block else p for p in blocks)
    guide_count = sum(len(group) for group in ruby._groups)
    first_cost = sum(len(group) for group in body._groups) + guide_count
    work = {}
    result, ordered = order_lines(blocks, lines, chars, limit=len(lines) + first_cost, _work=work)
    assert result is blocks and ordered is lines
    assert work["limited"] and work["moved"] == 0 and work["spent"] <= work["limit"]


def test_pages_without_kana_do_not_build_ruby_glyph_candidates():
    class NotGlyphGroups:
        def __bool__(self):
            pytest.fail("non-kana line inspected glyph groups")

    line = TextLine("Ordinary Latin or Korean 한국어", None, NotGlyphGroups())
    blocks, lines = (object(),), (line,)
    assert order_lines(blocks, lines, []) == (blocks, lines)


def test_published_ruby_word_api_and_native_layout_share_the_reordered_line(monkeypatch):
    import hashlib
    import sailing_pdf
    from sailing_pdf import _ocr, _process
    from sailing_pdf.paper_columnfix import analyze_page

    manifest = json.loads((ROOT / "docs/web-real-cjk-corpus.json").read_text(encoding="utf-8"))
    item = next(s for s in manifest["sources"] if s["id"] == "jp-romanization")
    path = cached("web-real-corpus", item["filename"])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]
    monkeypatch.setattr(
        _process, "run_bounded", lambda *_a, **_k: pytest.fail("ruby order started OCR")
    )
    monkeypatch.setattr(_ocr, "run_bounded", _process.run_bounded)
    with sailing_pdf.open(path, settings=Settings(ocr_refine=False)) as document:
        page = document[2]
        result = page.extract()
        words = page.get_text("words")
        assert "native_ruby_reading_order" in result.diagnostics.warnings
        # The page's ruled 6x3 example table (vertical rules between the three columns,
        # rows ア列 to オ列, checked on the render) is a table block; its plain text joins
        # cells with " | ", which is no glyph. Compare glyph characters: prose and cells.
        assert [len(t.rows) for t in page.find_tables()] == [6]
        payload = "".join(b.content if b.type == "text" else "".join("".join(row) for row in b.rows)
                          for b in result.blocks)
        assert "".join(payload.split()) == "".join("".join(w[4] for w in words).split())
        guides = [w for w in words if w[4] == "はつ"]
        assert len(guides) == 1 and guides[0][1] < 137.9
        native = document._load(2)
        try:
            markdown = analyze_page(native, 3, document.settings).markdown
        finally:
            native.close()
    # Native analysis has no tables: it matches the public pipeline without them.
    without_tables = sailing_pdf.extract(path, tables=False, render_pages=False, extract_images=False,
                                         settings=Settings(ocr_refine=False))
    assert markdown == without_tables.pages[2].text
