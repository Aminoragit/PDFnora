# SPDX-License-Identifier: Apache-2.0
"""A real rotated JPEG must export in its visible direction."""

from __future__ import annotations

import io

from PIL import Image, ImageChops, ImageStat
import pytest

import sailing_pdf
from sailing_pdf import extraction, paper_columnfix as core
from test_web_real import real_pdf


def test_original_rotated_jpeg_exports_in_independently_rotated_direction(tmp_path, monkeypatch):
    with sailing_pdf.open(real_pdf("cern-poster"), settings=sailing_pdf.Settings(ocr="off")) as doc:
        page = doc._load(0)
        assets = extraction._Assets(tmp_path, doc.settings)
        try:
            obj, parent = next(
                pair
                for index, pair in enumerate(
                    core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,))
                )
                if index == 8
            )
            matrix = obj.get_matrix()
            a, b, c, d, _, _ = matrix.get()
            assert a == d == 0 and b < 0 < c and parent is None
            original_jpeg = extraction._embedded_jpeg(obj)
            assert original_jpeg is not None
            monkeypatch.setattr(extraction, "page_objects", lambda *_: iter([(obj, parent)]))
            monkeypatch.setattr(
                obj,
                "get_data",
                lambda *_a, **_k: pytest.fail(
                    "rotated JPEG stream copied instead of rendered output"
                ),
            )
            warnings = []
            blocks = extraction._image_blocks(page, 1, 96, (3179, 4494), assets, warnings)
            assets.finish()
            assert len(blocks) == 1 and not warnings
            assert obj.get_matrix() == matrix
            assert blocks[0].image_path.endswith(".png")
            with Image.open(io.BytesIO(original_jpeg)) as encoded, encoded.convert("RGB") as source:
                with (
                    Image.open(tmp_path / blocks[0].image_path) as result,
                    result.convert("RGB") as rgb,
                ):
                    assert result.width > result.height
                    with source.transpose(Image.Transpose.ROTATE_270) as turned:
                        with turned.resize(result.size, Image.Resampling.BILINEAR) as expected:
                            with ImageChops.difference(rgb, expected) as delta:
                                assert ImageStat.Stat(delta).mean[0] < 5
                    with source.transpose(Image.Transpose.ROTATE_90) as reversed_image:
                        with reversed_image.resize(result.size, Image.Resampling.BILINEAR) as wrong:
                            with ImageChops.difference(rgb, wrong) as delta:
                                assert ImageStat.Stat(delta).mean[0] > 20
        finally:
            assets.finish(raise_errors=False)
            page.close()


def test_reflection_of_original_opaque_jpeg_uses_rendered_pixels(tmp_path, monkeypatch):
    with sailing_pdf.open(real_pdf("cern-poster"), settings=sailing_pdf.Settings(ocr="off")) as doc:
        page = doc._load(0)
        assets = extraction._Assets(tmp_path, doc.settings)
        try:
            obj, parent = next(
                pair
                for index, pair in enumerate(
                    core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,))
                )
                if index == 1
            )
            matrix = obj.get_matrix()
            a, b, c, d, e, f = matrix.get()
            assert a > 0 and d > 0 and b == c == 0
            encoded = extraction._embedded_jpeg(obj)
            assert encoded is not None
            # Change a live matrix only; leave the published PDF unchanged.
            obj.set_matrix(type(matrix)(-a, 0, 0, d, e + a, f))
            reflected = obj.get_matrix()
            monkeypatch.setattr(extraction, "page_objects", lambda *_: iter([(obj, parent)]))
            warnings = []
            blocks = extraction._image_blocks(page, 1, 96, (3179, 4494), assets, warnings)
            assets.finish()
            assert not warnings and len(blocks) == 1
            assert blocks[0].image_path.endswith(".png")
            assert obj.get_matrix() == reflected
            with Image.open(io.BytesIO(encoded)) as image, image.convert("RGB") as source:
                with source.transpose(Image.Transpose.FLIP_LEFT_RIGHT) as mirrored:
                    with (
                        Image.open(tmp_path / blocks[0].image_path) as result,
                        result.convert("RGB") as rgb,
                    ):
                        with mirrored.resize(rgb.size, Image.Resampling.BILINEAR) as expected:
                            with ImageChops.difference(rgb, expected) as delta:
                                assert max(ImageStat.Stat(delta).mean) < 5
        finally:
            obj.set_matrix(matrix)
            assets.finish(raise_errors=False)
            page.close()
