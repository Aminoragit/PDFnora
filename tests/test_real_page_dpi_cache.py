# SPDX-License-Identifier: Apache-2.0
"""DPI changes reuse actual page analysis and retain source-point coordinates."""

from dataclasses import asdict
import hashlib
import json
import math
import os
from pathlib import Path

import pytest
import sailing_pdf
from sailing_pdf import document as facade, _ocr, _process
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


def test_original_native_page_analyzed_once_across_dpi_and_formats(monkeypatch):
    before = json.loads(
        (ROOT / "docs/web-real-korean-connectors-after.json").read_text()
    )
    source = json.loads((ROOT / "docs/web-real-korean-list-before.json").read_text())
    path = cached("web-real-corpus", source["source"]["filename"])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before["source_sha256"]
    analyze = facade.extract_page
    analyses = []
    loads = []

    def counted(*args, **kwargs):
        analyses.append(args[2] if len(args) > 2 else kwargs.get("dpi", 96))
        return analyze(*args, **kwargs)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("native DPI cache started OCR")

    monkeypatch.setattr(facade, "extract_page", counted)
    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    monkeypatch.setattr(_process, "run_bounded", forbidden)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        original = document._load

        def load(index, text_only=False):
            loads.append((index, text_only))
            return original(index, text_only)

        monkeypatch.setattr(document, "_load", load)
        page = document[112]
        large = page.extract(dpi=144)
        assert large.text == before["text"] and large.markdown == before["markdown"]
        text = page.get_text()
        words = page.get_text("words")
        standard = page.extract(dpi=96)
        assert text == large.text and standard.markdown == large.markdown
        assert page.get_text("dict") == standard.to_dict()
        assert page.get_text("markdown") == large.markdown
        assert [list(w) for w in words] == before["words"]
        assert page.rect.x1 == large.width and page.rect.y1 == large.height
        assert page.rotation == large.rotation
        assert page.extract(dpi=144) is large
        assert len(analyses) == 1 and loads == [(112, False)]
        for result, dpi in ((large, 144), (standard, 96)):
            assert (result.width_px, result.height_px) == (
                math.ceil(result.width * dpi / 72),
                math.ceil(result.height * dpi / 72),
            )
            for block in result.blocks:
                left, top, right, bottom = (
                    round(v * dpi / 72)
                    for v in (
                        block.rect.x0,
                        block.rect.y0,
                        block.rect.x1,
                        block.rect.y1,
                    )
                )
                assert asdict(block.bbox) == dict(
                    x=left, y=top, w=right - left, h=bottom - top
                )
        for a, b in zip(large.blocks, standard.blocks):
            values = asdict(a)
            other = asdict(b)
            values.pop("bbox")
            other.pop("bbox")
            assert values == other
        assert standard.diagnostics == large.diagnostics
        if target := os.environ.get("SAILING_PDF_DPI_CACHE_EVIDENCE"):
            Path(target).write_text(
                json.dumps(
                    dict(
                        source_sha256=before["source_sha256"],
                        page=113,
                        analysis_calls=len(analyses),
                        document_loads=loads,
                        requested_dpi=[144, 96],
                        blocks_preserved=len(large.blocks),
                        full_word_records_preserved=len(words),
                        pixel_coordinates_match_source_points=True,
                        text_markdown_diagnostics_and_source_block_fields_preserved=True,
                    ),
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )


def test_cached_result_does_not_accept_a_float_dpi_alias(monkeypatch):
    source = json.loads((ROOT / "docs/web-real-korean-list-before.json").read_text())
    with sailing_pdf.open(
        cached("web-real-corpus", source["source"]["filename"]),
        settings=sailing_pdf.Settings(ocr="off"),
    ) as document:
        page = document[112]
        page.extract()

        def forbidden(*_args, **_kwargs):
            raise AssertionError("invalid cached DPI loaded a PDF page")

        monkeypatch.setattr(document, "_load", forbidden)
        with pytest.raises(ValueError, match="invalid_dpi"):
            page.extract(dpi=96.0)
        cold = document[112]
        for value in (True, 35):
            with pytest.raises(ValueError, match="invalid_dpi"):
                cold.extract(dpi=value)
    with pytest.raises(ValueError, match="document_closed"):
        page.extract(dpi=96.0)


def test_original_table_cells_and_source_points_survive_dpi_reuse(monkeypatch):
    source = json.loads((ROOT / "docs/web-real-tempo-prose-before.json").read_text())
    path = cached("web-real-corpus/tempo-paired.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["input_sha256"]
    analyses = []
    original = facade.extract_page

    def counted(*args, **kwargs):
        analyses.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(facade, "extract_page", counted)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[22]
        tables = page.find_tables()
        assert len(tables) == 1
        low = page.extract(dpi=72)
        high = page.extract(dpi=300)
        assert low.text == high.text == source["text"]
        assert low.markdown == high.markdown == source["markdown"]
        a = next(b for b in low.blocks if b.type == "table")
        b = next(b for b in high.blocks if b.type == "table")
        assert a.rows is b.rows and a.cells is b.cells
        assert a.cells == tables[0].cells and a.rect == b.rect
        assert (high.width_px, high.height_px) == (
            math.ceil(high.width * 300 / 72),
            math.ceil(high.height * 300 / 72),
        )
        assert page.find_tables() == tables and len(analyses) == 1


def test_original_hybrid_page_reuses_actual_ocr_snapshot_across_dpi(monkeypatch):
    from contextlib import closing
    import io
    from PIL import Image
    from sailing_pdf import _ocr_runtime

    source = json.loads((ROOT / "docs/web-real-light-text-symbol-final.json").read_text(encoding="utf-8"))
    path = cached("web-real-corpus/tempo-paired.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["input_sha256"]
    analyses = []
    models = []
    original = facade.extract_page

    def counted(*args, **kwargs):
        analyses.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(facade, "extract_page", counted)
    monkeypatch.setattr(_ocr_runtime, "command", lambda *_args: ["unused-ocr"])

    def recognize(_command, payload, **_kwargs):
        tiff = payload.startswith((b"II*\0", b"MM\0*"))
        models.append(tiff)
        assert len(models) <= 3, "DPI cache restarted OCR"
        row = source["calls"][len(models) - 1]
        with closing(Image.open(io.BytesIO(payload))) as frames:
            hashes = []
            for i in range(frames.n_frames):
                frames.seek(i)
                hashes.append(hashlib.sha256(frames.tobytes()).hexdigest())
        assert hashes == row["pixel_sha256"]
        return 0, row["tsv"].encode()

    monkeypatch.setattr(_ocr, "run_bounded", recognize)
    with sailing_pdf.open(
        path,
        settings=sailing_pdf.Settings(ocr="auto", ocr_languages="eng", ocr_timeout=10),
    ) as document:
        page = document[1]
        first = page.extract(dpi=144)
        second = page.extract(dpi=96)
        assert first.text == second.text == source["text"]
        assert first.markdown == second.markdown
        assert list(first.diagnostics.warnings) == source["warnings"]
        assert first.diagnostics == second.diagnostics
        assert [list(w) for w in page.get_text("words")] == source["words"]
        assert models == [False, True, True] and len(analyses) == 1
