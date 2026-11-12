# SPDX-License-Identifier: Apache-2.0
"""Two-level native bullets on the unchanged official TEMPO PDF/PPTX pair."""

from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path

import pytest
import sailing_pdf
from sailing_pdf import _native_paragraphs as paragraphs, _ocr, _process
from sailing_pdf import paper_columnfix as core
from sailing_pdf._native_code import paragraph_markdown
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


def _read(name):
    return json.loads((ROOT / "docs" / name).read_text(encoding="utf-8"))


def _expected():
    reference = _read("web-real-nested-list-reference.json")
    content, markdown = [], []
    for row in reference["paragraphs"]:
        text = ("• " if row["bullet"] else "") + row["text"]
        content.append(text)
        markdown.append(
            "    " * row["level"] + "- " + row["text"]
            if row["bullet"] else text
        )
    return content, markdown


def test_original_nested_list_matches_pptx_and_preserves_native_records(monkeypatch):
    source = _read("web-real-nested-list-before.json")
    path = cached("web-real-corpus/tempo-paired.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["source_sha256"]

    def forbidden(*_args, **_kwargs):
        raise AssertionError("native nested list started OCR")

    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    monkeypatch.setattr(_process, "run_bounded", forbidden)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[13]
        result = page.extract()
        blocks = [b for b in result.blocks if b.type == "text"]
        content, markdown = _expected()
        assert [b.content for b in blocks] == content
        assert [b.markdown for b in blocks] == markdown
        assert result.markdown == "\n\n".join(markdown)
        words = page.get_text("words")
        assert [list(w[:5]) for w in words] == [w[:5] for w in source["words"]]
        glyphs, chars = page._memo["prepared"]
        assert [
            [g.index, g.char, g.x0, g.y0, g.x1, g.y1, g.upright] for g in glyphs
        ] == source["glyphs"]
        assert chars == source["raw_chars"]
        assert all(b.source == "native" for b in blocks)
        if target := os.environ.get("SAILING_PDF_NESTED_LIST_EVIDENCE"):
            Path(target).write_text(
                json.dumps(dict(
                    page=14, text=result.text, markdown=result.markdown,
                    paragraphs=[b.content for b in blocks],
                    preserved_glyphs=len(glyphs), preserved_word_records=len(words),
                    warnings=result.diagnostics.warnings,
                    work=page._memo.get("native_paragraph_work"),
                ), ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
            )


@pytest.fixture
def frozen():
    source = _read("web-real-nested-list-before.json")
    lines = core._get_lines(
        [core.Glyph(*g) for g in source["glyphs"]],
        source["raw_chars"], core.Settings(ocr="off"),
    )
    local = tuple(lines[1:-1])
    assert len(local) == 15
    block = core.Paragraph(source["blocks"][1]["content"],
                           core.Box(**source["blocks"][1]["rect"]), local)
    return core.LayoutResult(14, "single_column", None, .85, block.text,
                             local, (), (block,)), source


@pytest.mark.parametrize("reason", ["column_same_y", "continuation_misaligned", "singleton_level"])
def test_uncertain_nested_geometry_keeps_existing_groups(frozen, reason):
    layout, source = frozen
    lines = list(layout.lines)
    if reason == "column_same_y":
        line = lines[1]
        offset = lines[0].y - line.y
        lines[1] = replace(line, bbox=replace(line.bbox,
                           y0=line.bbox.y0 + offset, y1=line.bbox.y1 + offset))
    elif reason == "continuation_misaligned":
        line = lines[2]
        lines[2] = replace(line, bbox=replace(line.bbox, x0=line.bbox.x0 + 60))
    else:
        # Keep only one child marker; a second x cluster alone is insufficient.
        lines = lines[:3]
    block = replace(layout.paragraphs[0], lines=tuple(lines))
    before = replace(layout, paragraphs=(block,), lines=tuple(lines))
    after = paragraphs.repair(before, (792, 612), chars=source["raw_chars"])
    assert after is before


def test_nested_repair_is_idempotent_and_preserves_line_identity(frozen):
    layout, source = frozen
    result = paragraphs.repair(layout, (792, 612), chars=source["raw_chars"])
    content, markdown = _expected()
    assert [p.text for p in result.paragraphs] == content[1:-1]
    assert [paragraph_markdown(p) for p in result.paragraphs] == markdown[1:-1]
    assert tuple(line for p in result.paragraphs for line in p.lines) == layout.lines
    assert all(a is b for a, b in zip(
        (line for p in result.paragraphs for line in p.lines), layout.lines))
    assert paragraphs.repair(result, (792, 612), chars=source["raw_chars"]) is result
