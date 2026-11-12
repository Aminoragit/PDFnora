# SPDX-License-Identifier: Apache-2.0
"""Actual Korean report line wraps with an explicit compound connector."""

from dataclasses import replace
import hashlib
import json
import os
import time
from pathlib import Path

import pytest
import sailing_pdf
from sailing_pdf import _native_paragraphs as paragraphs, _ocr, _process
from sailing_pdf import paper_columnfix as core
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = "전기⋅수도⋅가스의 상승폭이 축소되며"


@pytest.fixture
def frozen():
    source = json.loads((ROOT / "docs/web-real-korean-list-before.json").read_text())
    glyphs = {row[0]: core.Glyph(*row) for row in source["glyphs"]}
    data = source["blocks"][4]
    lines = tuple(
        core.TextLine(
            line["text"],
            core.Box(**line["rect"]),
            tuple(tuple(glyphs[index] for index in group) for group in line["groups"]),
            tuple(line["word_texts"]),
        )
        for line in data["lines"]
    )
    block = core.Paragraph(data["text"], core.Box(**data["rect"]), lines)
    return core.LayoutResult(
        113, "single_column", None, 0.85, block.text, lines, (), (block,)
    ), source


def test_original_compound_connector_preserves_glyph_and_word_ownership(frozen):
    layout, source = frozen
    memo = {}
    result = paragraphs.repair(layout, (596, 842), chars=source["raw_chars"], memo=memo)
    assert EXPECTED in result.markdown
    assert result.lines is layout.lines
    assert result.paragraphs[0].lines is layout.paragraphs[0].lines
    assert result.paragraphs[0].bbox == layout.paragraphs[0].bbox
    assert "native_korean_connector_joined" in result.warnings
    assert paragraphs.repair(result, (596, 842), chars=source["raw_chars"]) is result
    assert memo["native_korean_connector_work"]["joins"] == 1


@pytest.mark.parametrize(
    "case",
    ["source_space", "source_missing", "preformatted", "paragraph_mismatch", "budget"],
)
def test_original_compound_boundary_rejects_unverified_sources(
    monkeypatch, frozen, case
):
    layout, source = frozen
    chars = list(source["raw_chars"])
    assert chars[210] == "⋅" and chars[211:213] == ["\r", "\n"] and chars[213] == "수"
    if case == "source_space":
        chars[211] = " "
    elif case == "source_missing":
        chars = []
    elif case == "preformatted":
        object.__setattr__(layout.paragraphs[0], "preformatted", True)
    elif case == "budget":
        monkeypatch.setattr(paragraphs, "MAX_GLYPHS", 1)
    else:
        block = replace(
            layout.paragraphs[0], text="추가 문구 " + layout.paragraphs[0].text
        )
        layout = replace(layout, paragraphs=(block,), markdown=block.text)
    result = paragraphs.repair(layout, (596, 842), chars=chars)
    if case == "budget":
        assert result.paragraphs is layout.paragraphs and result.lines is layout.lines
        assert result.markdown == layout.markdown
        assert "native_korean_connector_limit_exceeded" in result.warnings
    else:
        assert result is layout


def test_original_korean_report_public_compound_repair(monkeypatch):
    source = json.loads((ROOT / "docs/web-real-korean-list-before.json").read_text())
    path = cached("web-real-corpus", source["source"]["filename"])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["source"]["sha256"]

    def forbidden(*_args, **_kwargs):
        raise AssertionError("native Korean connector started OCR")

    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    monkeypatch.setattr(_process, "run_bounded", forbidden)
    started = time.perf_counter()
    with sailing_pdf.open(
        path, settings=sailing_pdf.Settings(ocr="auto", ocr_languages="kor+eng")
    ) as document:
        page = document[112]
        result = page.extract()
        words = page.get_text("words")
        glyphs, chars = page._memo["prepared"]
        seconds = time.perf_counter() - started
        assert EXPECTED in result.text and EXPECTED in result.markdown
        assert [list(word) for word in words] == source["words"]
        assert [
            (g.index, g.char, g.x0, g.y0, g.x1, g.y1, g.upright) for g in glyphs
        ] == [tuple(g) for g in source["glyphs"]]
        assert chars == source["raw_chars"]
        assert len(result.blocks) == len(source["blocks"])
        changed = []
        for index, (block, old) in enumerate(zip(result.blocks, source["blocks"])):
            assert (
                block.type == old["type"]
                and block.rect.__dict__ == old["rect"]
                and block.reading_zone_path == old["path"]
            )
            if block.content != old["text"]:
                changed.append(index)
        assert changed == [4]
        # A mid-Hangul lexical boundary without a connector remains unchanged.
        assert "가격 상승 세가" in result.text
        if target := os.environ.get("SAILING_PDF_KOREAN_CONNECTOR_EVIDENCE"):
            Path(target).write_text(
                json.dumps(
                    dict(
                        source_sha256=source["source"]["sha256"],
                        page=113,
                        text=result.text,
                        markdown=result.markdown,
                        words=words,
                        warnings=result.diagnostics.warnings,
                        work=page._memo["native_korean_connector_work"],
                        source_glyphs_preserved=len(glyphs),
                        source_character_slots_preserved=len(chars),
                        all_word_records_preserved=len(words),
                        changed_block_indices=changed,
                        blocks_preserved=len(result.blocks),
                        lexically_ambiguous_wrap_left_unmodified=True,
                        seconds=seconds,
                    ),
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )


def test_original_korean_native_analysis_repairs_the_same_connector():
    source = json.loads((ROOT / "docs/web-real-korean-list-before.json").read_text())
    path = cached("web-real-corpus", source["source"]["filename"])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["source"]["sha256"]
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(112)
        try:
            result = core.analyze_page(page, 113, document.settings)
            assert EXPECTED in result.markdown
            assert len(result.paragraphs) == len(source["blocks"])
            assert "native_korean_connector_joined" in result.warnings
            assert "가격 상승 세가" in result.markdown
        finally:
            page.close()
