# SPDX-License-Identifier: Apache-2.0
"""Published masked JPEGs must retain their independent soft-mask alpha."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

from PIL import Image, ImageChops, ImageStat
from pypdf import PdfReader
import pytest

import sailing_pdf
from sailing_pdf import extraction, paper_columnfix as core
from test_web_real import real_pdf

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("image_index,key", [(0, "/Image4"), (5, "/Image11")])
def test_original_jpeg_mask_matches_independent_alpha(tmp_path, monkeypatch, image_index, key):
    path = real_pdf("cern-poster")
    monkeypatch.setattr(logging.getLogger("pypdf"), "level", logging.ERROR)
    source = PdfReader(path).pages[0]["/Resources"]["/XObject"][key]
    mask = source["/SMask"]
    expected_alpha = mask.get_data()
    references = json.loads((ROOT / "docs/web-real-jpeg-mask-reference.json").read_text())
    reference = next(r for r in references if r["source"] == "cern-poster" and r["key"] == key)
    assert hashlib.sha256(expected_alpha).hexdigest() == reference["mask_sha256"]
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(0)
        assets = extraction._Assets(tmp_path, document.settings)
        try:
            obj, parent = next(
                pair
                for index, pair in enumerate(
                    core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,))
                )
                if index == image_index
            )
            assert not core.pdfium_raw.FPDFPageObj_HasTransparency(obj.raw)
            assert extraction._embedded_jpeg(obj) is not None
            monkeypatch.setattr(extraction, "page_objects", lambda *_: iter([(obj, parent)]))
            matrix = obj.get_matrix()
            warnings = []
            blocks = extraction._image_blocks(page, 1, 96, (3179, 4494), assets, warnings)
            assets.finish()
            assert not warnings and len(blocks) == 1
            assert obj.get_matrix() == matrix
            assert blocks[0].image_path.endswith(".png")
            with Image.open(tmp_path / blocks[0].image_path) as image:
                with image.getchannel("A") as alpha:
                    with Image.frombytes(
                        "L", (mask["/Width"], mask["/Height"]), expected_alpha
                    ) as original:
                        with original.resize(image.size, Image.Resampling.BILINEAR) as expected:
                            with ImageChops.difference(alpha, expected) as delta:
                                assert ImageStat.Stat(delta).mean[0] < 1.5
                    assert alpha.getextrema()[0] == 0
                    assert alpha.getextrema()[1] <= reference["mask_range"][1]
        finally:
            assets.finish(raise_errors=False)
            page.close()


def test_oversized_real_jpeg_rejects_before_decode_and_stream_copy(tmp_path, monkeypatch):
    with sailing_pdf.open(
        real_pdf("cern-poster"), settings=sailing_pdf.Settings(ocr="off", max_image_pixels=100)
    ) as document:
        page = document._load(0)
        assets = extraction._Assets(tmp_path, document.settings)
        try:
            obj, parent = next(core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,)))
            monkeypatch.setattr(extraction, "page_objects", lambda *_: iter([(obj, parent)]))
            monkeypatch.setattr(
                obj, "get_bitmap", lambda *_a, **_k: pytest.fail("over-budget JPEG decoded")
            )
            monkeypatch.setattr(
                obj, "get_data", lambda *_a, **_k: pytest.fail("over-budget JPEG copied")
            )
            warnings = []
            assert extraction._image_blocks(page, 1, 96, (3179, 4494), assets, warnings) == []
            assert warnings == ["image_skipped_pixel_limit"]
            assert assets.pixels == 0 and not list(tmp_path.iterdir())
        finally:
            assets.finish(raise_errors=False)
            page.close()


def test_original_opaque_jpeg_remains_byte_exact(tmp_path, monkeypatch):
    with sailing_pdf.open(
        real_pdf("cern-poster"), settings=sailing_pdf.Settings(ocr="off")
    ) as document:
        page = document._load(0)
        assets = extraction._Assets(tmp_path, document.settings)
        try:
            obj, parent = next(
                pair
                for index, pair in enumerate(
                    core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,))
                )
                if index == 1
            )
            encoded = extraction._embedded_jpeg(obj)
            assert encoded is not None
            monkeypatch.setattr(extraction, "page_objects", lambda *_: iter([(obj, parent)]))
            warnings = []
            blocks = extraction._image_blocks(page, 1, 96, (3179, 4494), assets, warnings)
            assets.finish()
            assert not warnings and len(blocks) == 1
            assert blocks[0].image_path.endswith(".jpg")
            assert (tmp_path / blocks[0].image_path).read_bytes() == encoded
        finally:
            assets.finish(raise_errors=False)
            page.close()


def test_total_pixel_limit_rejects_real_jpeg_before_decode(tmp_path, monkeypatch):
    settings = sailing_pdf.Settings(ocr="off", max_total_pixels=1)
    with sailing_pdf.open(real_pdf("cern-poster"), settings=settings) as document:
        page = document._load(0)
        assets = extraction._Assets(tmp_path, settings)
        try:
            obj, parent = next(core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,)))
            monkeypatch.setattr(extraction, "page_objects", lambda *_: iter([(obj, parent)]))
            monkeypatch.setattr(
                obj,
                "get_bitmap",
                lambda *_a, **_k: pytest.fail("total budget exceeded before decode"),
            )
            monkeypatch.setattr(
                obj,
                "get_data",
                lambda *_a, **_k: pytest.fail("total budget exceeded before stream copy"),
            )
            with pytest.raises(ValueError, match="total_pixel_limit_exceeded"):
                extraction._image_blocks(page, 1, 96, (3179, 4494), assets, [])
            assert assets.pixels == 0 and not list(tmp_path.iterdir())
        finally:
            assets.finish(raise_errors=False)
            page.close()
