# SPDX-License-Identifier: Apache-2.0
"""External image directions on live pages of unchanged published originals."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

from PIL import Image, ImageChops
from pypdf import PdfReader
import pytest

import sailing_pdf
from sailing_pdf import extraction, paper_columnfix as core
from sailing_pdf._image_orientation import orientation
from test_web_real import real_pdf

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("kind", ["page90", "form_reflection"])
def test_live_external_direction_matches_independent_source_pixels(tmp_path, monkeypatch, kind):
    if kind == "page90":
        path, page_index, image_index = real_pdf("cern-poster"), 0, 1
    else:
        source = json.loads((ROOT / "docs/web-real-nested-images-corpus.json").read_text())[
            "sources"
        ][0]
        path = ROOT / ".venv/web-real-corpus" / source["filename"]
        if not path.is_file():
            pytest.skip("Published original is not cached")
        assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]
        page_index, image_index = 3, 0
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as doc:
        page = doc._load(page_index)
        assets = extraction._Assets(tmp_path, doc.settings)
        form_object = matrix = None
        source_image = None
        try:
            if kind == "page90":
                core.pdfium_raw.FPDFPage_SetRotation(page.raw, 1)
            else:
                image, _ = next(core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,)))
                form_object = image.container
                assert form_object is not None
                matrix = form_object.get_matrix()
                a, b, c, d, e, f = matrix.get()
                form_object.set_matrix(type(matrix)(-a, b, c, d, e + 400, f))
            obj, parent = next(
                pair
                for i, pair in enumerate(
                    core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,))
                )
                if i == image_index
            )
            if kind == "page90":
                encoded = extraction._embedded_jpeg(obj)
                assert encoded is not None
                with Image.open(io.BytesIO(encoded)) as image:
                    source_image = image.convert("RGB")
                turn = Image.Transpose.ROTATE_270
            else:
                raw_image = PdfReader(path).pages[3]["/Resources"]["/XObject"]["/Im3"][
                    "/Resources"
                ]["/XObject"]["/Im0"]
                source_image = Image.frombytes(
                    "RGB", (raw_image["/Width"], raw_image["/Height"]), raw_image.get_data()
                )
                turn = Image.Transpose.FLIP_LEFT_RIGHT
            monkeypatch.setattr(extraction, "page_objects", lambda *_: iter([(obj, parent)]))
            warnings = []
            blocks = extraction._image_blocks(
                page, page_index + 1, 96, (4494, 4494), assets, warnings
            )
            assets.finish()
            assert len(blocks) == 1 and not warnings
            assert blocks[0].image_path.endswith(".png")
            with (
                Image.open(tmp_path / blocks[0].image_path) as image,
                image.convert("RGB") as result,
            ):
                with source_image.transpose(turn) as expected:
                    assert result.size == expected.size
                    assert ImageChops.difference(result, expected).getbbox() is None
        finally:
            if source_image is not None:
                source_image.close()
            if form_object is not None:
                form_object.set_matrix(matrix)
            if kind == "page90":
                core.pdfium_raw.FPDFPage_SetRotation(page.raw, 0)
            assets.finish(raise_errors=False)
            page.close()


def test_parent_and_page_rotations_cancel_instead_of_rotating_twice():
    parent = (0, 2, -2, 0, 100, 100)
    visible = (0, 1, 1, 0, 0, 0)
    assert orientation(parent, visible) == (None, False)


def test_general_external_transform_is_reported_instead_of_claimed_applied():
    assert orientation((1, 0.25, 0, 1, 0, 0), (1, 0, 0, -1, 0, 0)) == (None, True)
    assert orientation((2, 0, 0, 1, 0, 0), (1, 0, 0, -1, 0, 0)) == (None, True)
