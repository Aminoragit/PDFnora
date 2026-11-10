# SPDX-License-Identifier: Apache-2.0
"""One published vertical original and focused native geometry/resource checks."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import sailing_pdf
from sailing_pdf import Settings
from sailing_pdf.paper_columnfix import Glyph, _analyze
from sailing_pdf._native_cjk_vertical import paragraphs

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def original_geometry():
    record = json.loads((ROOT / "docs/web-cjk-vertical-geometry.json").read_text(encoding="utf-8"))
    return [Glyph(*v) for v in record["geometry"]], record["raw_chars"]


def test_published_vertical_bands_restore_columns_and_wrapped_role_without_character_changes(
    original_geometry,
):
    glyphs, _ = original_geometry
    work = {}
    blocks = paragraphs(glyphs, _work=work)
    assert blocks is not None
    text = "".join(p.text for p in blocks)
    assert "朕は、日本国民の総意に基いて、新日本建設の礎が" in text
    assert "内閣総理大臣兼外務大臣吉田茂" in text
    assert any(p.text == "吉田茂" for p in blocks)
    anchors = [
        "一日本国憲法",
        "朕は、日本国民",
        "御名御璽",
        "昭和二十一年",
        "内閣総理大臣",
        "大蔵大臣",
        "日本国民は、正当に",
        "われらは、平和を維持し",
        "第一章天皇",
        "第一条",
        "第二条",
        "第三条",
    ]
    positions = [text.index(anchor) for anchor in anchors]
    assert positions == sorted(positions)
    assert Counter(text) == Counter("".join(g.char for g in glyphs))
    assigned = [g for p in blocks for line in p.lines for group in line._groups for g in group]
    assert Counter(g.index for g in assigned) == Counter(g.index for g in glyphs)
    assert {g.index: (g.x0, g.y0, g.x1, g.y1) for g in assigned} == {
        g.index: (g.x0, g.y0, g.x1, g.y1) for g in glyphs
    }
    assert work["spent"] <= work["limit"] and not work["limited"]


def test_published_vertical_body_keeps_short_horizontal_running_header():
    record = json.loads((ROOT / "docs/web-cjk-vertical-page3.json").read_text(encoding="utf-8"))
    glyphs = [Glyph(*v) for v in record["geometry"]]
    blocks = paragraphs(glyphs)
    assert blocks is not None and blocks[0].text == "2日本国憲法"
    text = "".join(block.text for block in blocks)
    anchors = [
        "内閣の助言と承認を必要とし",
        "第四条",
        "第五条",
        "第六条",
        "第七条",
        "第八条",
        "第二章戦争の放棄",
        "第九条",
        "第三章国民の権利及び義務",
    ]
    positions = [text.index(anchor) for anchor in anchors]
    assert positions == sorted(positions)
    assert Counter(text) == Counter("".join(g.char for g in glyphs))


@pytest.mark.parametrize("limit", [0, 5000])
def test_vertical_budget_returns_no_partial_layout(original_geometry, limit):
    glyphs, _ = original_geometry
    work = {}
    assert paragraphs(glyphs, limit=limit, _work=work) is None
    assert work["limited"] and work["spent"] <= limit


@pytest.mark.parametrize("defect", ["sideways", "nonfinite"])
def test_vertical_solver_rejects_sideways_or_invalid_geometry(original_geometry, defect):
    glyphs, _ = original_geometry
    revised = [
        Glyph(
            g.index,
            g.char,
            float("nan") if defect == "nonfinite" and i == 10 else g.x0,
            g.y0,
            g.x1,
            g.y1,
            False if defect == "sideways" else g.upright,
        )
        for i, g in enumerate(glyphs)
    ]
    assert paragraphs(revised) is None


@pytest.mark.parametrize("excluded", ["all", "title"])
def test_vertical_exclusions_do_not_reintroduce_raw_fallback_text(original_geometry, excluded):
    glyphs, chars = original_geometry
    indices = {g.index for g in glyphs if excluded == "all" or g.x0 > 255 and g.y0 > 35}
    page = SimpleNamespace(
        get_rotation=lambda: 0,
        get_textpage=lambda: pytest.fail("raw text would leak excluded glyphs"),
    )
    result = _analyze(
        page,
        2,
        Settings(ocr="off"),
        prepared=(glyphs, chars),
        excluded_glyphs=indices,
        _normalized=True,
    )
    assert Counter("".join(result.markdown.split())) == Counter(
        "".join(g.char for g in glyphs if g.index not in indices)
    )


def source(identifier):
    manifest = json.loads((ROOT / "docs/web-real-cjk-corpus.json").read_text(encoding="utf-8"))
    item = next(s for s in manifest["sources"] if s["id"] == identifier)
    path = ROOT / ".venv/web-real-corpus" / item["filename"]
    if not path.is_file():
        pytest.skip("Published CJK original is not cached")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]
    return path


def test_published_vertical_public_words_and_native_analysis_preserve_one_geometry(monkeypatch):
    from sailing_pdf import _ocr, _process
    from sailing_pdf.paper_columnfix import analyze_page

    monkeypatch.setattr(
        _process, "run_bounded", lambda *_a, **_k: pytest.fail("native vertical page started OCR")
    )
    monkeypatch.setattr(_ocr, "run_bounded", _process.run_bounded)
    with sailing_pdf.open(
        source("jp-constitution-vertical"), settings=Settings(ocr_refine=False)
    ) as document:
        page = document[1]
        result = page.extract()
        words = page.get_text("words")
        assert result.diagnostics.kind == "native_vertical_cjk"
        assert "text_direction_not_supported" not in result.diagnostics.warnings
        assert "".join(result.text.split()) == "".join("".join(word[4] for word in words).split())
        glyphs, _ = page._memo["prepared"]
        assert Counter("".join(result.text.split())) == Counter("".join(g.char for g in glyphs))
        native = document._load(1)
        try:
            assert analyze_page(native, 2, document.settings).markdown == result.text
        finally:
            native.close()


def test_published_horizontal_japanese_does_not_enter_vertical_solver(monkeypatch):
    from sailing_pdf import _native_cjk_vertical

    monkeypatch.setattr(
        _native_cjk_vertical,
        "paragraphs",
        lambda *_a, **_k: pytest.fail("horizontal text entered vertical layout"),
    )
    with sailing_pdf.open(source("jp-senate-bill"), settings=Settings(ocr="off")) as document:
        result = document[0].extract()
        assert result.diagnostics.kind != "native_vertical_cjk"
        assert "政党助成法を廃止する法律案" in "".join(result.text.split())
