# SPDX-License-Identifier: Apache-2.0
"""Deadline faults on a real published slide's native text-object pixels."""

from __future__ import annotations

from types import SimpleNamespace

from PIL import Image, ImageOps
import pytest

import sailing_pdf
from sailing_pdf import _native_mapping as mapping, _ocr_regions, _ocr_runtime, _process
from sailing_pdf import paper_columnfix as core
from test_web_real import real_pdf


@pytest.mark.parametrize(
    "case",
    ["before_command", "after_first_frame", "before_encode", "within_deadline", "after_resize"],
)
def test_real_mapping_preparation_respects_deadline_and_releases_frames(monkeypatch, case):
    clock = {"now": 2 if case == "before_command" else 0}
    frames, inks, resized_buffers, views, channels, commands, runs = [], [], [], [], [], [], []
    settings = sailing_pdf.Settings(ocr="auto", ocr_languages="eng")
    with sailing_pdf.open(real_pdf("tempo-paired-pdf"), settings=settings) as document:
        page = document._load(16)
        try:
            prepared = core._characters(page, settings)
            # Keep one actual suspicious source group; no generated PDF or
            # invented glyphs. Exercise its real native font/geometry/ink.
            candidates = mapping._candidates(prepared[0])
            group = next(g for g in candidates if "OpFcal" in "".join(c.char for c in g))
            monkeypatch.setattr(mapping, "_candidates", lambda *_: [group])
            monkeypatch.setattr(mapping, "_width_mismatch", lambda *_: True)
            monkeypatch.setattr(mapping, "time", SimpleNamespace(monotonic=lambda: clock["now"]))

            def command(_settings):
                commands.append(1)
                assert case != "before_command", "expired mapping initialized OCR runtime"
                return ["unused-ocr"]

            monkeypatch.setattr(_ocr_runtime, "command", command)
            ink = mapping._object_ink

            def captured_ink(*args):
                assert clock["now"] < 1, "expired mapping rendered text pixels"
                result = ink(*args)
                assert isinstance(result, Image.Image)
                inks.append(result)
                return result

            monkeypatch.setattr(mapping, "_object_ink", captured_ink)
            to_pil = mapping.pdfium.PdfBitmap.to_pil

            def captured_view(bitmap, *args, **kwargs):
                result = to_pil(bitmap, *args, **kwargs)
                views.append(result)
                return result

            monkeypatch.setattr(mapping.pdfium.PdfBitmap, "to_pil", captured_view)
            getchannel = Image.Image.getchannel

            def captured_channel(image, *args, **kwargs):
                result = getchannel(image, *args, **kwargs)
                channels.append(result)
                return result

            monkeypatch.setattr(Image.Image, "getchannel", captured_channel)
            resize = Image.Image.resize

            def captured_resize(image, *args, **kwargs):
                result = resize(image, *args, **kwargs)
                resized_buffers.append(result)
                if case == "after_resize":
                    clock["now"] = 2
                return result

            monkeypatch.setattr(Image.Image, "resize", captured_resize)
            expand = ImageOps.expand

            def captured_expand(*args, **kwargs):
                assert clock["now"] < 1, "expired mapping prepared another frame"
                result = expand(*args, **kwargs)
                frames.append(result)
                if (case == "after_first_frame" and len(frames) == 1) or (
                    case == "before_encode" and len(frames) == 2
                ):
                    clock["now"] = 2
                return result

            monkeypatch.setattr(ImageOps, "expand", captured_expand)
            save = Image.Image.save

            def checked_save(image, *args, **kwargs):
                assert clock["now"] < 1, "expired mapping began TIFF compression"
                return save(image, *args, **kwargs)

            monkeypatch.setattr(Image.Image, "save", checked_save)

            def run(*args, **kwargs):
                assert case == "within_deadline" and clock["now"] < 1
                runs.append(1)
                return 0, b""

            monkeypatch.setattr(_process, "run_bounded", run)
            monkeypatch.setattr(_ocr_regions, "_frame_words", lambda *_: {})
            memo = {"ocr_deadline": 1}
            result = mapping.repair(page, prepared, settings, memo)
            assert result is prepared
            if case == "within_deadline":
                assert len(runs) == 1 and len(frames) == 2
                assert memo["native_mapping_warnings"] == ("native_mapping_uncertain",)
            else:
                assert not runs
                assert len(frames) == (
                    0
                    if case in ("before_command", "after_resize")
                    else 1
                    if case == "after_first_frame"
                    else 2
                )
                assert memo["native_mapping_warnings"] == ("native_mapping_timeout",)
            for image in [*frames, *inks, *resized_buffers, *views, *channels]:
                with pytest.raises(ValueError):
                    image.getpixel((0, 0))
        finally:
            page.close()


def test_real_glyph_ink_probe_closes_its_central_crop(monkeypatch):
    settings = sailing_pdf.Settings(ocr="auto", ocr_languages="eng")
    with sailing_pdf.open(real_pdf("tempo-paired-pdf"), settings=settings) as document:
        page = document._load(16)
        textpage = page.get_textpage()
        ink = None
        try:
            glyphs, _ = core._characters(page, settings)
            group = next(
                g for g in mapping._candidates(glyphs) if "OpFcal" in "".join(c.char for c in g)
            )
            obj = core.pdfium_raw.FPDFText_GetTextObject(textpage.raw, group[0].index)
            ink = mapping._object_ink(page, obj, 1000000)
            assert isinstance(ink, Image.Image)
            # Select the actual mis-mapped F glyph for the central-ink probe;
            # this is a control-flow fault, not evidence of a real C0 glyph.
            monkeypatch.setattr(mapping, "_is_missing", lambda char: char == "F")
            crop = Image.Image.crop
            crops = []

            def captured_crop(image, *args, **kwargs):
                result = crop(image, *args, **kwargs)
                crops.append(result)
                return result

            monkeypatch.setattr(Image.Image, "crop", captured_crop)
            assert mapping._missing_ink(page, obj, group, ink)
            assert len(crops) == 1
            with pytest.raises(ValueError):
                crops[0].getpixel((0, 0))
            assert ink.getpixel((0, 0)) >= 0  # Caller still owns the source.
        finally:
            if ink is not None:
                ink.close()
            textpage.close()
            page.close()
