# SPDX-License-Identifier: Apache-2.0
"""Native code formatting on an unchanged official two-column publication."""

import hashlib
import json
from pathlib import Path

import sailing_pdf
from sailing_pdf import paper_columnfix as core
from sailing_pdf import _native_code, _native_inline_scripts, _native_math_encoding
from sailing_pdf import _native_math_structure as structure
import pytest
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


def test_real_algorithm_preserves_grid_and_both_columns_without_changing_words(
    monkeypatch,
):
    # Isolate the code formatter's word conservation from the independently
    # tested inline-script grouping, which intentionally changes five words.
    monkeypatch.setattr(
        _native_inline_scripts, "repair", lambda layout, *_args, **_kwargs: layout
    )
    monkeypatch.setattr(_native_math_encoding, "_PRIME_CODES", frozenset())
    monkeypatch.setattr(_native_math_encoding, "_OVERLAY_CODES", frozenset())
    monkeypatch.setattr(structure, "repair", lambda _page, layout, **_kwargs: layout)
    source = json.loads((ROOT / "docs/web-real-two-column-corpus.json").read_text())[
        "sources"
    ][0]
    path = cached("web-real-corpus", source["filename"])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]
    before = json.loads((ROOT / "docs/web-real-two-column-before.json").read_text())
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[2]
        result = page.extract()
        code = [block for block in result.blocks if block.markdown.startswith("```\n")]
        assert len(code) == 1
        assert "\n    x1, x2 = " in code[0].content
        assert "\ndef H(t, s):\n" in code[0].content
        assert len(code[0].content.splitlines()) >= 20
        # A later encoding fix restores three independently confirmed sums.
        sums = {tuple(g[2:6]) for g in before["glyphs"] if g[0] in (2691, 4476, 4504)}
        expected = [(*word[:4], "∑" if tuple(word[:4]) in sums else word[4])
                    for word in before["words"]]
        # The row-order fix reads the subscript row of Eq. (1) left to right: θs (under
        # g, x 178) before s (after τ, x 218); the snapshot has them the other way round
        # (centres 0.27 pt apart; docs/row-order-fix-2026-11-11.md).
        k = next(k for k, word in enumerate(expected) if (round(word[0], 2), word[4]) == (218.4, "s"))
        assert (round(expected[k + 1][0], 2), expected[k + 1][4]) == (177.95, "θs")
        expected[k], expected[k + 1] = expected[k + 1], expected[k]
        assert [tuple(word[:5]) for word in page.get_text("words")] == expected
        blocks = list(result.blocks)
        index = blocks.index(code[0])
        assert all(block.rect.x1 < 300 for block in blocks[: index - 1])
        assert blocks[index - 1].content.startswith("Algorithm 1")
        assert blocks[index + 1].rect.x0 > 300
        assert "native_code_layout_preserved" in result.diagnostics.warnings


def test_native_analysis_formats_real_algorithm_without_font_queries(monkeypatch):
    source = json.loads((ROOT / "docs/web-real-two-column-corpus.json").read_text())[
        "sources"
    ][0]
    path = cached("web-real-corpus", source["filename"])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]

    def forbidden(*args, **kwargs):
        raise AssertionError("code formatting queried native font metadata")

    monkeypatch.setattr(core.pdfium_raw, "FPDFText_GetFontInfo", forbidden)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(2)
        try:
            result = core.analyze_page(page, 3, document.settings)
            code = [
                block
                for block in result.paragraphs
                if getattr(block, "preformatted", False)
            ]
            assert len(code) == 1
            assert "\n    x1, x2 = " in code[0].text
            assert "```\n" in result.markdown
        finally:
            page.close()


@pytest.mark.parametrize("case", ["nonuniform_width", "off_grid", "budget"])
def test_real_code_geometry_failure_preserves_original_paragraph(monkeypatch, case):
    source = json.loads((ROOT / "docs/web-real-two-column-after.json").read_text())
    selected = next(b for b in source["blocks"] if b["markdown"].startswith("```\n"))
    raw = {row[0]: row for row in source["glyphs"]}
    target = selected["lines"][3]["groups"][0][0]
    glyphs = {}
    for index, row in raw.items():
        values = list(row)
        if index == target and case == "nonuniform_width":
            values[4] += 4
        if index == target and case == "off_grid":
            values[2] += 1.5
            values[4] += 1.5
        glyphs[index] = core.Glyph(*values)
    lines = tuple(
        core.TextLine(
            row["text"],
            core.Box(**row["rect"]),
            tuple(tuple(glyphs[index] for index in group) for group in row["groups"]),
        )
        for row in selected["lines"]
    )
    block = core.Paragraph(selected["text"], core.Box(**selected["rect"]), lines)
    layout = core.LayoutResult(
        3, "two_column", None, 1, block.text, lines, paragraphs=(block,)
    )
    if case == "budget":
        monkeypatch.setattr(_native_code, "MAX_CODE_GLYPHS", 5)
    result = _native_code.preserve(layout)
    assert result.paragraphs == (block,) and result.paragraphs[0] is block
    assert result.markdown == layout.markdown
    assert "native_code_layout_preserved" not in result.warnings
    assert ("native_code_layout_limit_exceeded" in result.warnings) == (
        case == "budget"
    )
