# SPDX-License-Identifier: Apache-2.0
"""Bounded external affine shapes on an unchanged published Form image."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from PIL import Image
from pypdf import PdfReader
import pytest

import sailing_pdf
from sailing_pdf import extraction, paper_columnfix as core

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def original():
    source = json.loads((ROOT / "docs/web-real-nested-images-corpus.json").read_text())["sources"][
        0
    ]
    path = ROOT / ".venv/web-real-corpus" / source["filename"]
    if not path.is_file():
        pytest.skip("Published original is not cached")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]
    return path


@pytest.mark.parametrize("kind", ["shear", "unequal_scale", "angle30"])
def test_actual_form_affine_shape_matches_independent_opencv(original, tmp_path, monkeypatch, kind):
    np = pytest.importorskip("numpy")
    cv2 = pytest.importorskip("cv2")
    source = PdfReader(original).pages[3]["/Resources"]["/XObject"]["/Im3"]["/Resources"][
        "/XObject"
    ]["/Im0"]
    width, height = source["/Width"], source["/Height"]
    pixels = np.frombuffer(source.get_data(), dtype=np.uint8).reshape(height, width, 3)
    rgba = np.concatenate([pixels, np.full((height, width, 1), 255, dtype=np.uint8)], axis=2)
    with sailing_pdf.open(original, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(3)
        obj, _ = next(core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,)))
        form = obj.container
        matrix = form.get_matrix()
        a, b, c, d, e, f = matrix.get()
        assets = extraction._Assets(tmp_path, document.settings)
        try:
            if kind == "shear":
                changed = type(matrix)(a, 0.25, c, d, e, f)
            elif kind == "unequal_scale":
                changed = type(matrix)(2 * a, b, c, d, e, f)
            else:
                cosine, sine = math.cos(math.pi / 6), math.sin(math.pi / 6)
                changed = type(matrix)(cosine, sine, -sine, cosine, e, f)
            form.set_matrix(changed)
            obj, parent = next(core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,)))
            monkeypatch.setattr(extraction, "page_objects", lambda *_: iter([(obj, parent)]))
            warnings = []
            blocks = extraction._image_blocks(page, 4, 96, (816, 1056), assets, warnings)
            assets.finish()
            assert len(blocks) == 1 and not warnings
            # Independent SVD, forward mapping and OpenCV resampler. No use of
            # the runtime's affine planner/inverse or pixel transformation.
            if kind == "shear":
                forward = np.array([[1, 0], [-0.25, 1]], dtype=float)
            elif kind == "unequal_scale":
                forward = np.diag([2.0, 1.0])
            else:
                forward = np.array([[cosine, sine], [-sine, cosine]])
            forward /= np.linalg.svd(forward, compute_uv=False).min()
            corners = np.array([[0, 0], [width, 0], [0, height], [width, height]]) @ forward.T
            low, high = corners.min(axis=0), corners.max(axis=0)
            size = tuple(np.ceil(high - low - 1e-7).astype(int))
            center_shift = forward @ np.array([0.5, 0.5]) - low - 0.5
            mapping = np.column_stack([forward, center_shift])
            expected = cv2.warpAffine(
                rgba,
                mapping,
                size,
                flags=cv2.INTER_CUBIC,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=(0, 0, 0, 0),
            )
            with Image.open(tmp_path / blocks[0].image_path) as image:
                actual = np.asarray(image.convert("RGBA"))
                assert image.size == size
                interior = (actual[:, :, 3] == 255) & (expected[:, :, 3] == 255)
                assert interior.sum() > width * height / 2
                delta = np.abs(actual.astype(float) - expected.astype(float))
                assert delta[interior, :3].mean() < 4
                assert delta[:, :, 3].mean() < 1.5
                assert assets.pixels == size[0] * size[1]
        finally:
            form.set_matrix(matrix)
            assets.finish(raise_errors=False)
            page.close()


@pytest.mark.parametrize("kind", ["pixel_limit", "total_limit", "singular"])
def test_external_affine_limits_stop_before_decode(original, tmp_path, monkeypatch, kind):
    settings = sailing_pdf.Settings(
        ocr="off",
        max_image_pixels=1000000 if kind == "total_limit" else 100000,
        max_total_pixels=100000 if kind == "total_limit" else 1000000,
    )
    with sailing_pdf.open(original, settings=settings) as document:
        page = document._load(3)
        obj, _ = next(core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,)))
        form = obj.container
        matrix = form.get_matrix()
        assets = extraction._Assets(tmp_path, settings)
        try:
            form.set_matrix(
                type(matrix)(2, 0, 0, 1 if kind != "singular" else 0, 72, 566)
                if kind != "singular"
                else type(matrix)(1, 1, 1, 1, 72, 566)
            )
            obj, parent = next(core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,)))
            monkeypatch.setattr(extraction, "page_objects", lambda *_: iter([(obj, parent)]))
            monkeypatch.setattr(
                obj, "get_bitmap", lambda *_a, **_k: pytest.fail("affine limit decoded source")
            )
            warnings = []
            if kind == "total_limit":
                with pytest.raises(ValueError, match="total_pixel_limit_exceeded"):
                    extraction._image_blocks(page, 4, 96, (816, 1056), assets, warnings)
            else:
                assert extraction._image_blocks(page, 4, 96, (816, 1056), assets, warnings) == []
                assert warnings == [
                    "image_skipped_pixel_limit"
                    if kind == "pixel_limit"
                    else "image_external_transform_not_applied"
                ]
            assert assets.pixels == 0 and not list(tmp_path.iterdir())
        finally:
            form.set_matrix(matrix)
            assets.finish(raise_errors=False)
            page.close()
