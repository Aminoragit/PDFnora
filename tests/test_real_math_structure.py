# SPDX-License-Identifier: Apache-2.0
"""Numbered equations on an unchanged official two-column paper page."""

import hashlib
import json
from pathlib import Path
from dataclasses import replace
from collections import Counter

import pytest
import sailing_pdf
from sailing_pdf import _ocr, _process
from sailing_pdf import _native_math_structure as math_layout, paper_columnfix as core
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = (
    "P_{s}(x)^{(i)} = \\frac{exp(g_{θ_{s}}(x)^{(i)}/τ_{s})}{∑_{k=1}^{K}exp(g_{θ_{s}}(x)^{(k)}/τ_{s})}, (1)",
    "min_{θ_{s}} H(P_{t}(x), P_{s}(x)), (2)",
    "min_{θ_{s}} ∑_{x∈{x_{1}^{g},x_{2}^{g}}} ∑_{\\substack{x^{′}∈V\\\\x^{′}≠x}} H(P_{t}(x), P_{s}(x^{′})). (3)",
)


def test_original_numbered_equations_keep_fraction_and_operator_limits(monkeypatch):
    source = json.loads((ROOT / "docs/web-real-two-column-negation.json").read_text())
    path = cached("web-real-corpus/dino-iccv2021.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["input_sha256"]

    def forbidden(*_args, **_kwargs):
        raise AssertionError("native equation structure started OCR")

    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    monkeypatch.setattr(_process, "run_bounded", forbidden)
    with sailing_pdf.open(
        path, settings=sailing_pdf.Settings(ocr="auto", ocr_languages="eng")
    ) as document:
        page = document[2]
        result = page.extract()
        for expected in EXPECTED:
            assert expected in result.text
        glyphs, chars = page._memo["prepared"]
        assert [
            (g.index, g.char, g.x0, g.y0, g.x1, g.y1, g.upright) for g in glyphs
        ] == [tuple(g) for g in source["glyphs"]]
        assert chars == source["raw_chars"]
        assert "native_math_structure_restored" in result.diagnostics.warnings
        assert "native_math_structure_uncertain" not in result.diagnostics.warnings
        old_code = next(
            b["text"] for b in source["blocks"] if b["markdown"].startswith("```\n")
        )
        assert (
            next(b.content for b in result.blocks if b.markdown.startswith("```\n"))
            == old_code
        )


@pytest.fixture
def frozen():
    source = json.loads((ROOT / "docs/web-real-two-column-negation.json").read_text())
    glyphs = {row[0]: core.Glyph(*row) for row in source["glyphs"]}
    blocks, lines = [], []
    for number in (5, 10, 12):
        block = source["blocks"][number]
        local = tuple(
            core.TextLine(
                row["text"],
                core.Box(**row["rect"]),
                tuple(tuple(glyphs[i] for i in group) for group in row["groups"]),
                tuple(row.get("word_texts", ())),
            )
            for row in block["lines"]
        )
        blocks.append(core.Paragraph(block["text"], core.Box(**block["rect"]), local))
        lines.extend(local)
    layout = core.LayoutResult(
        3,
        "two_column",
        297,
        0.85,
        "\n\n".join(b.text for b in blocks),
        tuple(lines),
        (),
        tuple(blocks),
    )
    rules = json.loads((ROOT / "docs/web-real-math-rules-probe.json").read_text())[
        "horizontal"
    ]
    return layout, source, rules


@pytest.mark.parametrize(
    "case", ["missing_rule", "nonmonotone_source", "budget", "stretchy_delimiter"]
)
def test_real_equation_rejection_keeps_its_source_structure(monkeypatch, frozen, case):
    layout, source, rules = frozen
    block = layout.paragraphs[
        1 if case in ("nonmonotone_source", "stretchy_delimiter") else 0
    ]
    if case in ("nonmonotone_source", "stretchy_delimiter"):
        revised = []
        for line in block.lines:
            groups = tuple(
                tuple(
                    core.Glyph(
                        g.index, g.char, g.x0 - 25, g.y0, g.x1 - 25, g.y1, g.upright
                    )
                    if case == "nonmonotone_source" and g.index == 3856
                    else core.Glyph(
                        g.index, g.char, g.x0, g.y0, g.x1, g.y1 + 20, g.upright
                    )
                    if case == "stretchy_delimiter" and g.index == 3857
                    else g
                    for g in group
                )
                for group in line._groups
            )
            revised.append(replace(line, _groups=groups))
        block = replace(block, lines=tuple(revised))
    before = replace(
        layout, paragraphs=(block,), lines=block.lines, markdown=block.text
    )
    if case == "budget":
        monkeypatch.setattr(math_layout, "MAX_WORK", 1)
    memo = {}
    result = math_layout.repair(
        None,
        before,
        chars=source["raw_chars"],
        overlays=source["font_mapping_work"]["overlays"],
        rules=() if case == "missing_rule" else rules,
        memo=memo,
    )
    assert result.paragraphs is before.paragraphs and result.lines is before.lines
    assert result.markdown == before.markdown
    assert "native_math_structure_restored" not in result.warnings
    assert memo["native_math_structure_work"]["restored"] == ()
    assert memo["native_math_structure_work"]["fractions"] == 0
    assert (
        "native_math_structure_limit_exceeded"
        if case == "budget"
        else "native_math_structure_uncertain"
    ) in result.warnings


def test_actual_white_margin_pixels_do_not_prove_a_fraction_line(frozen):
    import math
    from contextlib import closing
    from PIL import Image

    layout, source, rules = frozen
    block = layout.paragraphs[0]
    before = replace(
        layout, paragraphs=(block,), lines=block.lines, markdown=block.text
    )
    bitmaps, views = [], []

    class Bitmap:
        def __init__(self, image):
            self.image = image
            self.width, self.height = image.size
            self.closed = False

        def to_pil(self):
            result = self.image.copy()
            views.append(result)
            return result

        def close(self):
            self.image.close()
            self.closed = True

    with closing(
        Image.open(ROOT / "docs/assets/dino-iccv2021-page3-original.png")
    ) as original:
        with closing(original.convert("RGB")) as source_pixels:

            class WhiteMarginPage:
                def get_bbox(self):
                    return 0, 0, 612, 792

                def get_rotation(self):
                    return 0

                def render(self, *, scale, crop, **_kwargs):
                    a, b, c, d = (math.ceil(v * scale) for v in crop)
                    w, h = (
                        math.ceil(612 * scale) - a - c,
                        math.ceil(792 * scale) - b - d,
                    )
                    image = source_pixels.crop((0, 0, w, h))
                    assert image.getextrema() == ((255, 255),) * 3
                    bitmap = Bitmap(image)
                    bitmaps.append(bitmap)
                    return bitmap

            memo = {}
            result = math_layout.repair(
                WhiteMarginPage(),
                before,
                chars=source["raw_chars"],
                overlays=source["font_mapping_work"]["overlays"],
                rules=rules,
                memo=memo,
            )
    assert result.paragraphs is before.paragraphs and result.lines is before.lines
    assert "fraction_rule_not_visible" in memo["native_math_structure_work"]["reasons"]
    assert len(bitmaps) == len(views) == 1 and bitmaps[0].closed
    with pytest.raises(ValueError):
        views[0].getpixel((0, 0))


def test_selected_text_only_page_loads_fraction_geometry_once(monkeypatch):
    from sailing_pdf.extraction import extract_page
    from sailing_pdf import _native_visibility

    def forbidden(*_args, **_kwargs):
        raise AssertionError("equation reconstruction started OCR")

    monkeypatch.setattr(_process, "run_bounded", forbidden)
    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    # Isolate the new fraction-specific upgrade from older panel/overpaint hints.
    monkeypatch.setattr(
        _native_visibility, "needs_geometry", lambda *_args, **_kwargs: False
    )
    path = cached("web-real-corpus/dino-iccv2021.pdf")
    source = json.loads((ROOT / "docs/web-real-two-column-negation.json").read_text())
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["input_sha256"]
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        loads = []
        native = document._load

        def load(index, text_only=False):
            loads.append((index, text_only))
            return native(index, text_only)

        monkeypatch.setattr(document, "_load", load)
        memo = {}
        result = extract_page(document, 2, tables=False, memo=memo)
        assert loads == [(2, True), (2, False)]
        assert all(expression in result.text for expression in EXPECTED)
        assert "native_math_geometry_needed" not in result.diagnostics.warnings
        assert memo["native_math_structure_work"]["bar_probes"] == 1
        assert Counter(
            g.index
            for line in memo["word_source_lines"]
            for group in line._groups
            for g in group
        ) == Counter(g[0] for g in source["glyphs"])


def test_native_fraction_render_failure_keeps_original_text(frozen):
    layout, source, rules = frozen
    block = layout.paragraphs[0]
    before = replace(
        layout, paragraphs=(block,), lines=block.lines, markdown=block.text
    )

    class UnavailablePage:
        def get_bbox(self):
            return 0, 0, 612, 792

        def get_rotation(self):
            return 0

        def render(self, **_kwargs):
            raise core.pdfium.PdfiumError("fraction crop unavailable")

    memo = {}
    result = math_layout.repair(
        UnavailablePage(),
        before,
        chars=source["raw_chars"],
        overlays=source["font_mapping_work"]["overlays"],
        rules=rules,
        memo=memo,
    )
    assert result.lines is before.lines and result.paragraphs is before.paragraphs
    assert result.markdown == before.markdown
    assert "math_geometry_unavailable" in memo["native_math_structure_work"]["reasons"]
    assert "native_math_structure_uncertain" in result.warnings


def test_unverified_mixed_script_text_is_not_rewritten(frozen):
    layout, source, rules = frozen
    block = layout.paragraphs[1]
    lines = tuple(
        replace(
            line,
            _groups=tuple(
                tuple(
                    core.Glyph(g.index, "각", g.x0, g.y0, g.x1, g.y1, g.upright)
                    if g.index == 3856
                    else g
                    for g in group
                )
                for group in line._groups
            ),
        )
        for line in block.lines
    )
    block = replace(block, lines=lines)
    before = replace(layout, paragraphs=(block,), lines=lines, markdown=block.text)
    result = math_layout.repair(None, before, chars=source["raw_chars"], rules=rules)
    assert result is before
