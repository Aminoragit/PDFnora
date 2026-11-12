# SPDX-License-Identifier: Apache-2.0
"""Actual native glyph snapshots remain correct when prepared inputs are replaced."""

import hashlib
import json
from pathlib import Path

import pytest
import sailing_pdf
from sailing_pdf import extraction, paper_columnfix as core
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def prepared():
    path = cached("web-real-corpus/tempo-paired.pdf")
    before = json.loads((ROOT / "docs/web-real-tempo-prose-before.json").read_text(encoding="utf-8"))
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before["input_sha256"]
    # These source-array snapshots were captured before/after actual mapping
    # repair; they are inputs for cache semantics, not new recognition claims.
    glyphs = [core.Glyph(*row) for row in before["glyphs"]]
    raw = before["raw_chars"]
    return glyphs, raw


def _corrected(prepared):
    glyphs, raw = prepared
    after = json.loads((ROOT / "docs/web-real-tempo-prose-after.json").read_text(encoding="utf-8"))
    changes = {row[0]: row[-1] for row in after["changes"]}
    corrected = [core.Glyph(g.index, changes.get(g.index, g.char), g.x0, g.y0, g.x1, g.y1, g.upright)
                 for g in glyphs]
    chars = list(raw)
    for index, char in changes.items():
        chars[index] = char
    assert corrected != glyphs and "ti" in changes.values()
    return corrected, chars


def test_native_line_memo_rebuilds_after_actual_mapping_replacement(prepared):
    assert core._native is not None, "selected native path must execute"
    settings = sailing_pdf.Settings(ocr="off")
    old_glyphs, old_raw = prepared
    glyphs, raw = _corrected(prepared)
    memo = {}
    old = core._get_lines(old_glyphs, old_raw, settings, memo=memo)
    expected = core._get_lines(glyphs, raw, settings)
    result = core._get_lines(glyphs, raw, settings, memo=memo)
    assert [line.text for line in expected] != [line.text for line in old]
    assert result == expected
    assert core._get_lines(glyphs, raw, settings, memo=memo) == result


def test_python_line_memo_rebuilds_for_nonadjacent_raw_character_change(prepared, monkeypatch):
    glyphs, raw = prepared
    monkeypatch.setattr(core, "_native", None)
    settings = sailing_pdf.Settings(ocr="off")
    rows = core._text_rows(glyphs)
    pair = next(
        (a, b) for row in rows for a, b in zip(row, row[1:])
        if 1 < b.index - a.index <= 6 and " " in raw[a.index + 1:b.index]
        and b.x0 - a.x1 < max(2.8, core.median([a.x1-a.x0, b.x1-b.x0]) * .85)
        and b.char.isalnum() and a.char.isalnum()
    )
    selected = list(pair)
    memo = {}
    old = core._get_lines(selected, raw, settings, memo=memo)
    changed = list(raw)
    changed[pair[0].index + 1:pair[1].index] = [""] * (pair[1].index - pair[0].index - 1)
    expected = core._get_lines(selected, changed, settings)
    assert [line.text for line in old] != [line.text for line in expected]
    assert core._get_lines(selected, changed, settings, memo=memo) == expected


def test_upright_line_cache_follows_prepared_replacement(prepared):
    settings = sailing_pdf.Settings(ocr="off")
    memo = {}
    old = extraction.upright_lines(prepared, settings, memo)
    assert extraction.upright_lines(prepared, settings, memo) is old
    revised = _corrected(prepared)
    result = extraction.upright_lines(revised, settings, memo)
    expected = extraction.upright_lines(revised, settings, {})
    assert [line.text for line in old[2]] != [line.text for line in expected[2]]
    assert result[2] == expected[2]
    assert extraction.upright_lines(revised, settings, memo) is result


def test_shared_actual_page_rows_keep_line_objects_and_full_public_output(monkeypatch):
    reference = json.loads((ROOT / "docs/web-real-korean-connectors-after.json").read_text(encoding="utf-8"))
    source = json.loads((ROOT / "docs/web-real-korean-list-before.json").read_text(encoding="utf-8"))["source"]
    path = cached("web-real-corpus", source["filename"])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == reference["source_sha256"]
    lines, calls = core._get_lines, []

    def counted(*args, **kwargs):
        result = lines(*args, **kwargs)
        calls.append([id(line) for line in result])
        return result

    monkeypatch.setattr(core, "_get_lines", counted)
    monkeypatch.setattr(extraction, "_get_lines", counted)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[112]
        result = page.extract()
        assert result.text == reference["text"] and result.markdown == reference["markdown"]
        assert [list(word) for word in page.get_text("words")] == reference["words"]
    assert len(calls) >= 2 and calls[0] == calls[1]


def test_line_memo_does_not_retain_replaced_glyph_coordinates(prepared):
    glyphs, raw = prepared
    settings = sailing_pdf.Settings(ocr="off")
    memo = {}
    before = core._get_lines(glyphs, raw, settings, memo=memo)
    # Source-coordinate fault injection on actual glyphs, not PDF accuracy data.
    moved = [core.Glyph(g.index, g.char, g.x0+17, g.y0+5, g.x1+17, g.y1+5, g.upright)
             for g in glyphs]
    result = core._get_lines(moved, raw, settings, memo=memo)
    assert [line.text for line in result] == [line.text for line in before]
    assert all(b.bbox == core.Box(a.bbox.x0+17, a.bbox.y0+5, a.bbox.x1+17, a.bbox.y1+5)
               for a, b in zip(before, result))


def test_visibility_prepared_replacement_drops_dependent_cache_references(prepared, monkeypatch):
    from sailing_pdf import _native_visibility

    settings = sailing_pdf.Settings(ocr="off")
    memo = {"prepared": prepared}
    extraction.upright_lines(prepared, settings, memo)
    keys = ("lines", "lines_prepared", "native_geometry", "tables", "extracted_tables", "words")
    for key in keys[2:]:
        memo[key] = object()
    revised = (prepared[0][1:], list(prepared[1]))
    monkeypatch.setattr(_native_visibility, "filter_glyphs", lambda *_args: revised)
    with sailing_pdf.open(cached("web-real-corpus/tempo-paired.pdf"), settings=settings) as document:
        page = document._load(22)
        try:
            assert extraction.page_glyphs(page, settings, memo) is revised
        finally:
            page.close()
    assert all(key not in memo for key in keys)
    assert memo["prepared"] is revised
