# SPDX-License-Identifier: Apache-2.0
"""Real CMYK/ICC JPEGs preserve PDF-rendered colors without a second decode."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageStat
import pytest

import sailing_pdf
from sailing_pdf import extraction, paper_columnfix as core
from test_web_real import real_pdf

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def original():
    source = json.loads((ROOT / "docs/web-real-color-corpus.json").read_text())["sources"][1]
    path = ROOT / ".venv/web-real-corpus" / source["filename"]
    if not path.is_file():
        pytest.skip("Published original is not cached")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]
    return path


@pytest.mark.parametrize("index,colorspace", [(9, 3), (14, 7)])
def test_original_complex_jpeg_colors_use_rendered_png(
    original, tmp_path, monkeypatch, index, colorspace
):
    with sailing_pdf.open(original, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(0)
        assets = extraction._Assets(tmp_path, document.settings)
        try:
            obj, parent = next(
                pair
                for i, pair in enumerate(
                    core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,))
                )
                if i == index
            )
            assert obj.get_metadata().colorspace == colorspace
            assert extraction._embedded_jpeg(obj) is not None
            monkeypatch.setattr(extraction, "page_objects", lambda *_: iter([(obj, parent)]))
            monkeypatch.setattr(
                obj, "get_data", lambda *_a, **_k: pytest.fail("complex-color JPEG stream copied")
            )
            warnings = []
            blocks = extraction._image_blocks(page, 1, 96, (1668, 1203), assets, warnings)
            assets.finish()
            assert len(blocks) == 1 and not warnings
            assert blocks[0].image_path.endswith(".png")
            with Image.open(tmp_path / blocks[0].image_path) as output:
                assert output.size == obj.get_px_size()
                if index == 9:
                    reference = json.loads(
                        (ROOT / "docs/web-real-jpeg-color-independent.json").read_text()
                    )
                    crop = ROOT / reference["reference"]
                    assert (
                        hashlib.sha256(crop.read_bytes()).hexdigest()
                        == reference["reference_sha256"]
                    )
                    x, y, _, _ = reference["crop_pixels"]
                    x0, y0, x1, y1 = reference["image_box"]
                    with (
                        Image.open(crop) as original,
                        original.convert("RGB") as full_reference,
                        full_reference.filter(ImageFilter.GaussianBlur(2)) as expected,
                        output.convert("RGB") as rgb,
                    ):
                        sx, sy = rgb.width / (x1 - x0), rgb.height / (y1 - y0)
                        mapping = (sx / 2, 0, (x / 2 - x0) * sx, 0, sy / 2, (y / 2 - y0) * sy)
                        with (
                            rgb.transform(
                                expected.size,
                                Image.Transform.AFFINE,
                                mapping,
                                Image.Resampling.BICUBIC,
                            ) as sample,
                            sample.filter(ImageFilter.GaussianBlur(2)) as smooth,
                            ImageChops.difference(smooth, expected) as delta,
                        ):
                            assert max(ImageStat.Stat(delta).mean) < 15
        finally:
            assets.finish(raise_errors=False)
            page.close()


def test_failed_color_metadata_preserves_rendered_rgb_instead_of_copying_unknown_jpeg(
    tmp_path, monkeypatch
):
    with sailing_pdf.open(
        real_pdf("cern-poster"), settings=sailing_pdf.Settings(ocr="off")
    ) as document:
        page = document._load(0)
        assets = extraction._Assets(tmp_path, document.settings)
        try:
            obj, parent = next(
                pair
                for i, pair in enumerate(
                    core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,))
                )
                if i == 1
            )

            def failed_metadata():
                raise core.pdfium.PdfiumError("injected color metadata failure")

            monkeypatch.setattr(obj, "get_metadata", failed_metadata)
            monkeypatch.setattr(
                obj, "get_data", lambda *_a, **_k: pytest.fail("unknown-color JPEG copied")
            )
            monkeypatch.setattr(extraction, "page_objects", lambda *_: iter([(obj, parent)]))
            warnings = []
            blocks = extraction._image_blocks(page, 1, 96, (3179, 4494), assets, warnings)
            assets.finish()
            assert not warnings and len(blocks) == 1 and blocks[0].image_path.endswith(".png")
        finally:
            assets.finish(raise_errors=False)
            page.close()
