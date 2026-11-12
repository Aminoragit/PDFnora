# SPDX-License-Identifier: Apache-2.0
"""Detached inline scripts on an unchanged official two-column paper page."""

import hashlib
import json
from pathlib import Path
from dataclasses import replace
from collections import Counter

import pytest
import sailing_pdf
from sailing_pdf import _native_inline_scripts as scripts, _ocr, _process
from sailing_pdf import paper_columnfix as core
from sailing_pdf import _native_math_structure as structure
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


def test_original_inline_scripts_follow_their_bases_without_ocr(monkeypatch):
    monkeypatch.setattr(structure, "repair", lambda _page, layout, **_kwargs: layout)
    source = json.loads((ROOT / "docs/web-real-two-column-math-shape.json").read_text())
    path = cached("web-real-corpus/dino-iccv2021.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["input_sha256"]

    def forbidden(*_args, **_kwargs):
        raise AssertionError("native inline script repair started OCR")

    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    monkeypatch.setattr(_process, "run_bounded", forbidden)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[2]
        result = page.extract()
        assert "resolution 224^{2} covering" in result.text
        assert "resolution 96^{2} covering" in result.text
        assert "network g_{θ_{s}} to match" in result.text
        assert "network g_{θ_{t}}, parameterized" in result.text
        assert "network g_{θ_{t}}, we learn" in result.text
        assert "global views, x_{1}^{g} and x_{2}^{g} and several" in result.text
        assert "native_inline_scripts_restored" in result.diagnostics.warnings
        assert page._memo["native_inline_script_work"]["joined"] == (
            2325,
            2378,
            3715,
            4216,
            4229,
            4726,
            4846,
        )
        glyphs, chars = page._memo["prepared"]
        assert [
            (g.index, g.char, g.x0, g.y0, g.x1, g.y1, g.upright) for g in glyphs
        ] == [
            (row[0], "′" if row[0] in (4510, 4518, 4542) else row[1], *row[2:])
            for row in source["glyphs"]
        ]
        expected_chars = list(source["raw_chars"])
        for index in (4510, 4518, 4542):
            expected_chars[index] = "′"
        assert chars == expected_chars
        code = next(b for b in source["blocks"] if b["markdown"].startswith("```\n"))
        assert (
            next(b.content for b in result.blocks if b.markdown.startswith("```\n"))
            == code["text"]
        )
        words = page.get_text("words")
        assert len(words) == len(source["words"]) - 5
        assert {w[4] for w in words} >= {"224^{2}", "96^{2}", "g_{θ_{s}}", "g_{θ_{t}},"}


@pytest.fixture
def frozen_original_layout():
    source = json.loads((ROOT / "docs/web-real-two-column-math-shape.json").read_text())
    glyphs = {row[0]: core.Glyph(*row) for row in source["glyphs"]}
    blocks, lines = [], []
    for block in source["blocks"]:
        local = tuple(
            core.TextLine(
                line["text"],
                core.Box(**line["rect"]),
                tuple(tuple(glyphs[i] for i in group) for group in line["groups"]),
            )
            for line in block["lines"]
        )
        blocks.append(core.Paragraph(block["text"], core.Box(**block["rect"]), local))
        lines.extend(local)
    return core.LayoutResult(
        3, "two_column", 297, 0.85, source["markdown"], tuple(lines), (), tuple(blocks)
    )


def test_frozen_original_component_preserves_all_source_glyph_ownership(
    frozen_original_layout,
):
    before = frozen_original_layout
    work = {}
    after = scripts.repair(before, work)

    def ownership(layout):
        return Counter(
            id(g) for line in layout.lines for group in line._groups for g in group
        )

    assert ownership(before) == ownership(after)
    assert work["native_inline_script_work"]["joined"] == (2325, 2378, 3715, 4726, 4846)
    assert len(before.lines) - len(after.lines) == 5
    assert scripts.repair(after) is after
    assert [block.bbox for block in after.paragraphs] == [
        block.bbox for block in before.paragraphs
    ]


@pytest.mark.parametrize(
    "case", ["source_gap", "wrong_position", "different_paragraph", "scan_limit"]
)
def test_frozen_actual_inline_script_rejection_guards(
    monkeypatch, frozen_original_layout, case
):
    before = frozen_original_layout
    # Isolate the actual paragraph and its actual nested s script; other source
    # characters and their geometry are untouched, with no generated PDF.
    block = before.paragraphs[4]
    host = next(line for line in block.lines if line.text.startswith("train a student"))
    small = next(line for line in block.lines if line.text == "s")
    if case == "source_gap":
        g = small._groups[0][0]
        moved = core.Glyph(g.index + 1, g.char, g.x0, g.y0, g.x1, g.y1, g.upright)
        small = replace(small, _groups=((moved,),))
    elif case == "wrong_position":
        g = small._groups[0][0]
        moved = core.Glyph(g.index, g.char, g.x0 + 40, g.y0, g.x1 + 40, g.y1, g.upright)
        small = replace(small, bbox=moved.bbox, _groups=((moved,),))
    if case == "scan_limit":
        first_cost = sum(len(group) for line in block.lines for group in line._groups)
        monkeypatch.setattr(scripts, "MAX_GLYPHS", first_cost)
    else:
        local = (host, small)
        paragraphs = (
            (
                core.Paragraph(host.text, host.bbox, (host,)),
                core.Paragraph(small.text, small.bbox, (small,)),
            )
            if case == "different_paragraph"
            else (core.Paragraph(scripts._joined(local), block.bbox, local),)
        )
        before = replace(before, paragraphs=paragraphs, lines=local)
    memo = {}
    after = scripts.repair(before, memo)
    assert after.paragraphs is before.paragraphs and after.lines is before.lines
    assert "native_inline_scripts_restored" not in after.warnings
    assert memo["native_inline_script_work"]["joined"] == ()
    if case == "scan_limit":
        assert "native_inline_scripts_limit_exceeded" in after.warnings
        assert memo["native_inline_script_work"]["limited"]


def test_native_analysis_preserves_nested_script_representation():
    path = cached("web-real-corpus/dino-iccv2021.pdf")
    source = json.loads((ROOT / "docs/web-real-two-column-math-shape.json").read_text())
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["input_sha256"]
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(2)
        try:
            prepared = (
                [core.Glyph(*row) for row in source["glyphs"]],
                source["raw_chars"],
            )
            result = core.analyze_page(page, 3, document.settings, prepared=prepared)
            assert "resolution 224^{2} covering" in result.markdown
            assert "network g_{θ_{s}} to match" in result.markdown
            assert (
                "global views, x_{1}^{g} and x_{2}^{g} and several" in result.markdown
            )
            assert "native_inline_scripts_restored" in result.warnings
            assert any(w.text == "224^{2}" for line in result.lines for w in line.words)
        finally:
            page.close()


def test_text_only_native_path_restores_math_and_inline_scripts_without_ocr(
    monkeypatch,
):
    from sailing_pdf.extraction import extract_page

    source = json.loads((ROOT / "docs/web-real-two-column-math-shape.json").read_text())
    path = cached("web-real-corpus/dino-iccv2021.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["input_sha256"]

    def forbidden(*_args, **_kwargs):
        raise AssertionError("text-only math extraction started OCR")

    monkeypatch.setattr(_process, "run_bounded", forbidden)
    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        result = extract_page(document, 2, tables=False)
        assert result.text.count("∑") == 3
        assert "resolution 224^{2} covering" in result.text
        assert "native_math_mapping_failed" not in result.diagnostics.warnings


def test_actual_crlf_script_component_preserves_glyphs_and_recovers_word_boundaries(
    frozen_original_layout,
):
    source = json.loads((ROOT / "docs/web-real-two-column-math-shape.json").read_text())
    before = frozen_original_layout
    memo = {}
    after = scripts.repair(before, memo, chars=source["raw_chars"])
    assert "global views, x_{1}^{g} and x_{2}^{g} and several" in after.markdown
    assert memo["native_inline_script_work"]["bridged"] == (4216, 4229)
    assert Counter(
        id(g) for line in before.lines for group in line._groups for g in group
    ) == Counter(id(g) for line in after.lines for group in line._groups for g in group)
    assert scripts.repair(after, chars=source["raw_chars"]) is after
    words = [w.text for line in after.lines for w in line.words]
    assert "x_{1}^{g}" in words and "x_{2}^{g}" in words
    assert "x1and" not in words and "x2and" not in words


@pytest.mark.parametrize("case", ["different_separator", "no_word_gap"])
def test_original_crlf_script_and_word_space_guards(frozen_original_layout, case):
    source = json.loads((ROOT / "docs/web-real-two-column-math-shape.json").read_text())
    chars = list(source["raw_chars"])
    before = frozen_original_layout
    if case == "different_separator":
        chars[4214] = "\t"
    else:
        host = next(line for line in before.lines if "x1and" in line.text)
        groups = []
        for group in host._groups:
            groups.append(
                tuple(
                    core.Glyph(
                        g.index, g.char, g.x0 - 2, g.y0, g.x1 - 2, g.y1, g.upright
                    )
                    if g.index in (4222, 4223, 4224)
                    else g
                    for g in group
                )
            )
        updated = replace(host, _groups=tuple(groups))
        before = replace(
            before,
            lines=tuple(updated if line is host else line for line in before.lines),
            paragraphs=tuple(
                replace(
                    block,
                    lines=tuple(
                        updated if line is host else line for line in block.lines
                    ),
                )
                for block in before.paragraphs
            ),
        )
    memo = {}
    after = scripts.repair(before, memo, chars=chars)
    if case == "different_separator":
        assert 4216 not in memo["native_inline_script_work"]["joined"]
        assert 4229 in memo["native_inline_script_work"]["joined"]
        assert any(
            line.text == "g" and line._groups[0][0].index == 4216
            for line in after.lines
        )
    else:
        assert "global views, x_{1}^{g}and x_{2}^{g} and several" in after.markdown
        assert any(
            word.text == "x_{1}^{g}and" for line in after.lines for word in line.words
        )


def test_restored_chemical_subscripts_read_like_formulas_kept_in_their_lines(monkeypatch):
    # The line builder detaches some formula subscripts into lines of their own: on IPCC
    # p58 the 2 of CO2, the 4 of CH4 and the 2 of N2O (source indices 5306, 5320, 5377), on
    # p38 the 4 of the panel heading "(CH4)" when the lettered-panel layout does not run.
    # Restored, they read like the formulas the line builder kept whole (CO2, CH4, N2O),
    # so the characters do not depend on the layout stage. Math scripts keep markup
    # (test_original_inline_scripts_follow_their_bases_without_ocr).
    from sailing_pdf import _native_plot_panels

    manifest = json.loads((ROOT / "docs/web-real-corpus.json").read_text(encoding="utf-8"))
    item = next(s for s in manifest["sources"] if s["id"] == "ipcc-synthesis")
    path = cached("web-real-corpus", item["filename"])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]

    def forbidden(*_args, **_kwargs):
        raise AssertionError("native inline script repair started OCR")

    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    monkeypatch.setattr(_process, "run_bounded", forbidden)
    original = scripts.repair
    runs = []
    for enabled in (False, True):
        monkeypatch.setattr(scripts, "repair", original if enabled else lambda layout, *_a, **_k: layout)
        with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
            page = document[57]
            result = page.extract()
            words = [w[4] for w in page.get_text("words")]
            runs.append(Counter("".join(words)))
            if enabled:
                assert "native_inline_scripts_restored" in result.diagnostics.warnings
                assert page._memo["native_inline_script_work"]["joined"] == (5306, 5320, 5377)
                assert "_{" not in result.text and "^{" not in result.text
                assert not {"CO", "CH", "NO"} & set(words)
            else:
                # Detached: CO 2, CH 4, and N2O read NO with its 2 elsewhere.
                assert {"CO", "CH", "NO"} <= set(words)
    assert runs[0] == runs[1]

    monkeypatch.setattr(_native_plot_panels, "layout", lambda *_a: None)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[37]
        result = page.extract()
        assert result.diagnostics.kind == "single_column"
        assert page._memo["native_inline_script_work"]["joined"] == (783,)
        assert "c) Global methane (CH4) emissions" in result.text
        assert "(CH4)" in [w[4] for w in page.get_text("words")]
