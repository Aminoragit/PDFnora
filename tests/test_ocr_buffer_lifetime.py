# SPDX-License-Identifier: Apache-2.0
"""Owned OCR retry buffers on unchanged pixels of a published slide PDF."""

from __future__ import annotations

from contextlib import closing
import time

from PIL import Image, ImageOps
import pytest

import sailing_pdf
from sailing_pdf import _ocr_refine, _ocr_regions
from sailing_pdf import paper_columnfix as core
from test_web_real import real_pdf


@pytest.fixture(scope="module")
def published_line():
    settings = sailing_pdf.Settings(ocr="off", ocr_languages="eng")
    with sailing_pdf.open(real_pdf("tempo-paired-pdf"), settings=settings) as document:
        page = document._load(16)
        try:
            result = core.analyze_page(page, 17, settings)
            line = next(line for line in result.lines if any(w.text == "OpFcal" for w in line.words))
            target = next(w for w in line.words if w.text == "OpFcal")
            # Select one real source word for a retry; no synthetic PDF or ink.
            target.__dict__["confidence"] = 60
            dimensions = core.page_size(page)
            bitmap = page.render(scale=1, grayscale=True)
            try:
                with closing(bitmap.to_pil()) as view:
                    image = view.copy()
            finally:
                bitmap.close()
        finally:
            page.close()
    try:
        yield image, line, target, dimensions
    finally:
        image.close()


@pytest.mark.parametrize(
    "path,outcome",
    [("words", "ok"), ("regions", "ok"), ("context", "ok"), ("context", "timeout")],
)
def test_retry_closes_temporaries_before_recognition(monkeypatch, published_line, path, outcome):
    image, line, target, dimensions = published_line
    temporaries, frames, calls = [], [], []
    source_pixels = image.tobytes()
    source_words = [(w.text, w.bbox) for w in line.words]

    for name in ("crop", "resize", "point"):
        original = getattr(Image.Image, name)

        def capture(self, *args, _original=original, **kwargs):
            result = _original(self, *args, **kwargs)
            temporaries.append(result)
            return result

        monkeypatch.setattr(Image.Image, name, capture)
    expand = ImageOps.expand

    def capture_frame(*args, **kwargs):
        result = expand(*args, **kwargs)
        frames.append(result)
        return result

    monkeypatch.setattr(ImageOps, "expand", capture_frame)

    def assert_closed(buffers):
        for buffer in buffers:
            with pytest.raises(ValueError, match="closed"):
                buffer.getpixel((0, 0))

    def recognize(_command, payload, **_kwargs):
        calls.append(1)
        assert temporaries
        assert_closed(temporaries)
        assert payload.startswith((b"II*\x00", b"MM\x00*"))
        assert_closed(frames)
        assert image.tobytes() == source_pixels
        if outcome == "timeout":
            raise TimeoutError
        return 0, b""

    lines = [line]
    usage = {}
    settings = sailing_pdf.Settings(ocr_languages="eng", ocr_dpi=300)
    kwargs = dict(run=recognize, settings=settings, env={}, deadline=time.monotonic() + 10)
    command = ["unused-ocr", "--psm", "6"]
    if path == "words":
        revised, warnings = _ocr_refine.refine_words(
            image, lines, dimensions, command, low_resolution=True, **kwargs
        )
        assert revised == lines
    elif path == "regions":
        revised, warnings = _ocr_regions.refine_regions(
            image, lines, dimensions, [], command, low_resolution=True, usage=usage, **kwargs
        )
        assert revised == lines
    else:
        revised, warnings = _ocr_regions._context_retries(
            image, lines, {id(target): "Optical"}, dimensions, command,
            frame_budget=2, pixel_budget=settings.max_ocr_pixels, usage=usage, **kwargs
        )
        assert revised == {}
    assert calls == [1]
    assert len(frames) == (1 if path == "words" else 2)
    if path != "words":
        assert usage['frames'] == len(frames)
        assert usage['pixels'] == sum(frame.width * frame.height for frame in frames)
    assert warnings == (("ocr_region_timeout",) if outcome == "timeout" else ())
    assert_closed([*temporaries, *frames])
    assert image.tobytes() == source_pixels
    assert [(w.text, w.bbox) for w in line.words] == source_words


def test_released_region_frames_still_reduce_context_budget(monkeypatch, published_line):
    from sailing_pdf.paper_columnfix import Word

    image, line, target, dimensions = published_line
    frames = []
    expand = ImageOps.expand

    def capture(*args, **kwargs):
        frame = expand(*args, **kwargs)
        frames.append(frame)
        return frame

    monkeypatch.setattr(ImageOps, "expand", capture)
    # A deliberately uncertain one-letter proposal exercises budget transfer;
    # it is rejected, not treated as a reference transcription.
    proposal = Word("OpFcar", target.bbox)
    proposal.__dict__["confidence"] = 90
    monkeypatch.setattr(_ocr_regions, "_frame_words", lambda *_args: {0: [proposal], 1: [proposal]})
    settings = sailing_pdf.Settings(ocr_languages="eng", ocr_dpi=300)
    transferred = []

    def context(_image, _lines, proposals, _dimensions, _command, **kwargs):
        assert proposals == {id(target): "OpFcar"}
        assert len(frames) == 2
        assert kwargs["frame_budget"] == 62
        assert kwargs["pixel_budget"] == min(settings.max_ocr_pixels, settings.max_page_pixels) - sum(
            frame.width * frame.height for frame in frames
        )
        transferred.append(True)
        return {}, ()

    monkeypatch.setattr(_ocr_regions, "_context_retries", context)
    usage = {}
    lines = [line]
    revised, warnings = _ocr_regions.refine_regions(
        image, lines, dimensions, [], ["unused-ocr", "--psm", "6"],
        run=lambda *_args, **_kwargs: (0, b""), settings=settings, env={},
        deadline=time.monotonic() + 10, low_resolution=True, usage=usage,
    )
    assert transferred == [True] and revised is lines and warnings == ()
    assert usage["frames"] == 2
    assert usage["pixels"] == sum(frame.width * frame.height for frame in frames)
