# SPDX-License-Identifier: Apache-2.0
"""Word-initial ligatures in the unchanged official TEMPO PDF/PPTX pair."""

import hashlib
import json
import os
from pathlib import Path
import re
import unicodedata
import zipfile
from xml.etree import ElementTree as ET

import pytest
import sailing_pdf
from sailing_pdf import _native_mapping as mapping
from sailing_pdf.paper_columnfix import Glyph
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


def normalized(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def test_original_initial_ligature_matches_paired_slide():
    sources = {
        s["id"]: s
        for s in json.loads((ROOT / "docs/web-real-corpus.json").read_text())["sources"]
    }
    paths = {}
    for name in ("tempo-paired-pdf", "tempo-paired-pptx"):
        source = sources[name]
        path = cached("web-real-corpus", source["filename"])
        assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]
        paths[name] = path
    before = json.loads((ROOT / "docs/web-real-tempo-prose-before.json").read_text())
    ns = {
        "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
        "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    }
    with zipfile.ZipFile(paths["tempo-paired-pptx"]) as archive:
        slide = ET.fromstring(archive.read("ppt/slides/slide23.xml"))
    paragraphs = [
        "".join(node.text or "" for node in p.findall(".//a:t", ns))
        for shape in slide.findall(".//p:sp", ns)
        for p in shape.findall(".//a:p", ns)
    ]
    expected_cells = [
        "".join(node.text or "" for node in cell.findall(".//a:t", ns))
        for cell in slide.findall(".//a:tc", ns)
    ]
    with sailing_pdf.open(
        paths["tempo-paired-pdf"],
        settings=sailing_pdf.Settings(ocr="auto", ocr_languages="eng"),
    ) as document:
        page = document[22]
        result = page.extract()
        text = normalized(result.text)
        assert all(normalized(p) in text for p in paragraphs if p.strip())
        actual_cells = [
            cell for table in page.find_tables() for row in table.rows for cell in row
        ]
        assert len(actual_cells) == len(expected_cells) == 20
        assert list(map(normalized, actual_cells)) == list(
            map(normalized, expected_cells)
        )
        words = page.get_text("words")
        assert len(words) == len(before["words"])
        assert all(
            list(word[:4]) + list(word[5:]) == old[:4] + old[5:]
            for word, old in zip(words, before["words"])
        )
        glyphs, chars = page._memo["prepared"]
        assert len(glyphs) == len(before["glyphs"])
        assert len(chars) == len(before["raw_chars"])
        changes = []
        for glyph, old in zip(glyphs, before["glyphs"]):
            assert [
                glyph.index,
                glyph.x0,
                glyph.y0,
                glyph.x1,
                glyph.y1,
                glyph.upright,
            ] == [old[0], *old[2:]]
            if glyph.char != old[1]:
                changes.append((glyph.index, old[1], glyph.char))
        assert next(g.char for g in glyphs if g.index == 1639) == "ti"
        evidence = dict(
            page=23,
            source_sha256={name: sources[name]["sha256"] for name in paths},
            text=result.text,
            words=words,
            changes=changes,
            warnings=result.diagnostics.warnings,
            mapping_work=page._memo["native_mapping_work"],
            shape_paragraphs_matched=sum(bool(p.strip()) for p in paragraphs),
            table_cells_matched=len(expected_cells),
            word_geometry_order_metadata_preserved=len(words),
            glyph_geometry_indices_orientation_preserved=len(glyphs),
            source_character_array_length_preserved=len(chars),
        )
    if target := os.environ.get("SAILING_PDF_TEMPO_PROSE_EVIDENCE"):
        Path(target).write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")


@pytest.mark.parametrize("reason", ["different_font", "normal_width"])
def test_initial_candidate_requires_same_font_and_independent_width_failure(
    monkeypatch, reason
):
    source = json.loads((ROOT / "docs/web-real-tempo-prose-before.json").read_text())
    glyphs = [Glyph(*g) for g in source["glyphs"] if 1639 <= g[0] <= 1641]
    assert "".join(g.char for g in glyphs) == "Fme"
    carrier = 123
    monkeypatch.setattr(
        mapping, "_font_key", lambda *_args: carrier + (reason == "different_font")
    )

    def width(*_args):
        assert reason == "normal_width", "different font reached extra width probing"
        return False

    monkeypatch.setattr(mapping, "_width_mismatch", width)
    assert mapping._initial_candidates(None, glyphs, {("F", carrier)}) == []


def test_expired_mapping_does_not_probe_additional_initial_words(monkeypatch):
    from types import SimpleNamespace

    source = json.loads((ROOT / "docs/web-real-tempo-prose-before.json").read_text())
    prepared = ([Glyph(*g) for g in source["glyphs"]], source["raw_chars"])
    closed = []
    textpage = SimpleNamespace(raw=object(), close=lambda: closed.append(True))
    page = SimpleNamespace(pdf=object(), get_textpage=lambda: textpage)
    monkeypatch.setattr(mapping, "_width_mismatch", lambda *_args: True)
    monkeypatch.setattr(mapping, "_font_key", lambda *_args: 123)
    monkeypatch.setattr(mapping, "time", SimpleNamespace(monotonic=lambda: 2))

    def forbidden(*_args):
        raise AssertionError("expired mapping started optional initial-word probing")

    monkeypatch.setattr(mapping, "_initial_candidates", forbidden)
    memo = {"ocr_deadline": 1}
    result = mapping.repair(
        page, prepared, sailing_pdf.Settings(ocr="auto", ocr_languages="eng"), memo
    )
    assert result is prepared and closed == [True]
    assert memo["native_mapping_warnings"] == ("native_mapping_timeout",)
