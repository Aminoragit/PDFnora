# SPDX-License-Identifier: Apache-2.0
"""Bounded image export on unchanged published PDFs and native metadata faults."""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image
import pytest

import sailing_pdf
from sailing_pdf import extraction, paper_columnfix as core
from test_web_real import real_pdf

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("page_number", [1, 19])
def test_published_slide_image_metadata_and_export_are_preserved(tmp_path, page_number):
    before = json.loads((ROOT / "docs/web-real-image-walk-before.json").read_text())
    expected = next(r["objects"] for r in before["reports"] if r["page"] == page_number)
    with sailing_pdf.open(
        real_pdf("tempo-paired-pdf"), settings=sailing_pdf.Settings(ocr="off")
    ) as doc:
        page = doc._load(page_number - 1)
        assets = extraction._Assets(tmp_path, doc.settings)
        try:
            objects = list(core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,)))
            actual = [
                dict(
                    bounds=o.get_bounds(),
                    parent=parent,
                    pixels=o.get_px_size(),
                    filters=o.get_filters(skip_simple=True),
                    level=o.level,
                )
                for o, parent in objects
            ]
            assert json.loads(json.dumps(actual)) == expected
            warnings = []
            blocks = extraction._image_blocks(page, page_number, 96, (1056, 816), assets, warnings)
            assets.finish()
            assert not warnings and len(blocks) == len(expected)
            for block, (obj, _) in zip(blocks, objects):
                path = tmp_path / block.image_path
                if block.image_path.endswith(".jpg"):
                    assert path.read_bytes() == extraction._embedded_jpeg(obj)
                else:
                    with Image.open(path) as image:
                        assert image.format == "PNG" and min(image.size) > 0
        finally:
            assets.finish(raise_errors=False)
            page.close()


def test_published_nasa_image_metadata_is_preserved():
    expected = json.loads((ROOT / "docs/web-real-image-walk-nested-before.json").read_text())[
        "objects"
    ]
    with sailing_pdf.open(real_pdf("nasa-geos"), settings=sailing_pdf.Settings(ocr="off")) as doc:
        page = doc._load(7)
        try:
            actual = [
                dict(
                    bounds=o.get_bounds(),
                    parent=parent,
                    pixels=o.get_px_size(),
                    filters=o.get_filters(skip_simple=True),
                    level=o.level,
                )
                for o, parent in core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,))
            ]
            assert json.loads(json.dumps(actual)) == expected
        finally:
            page.close()


@pytest.mark.parametrize(
    "defect", ["top_count", "negative_count", "shared", "cycle", "matrix", "null"]
)
def test_published_form_image_export_faults_are_bounded(tmp_path, monkeypatch, defect):
    raw = core.pdfium_raw
    with sailing_pdf.open(
        real_pdf("irs-1040-2025"), settings=sailing_pdf.Settings(ocr="off")
    ) as doc:
        page = doc._load(0)
        assets = extraction._Assets(tmp_path, doc.settings)
        try:
            forms = [
                o
                for i in range(raw.FPDFPage_CountObjects(page.raw))
                if (o := raw.FPDFPage_GetObject(page.raw, i))
                and raw.FPDFPageObj_GetType(o) == raw.FPDF_PAGEOBJ_FORM
            ]
            assert forms
            calls = dict(page=0, child=0)
            count = (
                core.MAX_EXPORT_OBJECTS + 1
                if defect == "top_count"
                else -1
                if defect == "negative_count"
                else 2
                if defect == "shared"
                else 1
            )
            monkeypatch.setattr(raw, "FPDFPage_CountObjects", lambda *_: count)

            def get_page(*_):
                calls["page"] += 1
                assert defect not in ("top_count", "negative_count"), (
                    "count was not reserved before fetch"
                )
                return None if defect == "null" else forms[0]

            def get_child(*_):
                calls["child"] += 1
                assert calls["child"] < core.MAX_EXPORT_DEPTH
                return forms[0]

            monkeypatch.setattr(raw, "FPDFPage_GetObject", get_page)
            monkeypatch.setattr(raw, "FPDFFormObj_GetObject", get_child)
            if defect == "shared":
                monkeypatch.setattr(core, "MAX_EXPORT_OBJECTS", 3)
                counts = iter([1, 0, 1])
                monkeypatch.setattr(raw, "FPDFFormObj_CountObjects", lambda *_: next(counts))
            else:
                monkeypatch.setattr(raw, "FPDFFormObj_CountObjects", lambda *_: 1)
            if defect == "matrix":

                def invalid_matrix(_obj, matrix):
                    matrix.a = float("nan")
                    return True

                monkeypatch.setattr(raw, "FPDFPageObj_GetMatrix", invalid_matrix)
            warnings = []
            blocks = extraction._image_blocks(page, 1, 96, (816, 1056), assets, warnings)
            assert blocks == []
            expected = (
                "image_object_limit_exceeded"
                if defect in ("top_count", "shared", "cycle")
                else "image_extraction_failed"
            )
            assert warnings == [expected]
            if defect in ("top_count", "negative_count"):
                assert calls == dict(page=0, child=0)
            elif defect == "shared":
                assert calls == dict(page=2, child=1)
            elif defect in ("matrix", "null"):
                assert calls["child"] == 0
            assert not list(tmp_path.iterdir())
        finally:
            assets.finish(raise_errors=False)
            page.close()


def test_image_traversal_limit_keeps_original_text_and_public_warning(tmp_path, monkeypatch):
    def limited(*_args, **_kwargs):
        raise core._ObjectTraversalLimit
        yield

    monkeypatch.setattr(extraction, "page_objects", limited)
    with sailing_pdf.open(
        real_pdf("tempo-paired-pdf"), settings=sailing_pdf.Settings(ocr="off")
    ) as doc:
        assets = extraction._Assets(tmp_path, doc.settings)
        try:
            result = extraction.extract_page(
                doc, 18, assets=assets, extract_images=True, tables=False
            )
            assert result.text.strip()
            assert "image_object_limit_exceeded" in result.diagnostics.warnings
            assert not any(b.type == "image" for b in result.blocks)
        finally:
            assets.finish(raise_errors=False)
