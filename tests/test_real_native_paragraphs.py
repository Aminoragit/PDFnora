# SPDX-License-Identifier: Apache-2.0
"""Explicit native paragraph boundaries on an unchanged PDF/PPTX slide pair."""

from dataclasses import replace
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import unicodedata

import pytest
import sailing_pdf
from sailing_pdf import _ocr, _process, paper_columnfix as core
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


def normalized(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()


def test_original_slide_preserves_explicit_paragraphs(monkeypatch):
    before = json.loads((ROOT / "docs/web-real-tempo-bullets-before.json").read_text())
    reference = json.loads(
        (ROOT / "docs/web-real-paragraph-reference.json").read_text()
    )
    path = cached("web-real-corpus/tempo-paired.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before["input_sha256"]

    def forbidden(*_args, **_kwargs):
        raise AssertionError("native paragraph boundaries started OCR")

    monkeypatch.setattr(_process, "run_bounded", forbidden)
    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    with sailing_pdf.open(
        path, settings=sailing_pdf.Settings(ocr="off", ocr_languages="eng")
    ) as document:
        page = document[1]
        result = page.extract()
        blocks = [b for b in result.blocks if b.type == "text"]
        assert list(map(normalized, (b.content for b in blocks))) == list(
            map(normalized, reference["expected_paragraphs"])
        )
        assert "GEO-CAPE mission design team" in result.text
        words = page.get_text("words")
        assert [list(w[:5]) for w in words] == [w[:5] for w in before["words"]]
        glyphs, chars = page._memo["prepared"]
        assert [
            (g.index, g.char, g.x0, g.y0, g.x1, g.y1, g.upright) for g in glyphs
        ] == [tuple(g) for g in before["glyphs"]]
        assert chars == before["raw_chars"]
        assert Counter(
            g.index
            for line in page._memo["word_source_lines"]
            for group in line._groups
            for g in group
        ) == Counter(g.index for g in glyphs)
        if target := os.environ.get("SAILING_PDF_PARAGRAPH_EVIDENCE"):
            Path(target).write_text(
                json.dumps(
                    dict(
                        page=2,
                        text=result.text,
                        markdown=result.markdown,
                        words=words,
                        paragraphs=[b.content for b in blocks],
                        warnings=result.diagnostics.warnings,
                        work=page._memo.get("native_paragraph_work"),
                        preserved_source_glyphs=len(glyphs),
                        preserved_word_geometry_and_text=len(words),
                    ),
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )


@pytest.fixture
def frozen():
    source = json.loads((ROOT / "docs/web-real-tempo-bullets-before.json").read_text())
    glyphs = [core.Glyph(*g) for g in source["glyphs"]]
    lines = core._get_lines(glyphs, source["raw_chars"], core.Settings(ocr="off"))
    blocks = []
    for data in source["blocks"]:
        box = core.Box(**data["rect"])
        local = tuple(
            line
            for line in lines
            if box.x0 - 0.1 <= line.bbox.x0
            and line.bbox.x1 <= box.x1 + 0.1
            and box.y0 - 0.1 <= line.bbox.y0
            and line.bbox.y1 <= box.y1 + 0.1
        )
        blocks.append(core.Paragraph(data["text"], box, local))
    assert sum(len(b.lines) for b in blocks) == len(lines) == 26
    return core.LayoutResult(
        2,
        "single_column",
        None,
        0.85,
        source["markdown"],
        tuple(lines),
        (),
        tuple(blocks),
    ), source


@pytest.mark.parametrize(
    "reason",
    [
        "single_marker",
        "misaligned_marker",
        "footer_not_bottom",
        "preformatted",
        "budget",
    ],
)
def test_boundary_admission_preserves_uncertain_original_groups(
    monkeypatch, frozen, reason
):
    from sailing_pdf import _native_paragraphs as paragraphs

    layout, source = frozen
    block = (
        layout.paragraphs[-1] if reason == "footer_not_bottom" else layout.paragraphs[2]
    )
    dimensions = (792, 1224) if reason == "footer_not_bottom" else (792, 612)
    if reason == "single_marker":
        lines = block.lines[:2]
        block = core.Paragraph(
            " ".join(line.text for line in lines),
            core.union_box([line.bbox for line in lines]),
            lines,
        )
    elif reason == "misaligned_marker":
        line = block.lines[-2]
        groups = tuple(
            tuple(
                core.Glyph(g.index, g.char, g.x0 + 40, g.y0, g.x1 + 40, g.y1, g.upright)
                if g.char == "•"
                else g
                for g in group
            )
            for group in line._groups
        )
        block = replace(
            block,
            lines=tuple(
                replace(old, _groups=groups) if old is line else old
                for old in block.lines
            ),
        )
    elif reason == "preformatted":
        object.__setattr__(block, "preformatted", True)
    elif reason == "budget":
        monkeypatch.setattr(paragraphs, "MAX_GLYPHS", 1)
    before = replace(
        layout, paragraphs=(block,), lines=block.lines, markdown=block.text
    )
    result = paragraphs.repair(before, dimensions, chars=source["raw_chars"])
    assert result.paragraphs is before.paragraphs and result.lines is before.lines
    assert result.markdown == before.markdown


def test_source_space_is_not_removed_when_rebuilding_list(frozen):
    from sailing_pdf import _native_paragraphs as paragraphs

    layout, source = frozen
    block = layout.paragraphs[4]
    chars = list(source["raw_chars"])
    chars.insert(1166, " ")
    lines = tuple(
        replace(
            line,
            _groups=tuple(
                tuple(
                    core.Glyph(g.index + 1, g.char, g.x0, g.y0, g.x1, g.y1, g.upright)
                    if g.index >= 1166
                    else g
                    for g in group
                )
                for group in line._groups
            ),
        )
        for line in block.lines
    )
    before = replace(
        layout,
        paragraphs=(replace(block, lines=lines),),
        lines=lines,
        markdown=block.text,
    )
    result = paragraphs.repair(before, (792, 612), chars=chars)
    assert "GEO- CAPE mission design team" in result.markdown
    assert "GEO-CAPE mission design team" not in result.markdown


def test_native_analysis_preserves_the_same_original_paragraphs():
    reference = json.loads(
        (ROOT / "docs/web-real-paragraph-reference.json").read_text()
    )
    source = json.loads((ROOT / "docs/web-real-tempo-bullets-before.json").read_text())
    path = cached("web-real-corpus/tempo-paired.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["input_sha256"]
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(1)
        try:
            result = core.analyze_page(page, 2, document.settings)
            assert list(map(normalized, (p.text for p in result.paragraphs))) == list(
                map(normalized, reference["expected_paragraphs"])
            )
        finally:
            page.close()


def test_rebuilding_real_list_does_not_strip_a_preserved_code_block(frozen):
    from sailing_pdf import _native_paragraphs as paragraphs
    from sailing_pdf._native_code import paragraph_markdown

    layout, source = frozen
    snapshot = json.loads(
        (ROOT / "docs/web-real-two-column-structure-final.json").read_text()
    )
    data = next(b for b in snapshot["blocks"] if b["markdown"].startswith("```\n"))
    glyphs = {row[0]: core.Glyph(*row) for row in snapshot["glyphs"]}
    lines = tuple(
        core.TextLine(
            row["text"],
            core.Box(**row["rect"]),
            tuple(tuple(glyphs[i] for i in group) for group in row["groups"]),
            tuple(row["word_texts"]),
        )
        for row in data["lines"]
    )
    code = core.Paragraph(data["text"], core.Box(**data["rect"]), lines)
    object.__setattr__(code, "preformatted", True)
    block = layout.paragraphs[2]
    before = replace(
        layout,
        paragraphs=(code, block),
        lines=(*code.lines, *block.lines),
        markdown=paragraph_markdown(code) + "\n\n" + block.text,
    )
    result = paragraphs.repair(before, (792, 612), chars=source["raw_chars"])
    assert result.paragraphs[0] is code and len(result.paragraphs) == 4
    assert result.markdown.startswith(data["markdown"] + "\n\n")
    assert result.lines is before.lines
