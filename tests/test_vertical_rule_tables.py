# SPDX-License-Identifier: Apache-2.0
"""Repeated physical dividers on original Japanese comparison material."""

from __future__ import annotations

from pathlib import Path
import json

import pytest

from sailing_pdf.paper_columnfix import Glyph
from sailing_pdf._vertical_rule_tables import cell_groups
from sailing_pdf.tables import TooComplex, cell_rows

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def original():
    source = json.loads((ROOT / "docs/web-cjk-ruby-before.json").read_text(encoding="utf-8"))
    vectors = json.loads(
        (ROOT / "docs/web-cjk-open-columns-edges.json").read_text(encoding="utf-8")
    )
    assert source["input_sha256"] == vectors["input_sha256"]
    return [Glyph(*v) for v in source["geometry"]], source["raw_chars"], vectors["vertical"]


def test_original_paired_segments_recover_six_rows_and_three_physical_columns(original):
    glyphs, raw, vertical = original
    budget = [4000000]
    groups = cell_groups(vertical, glyphs, raw, set(), (595.32, 841.92), budget)
    assert len(groups) == 1 and len(groups[0]) == 18
    rows, used = cell_rows(groups[0], glyphs, raw, set(), budget)
    assert len(rows) == 6 and all(len(row) == 3 for row in rows)
    assert rows[1] == ["ア列 母（かあ）さん\nまあ", "kāsan\nmā", "kaasan\nmaa"]
    assert rows[4][1] == "ē\nnēsan\nyajirobē\n〈tēen〉\n〈tokēdai〉\n〈Hēsē〉"
    assert len(used) == 318 and budget[0] > 0
    assert cell_groups(vertical, glyphs, raw, used, (595.32, 841.92), [4000000]) == []


@pytest.mark.parametrize(
    "defect",
    [
        "one_divider",
        "few_bands",
        "unmatched_ends",
        "numeric_only",
        "missing_column",
        "crossing_text",
        "already_owned",
    ],
)
def test_incomplete_or_chart_like_band_is_not_a_table(original, defect):
    glyphs, raw, vertical = original
    taken = set()
    if defect == "one_divider":
        vertical = vertical[:6]
    elif defect == "few_bands":
        vertical = vertical[:3] + vertical[6:9]
    elif defect == "unmatched_ends":
        vertical = [
            (x, top + (5 if x > 350 else 0), bottom + (5 if x > 350 else 0))
            for x, top, bottom in vertical
        ]
    elif defect == "numeric_only":
        raw = list(raw)
        for g in glyphs:
            raw[g.index] = "1"
        glyphs = [Glyph(g.index, "1", g.x0, g.y0, g.x1, g.y1, g.upright) for g in glyphs]
    elif defect == "missing_column":
        glyphs = [g for g in glyphs if not (g.x0 > 397 and 446 < g.cy < 482)]
    elif defect == "crossing_text":
        target = next(g for g in glyphs if 307 < g.x0 < 309 and 450 < g.y0 < 451)
        glyphs = [
            Glyph(g.index, g.char, 288, g.y0, 294, g.y1, g.upright) if g is target else g
            for g in glyphs
        ]
    elif defect == "already_owned":
        taken = {g.index for g in glyphs}
    assert cell_groups(vertical, glyphs, raw, taken, (595.32, 841.92), [4000000]) == []


def test_paired_segments_share_the_table_work_budget(original):
    glyphs, raw, vertical = original
    with pytest.raises(TooComplex):
        cell_groups(vertical, glyphs, raw, set(), (595.32, 841.92), [0])


def test_unmatched_physical_rules_do_not_sort_or_visit_glyphs(original):
    _, raw, vertical = original
    vertical = [
        (x, top + (5 if x > 350 else 0), bottom + (5 if x > 350 else 0))
        for x, top, bottom in vertical
    ]

    class NoGlyphIteration:
        def __len__(self):
            return 1000

        def __iter__(self):
            pytest.fail("unmatched rules visited glyphs")

    assert cell_groups(vertical, NoGlyphIteration(), raw, set(), (595.32, 841.92), [4000000]) == []


@pytest.mark.parametrize("first", ["tables", "words"])
def test_original_public_matrix_matches_independent_cells_and_keeps_every_word(monkeypatch, first):
    import hashlib
    from collections import Counter
    import sailing_pdf
    from sailing_pdf import Settings, _ocr, _process

    manifest = json.loads((ROOT / "docs/web-real-cjk-corpus.json").read_text(encoding="utf-8"))
    source = next(s for s in manifest["sources"] if s["id"] == "jp-romanization")
    path = ROOT / ".venv/web-real-corpus" / source["filename"]
    if not path.is_file():
        pytest.skip("Published original is not cached")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]
    baseline = json.loads((ROOT / "docs/web-cjk-ruby-final.json").read_text(encoding="utf-8"))
    expected = json.loads(
        (ROOT / "docs/web-cjk-open-columns-reference.json").read_text(encoding="utf-8")
    )["rows"]
    monkeypatch.setattr(
        _process, "run_bounded", lambda *_a, **_k: pytest.fail("native table started OCR")
    )
    monkeypatch.setattr(_ocr, "run_bounded", _process.run_bounded)
    with sailing_pdf.open(path, settings=Settings(ocr="off")) as document:
        page = document[2]
        if first == "tables":
            assert len(page.find_tables()) == 1
        else:
            assert page.get_text("words")
        result = page.extract()
        tables = page.find_tables()
        words = page.get_text("words")
        assert len(tables) == 1 and [list(row) for row in tables[0].rows] == expected
        assert len(tables[0].cells) == 18
        assert "native_vertical_rule_table" in result.diagnostics.warnings
        assert Counter(tuple(w[:5]) for w in words) == Counter(
            tuple(w[:5]) for w in baseline["words"]
        )
        payload = "".join(
            b.content
            if b.type == "text"
            else "".join(c for row in b.rows for c in row)
            if b.type == "table"
            else ""
            for b in result.blocks
        )
        assert "".join(payload.split()) == "".join("".join(w[4] for w in words).split())
        assert any(b.type == "text" and b.content.endswith(" はつ") for b in result.blocks)
