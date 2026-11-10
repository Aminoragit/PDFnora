# SPDX-License-Identifier: Apache-2.0
"""Original pixels and exact decode budgets on a published Form diagram."""

from __future__ import annotations

import hashlib
import json
import ctypes
from pathlib import Path

from PIL import Image
import pytest

import sailing_pdf
from sailing_pdf import extraction, paper_columnfix as core

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def original():
    reference = json.loads(
        (ROOT / "docs/web-real-nested-image-reference.json").read_text(encoding="utf-8")
    )
    path = ROOT / ".venv/web-real-corpus/dinov2-v2.pdf"
    if not path.is_file():
        pytest.skip("Published original is not cached")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == reference["input_sha256"]
    return path, reference["images"]


@pytest.mark.parametrize("name", ["/Im0", "/Im5", "/Im14"])
def test_original_form_pixels_and_exact_budget_are_preserved(original, tmp_path, monkeypatch, name):
    path, references = original
    index = next(i for i, item in enumerate(references) if item["path"][-1] == name)
    expected = references[index]
    width, height = expected["pixels"]
    settings = sailing_pdf.Settings(ocr="off", max_image_pixels=width * height)
    with sailing_pdf.open(path, settings=settings) as document:
        page = document._load(3)
        assets = extraction._Assets(tmp_path, settings)
        try:
            obj, parent = next(
                pair
                for i, pair in enumerate(
                    core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,))
                )
                if i == index
            )
            matrix = obj.get_matrix()
            monkeypatch.setattr(extraction, "page_objects", lambda *_: iter([(obj, parent)]))
            warnings = []
            blocks = extraction._image_blocks(page, 4, 96, (816, 1056), assets, warnings)
            assets.finish()
            assert not warnings and len(blocks) == 1
            assert obj.get_matrix() == matrix
            box = blocks[0].rect
            assert (box.x0, box.y0, box.x1, box.y1) == pytest.approx(expected["box"], abs=0.001)
            with Image.open(tmp_path / blocks[0].image_path) as image:
                assert image.size == (width, height)
                with image.convert("RGB") as rgb:
                    assert (
                        hashlib.sha256(rgb.tobytes()).hexdigest() == expected["source_rgb_sha256"]
                    )
                assert image.getchannel("A").getextrema() == (255, 255)
        finally:
            assets.finish(raise_errors=False)
            page.close()


@pytest.mark.parametrize("failure", ["render", "restore"])
def test_original_image_render_failures_restore_or_abort_and_release(
    original, monkeypatch, failure
):
    path, _ = original
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(3)
        try:
            obj, _ = next(core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,)))
            original_matrix = obj.get_matrix()
            plan = extraction._original_size_matrix(obj, *obj.get_px_size())
            assert plan is not None
            render = obj.get_bitmap
            restore = obj.set_matrix
            produced = []
            calls = []

            def get_bitmap(*args, **kwargs):
                if failure == "render":
                    raise extraction.PdfiumError("injected render failure")
                bitmap = render(*args, **kwargs)
                produced.append(bitmap)
                return bitmap

            def set_matrix(matrix):
                calls.append(matrix)
                if failure == "restore" and len(calls) == 2:
                    raise extraction.PdfiumError("injected restore failure")
                restore(matrix)

            monkeypatch.setattr(obj, "get_bitmap", get_bitmap)
            monkeypatch.setattr(obj, "set_matrix", set_matrix)
            try:
                error_type = extraction.PdfiumError if failure == "render" else RuntimeError
                message = (
                    "injected render failure"
                    if failure == "render"
                    else "image_matrix_restore_failed"
                )
                with pytest.raises(error_type, match=message):
                    extraction._image_bitmap(obj, plan)
                assert len(calls) == 2
                if failure == "render":
                    assert obj.get_matrix() == original_matrix
                else:
                    assert len(produced) == 1 and produced[0].raw is None
            finally:
                restore(original_matrix)
        finally:
            page.close()


def test_original_image_retains_translated_clip_during_exact_size_render(original):
    path, _ = original
    raw = core.pdfium_raw
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(3)
        try:
            obj, _ = next(core.page_objects(page, (raw.FPDF_PAGEOBJ_IMAGE,)))
            original_matrix = obj.get_matrix()
            left, bottom, right, top = obj.get_bounds()
            clip = raw.FPDFPageObj_GetClipPath(obj.raw)
            assert raw.FPDFClipPath_CountPaths(clip) == 1
            count = raw.FPDFClipPath_CountPathSegments(clip, 0)
            assert 4 <= count <= 5
            points = []
            for index in range(count):
                segment = raw.FPDFClipPath_GetPathSegment(clip, 0, index)
                x, y = ctypes.c_float(), ctypes.c_float()
                assert raw.FPDFPathSegment_GetPoint(segment, x, y)
                points.append((x.value, y.value))
            assert min(y for _, y in points) - 0.001 <= bottom < top <= max(y for _, y in points) + 0.001
            shift = (left + right) / 2 - min(x for x, _ in points)
            # Fault injection changes only this live object's inherited clip.
            # The published PDF stays unchanged; inverse translation cleans up.
            raw.FPDFPageObj_TransformClipPath(obj.raw, 1, 0, 0, 1, shift, 0)
            try:
                bitmap = extraction._image_bitmap(
                    obj, extraction._original_size_matrix(obj, *obj.get_px_size())
                )
                try:
                    image = extraction._detached_image(bitmap)
                    try:
                        with image.getchannel("A") as alpha:
                            assert alpha.getpixel((image.width // 4, image.height // 2)) == 0
                            assert alpha.getpixel((image.width * 3 // 4, image.height // 2)) == 255
                    finally:
                        image.close()
                finally:
                    bitmap.warn_on_close = False
                    bitmap.close()
            finally:
                raw.FPDFPageObj_TransformClipPath(obj.raw, 1, 0, 0, 1, -shift, 0)
            assert obj.get_matrix() == original_matrix
        finally:
            page.close()
