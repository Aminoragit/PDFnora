# SPDX-License-Identifier: Apache-2.0
"""Owned chart-label buffers on unchanged pixels of an official NASA slide."""

from contextlib import closing
import sys
from types import SimpleNamespace
import hashlib
import json
from pathlib import Path
import types

from PIL import Image, ImageOps
import pytest

import sailing_pdf
from sailing_pdf import _ocr, _ocr_axes as axes
from test_web_real import real_pdf


@pytest.fixture(scope="module")
def original_axis():
    with sailing_pdf.open(
        real_pdf("nasa-geos"), settings=sailing_pdf.Settings(ocr="off")
    ) as document:
        page = document._load(7)
        try:
            bitmap = page.render(scale=2, grayscale=True)
            try:
                with closing(bitmap.to_pil()) as view:
                    image = view.copy()
            finally:
                bitmap.close()
        finally:
            page.close()
    state = {}
    _ocr._layout_hints(image, (792, 612), sparse=True, state=state)
    assert len(state.get("ocr_axis_ticks", ())) >= 2
    try:
        yield image, state["ocr_axis_ticks"][1]
    finally:
        image.close()


@pytest.mark.parametrize("case", ["normal", "ocr_timeout", "after_rotate", "after_resize"])
def test_actual_axis_preparation_closes_owned_buffers(monkeypatch, original_axis, case):
    image, axis = original_axis
    clock = {"now": 0}
    monkeypatch.setattr(axes, "time", SimpleNamespace(monotonic=lambda: clock["now"]))
    temporaries, owned, frames, runs = [], [], [], []
    source = image.tobytes()

    for owner, name in [
        (Image.Image, n) for n in ("crop", "rotate", "resize", "point", "filter", "copy")
    ] + [(Image, "new"), (Image, "composite")]:
        original = getattr(owner, name)

        def capture(*args, _original=original, _name=name, **kwargs):
            direct = sys._getframe(1).f_globals is axes.__dict__
            result = _original(*args, **kwargs)
            if direct:
                temporaries.append(result)
                if case == "after_rotate" and _name == "rotate":
                    clock["now"] = 2
                if (
                    case == "after_resize"
                    and _name == "resize"
                    and any(args[0] is buffer for buffer in owned)
                ):
                    clock["now"] = 2
            return result

        monkeypatch.setattr(owner, name, capture)
    normalize = axes._normalize

    def normalized(*args):
        assert clock["now"] < 1, "expired rotation began component normalization"
        result = normalize(*args)
        if result is not None:
            owned.append(result[0])
            if result[2]:
                owned.append(result[2][0])
        return result

    monkeypatch.setattr(axes, "_normalize", normalized)
    expand = ImageOps.expand

    def frame(*args, **kwargs):
        assert clock["now"] < 1, "expired resize allocated another frame"
        result = expand(*args, **kwargs)
        frames.append(result)
        return result

    monkeypatch.setattr(ImageOps, "expand", frame)

    def assert_closed(buffers):
        for buffer in buffers:
            with pytest.raises(ValueError, match="closed"):
                buffer.getpixel((0, 0))

    def recognize(*args, **kwargs):
        runs.append(1)
        assert_closed(
            [buffer for buffer in temporaries if not any(buffer is held for held in owned)]
        )
        assert frames
        assert_closed([*owned, *frames])
        if case == "ocr_timeout":
            raise TimeoutError
        return 0, b""

    lines = []
    memo = {}
    revised, warnings = axes.refine_axes(
        image,
        lines,
        (792, 612),
        [axis],
        ["unused-ocr", "--psm", "11"],
        run=recognize,
        settings=sailing_pdf.Settings(ocr_languages="eng"),
        env={},
        deadline=1,
        frame_budget=8,
        pixel_budget=1000000,
        memo=memo,
    )
    assert revised is lines
    assert warnings == (("ocr_axis_uncertain",) if case == "normal" else ("ocr_axis_timeout",))
    assert len(runs) == (1 if case in ("normal", "ocr_timeout") else 0)
    assert memo['ocr_axis_work']['frames'] == len(frames)
    assert_closed([*temporaries, *owned, *frames])
    assert image.tobytes() == source


@pytest.mark.parametrize("case", ["pixels", "composite_failure"])
def test_actual_subscript_normalization_preserves_pixels_and_cleans_failure(
    monkeypatch, original_subscript, case
):
    with closing(original_subscript.copy()) as source:
        pixels = source.tobytes()
        if case == "pixels":
            record = json.loads(
                (
                    Path(__file__).resolve().parents[1]
                    / "docs/web-real-axis-normalize-baseline.json"
                ).read_text()
            )
            assert record["sha256"] in {
                hashlib.sha256(record["source"].encode()).hexdigest(),
                hashlib.sha256(record["source"].replace("\n", "\r\n").encode()).hexdigest(),
            }
            module = types.ModuleType("sailing_pdf._axis_normalize_baseline")
            module.__package__ = "sailing_pdf"
            exec(
                compile(record["source"], "<axis-normalization-baseline>", "exec"), module.__dict__
            )
            before = module._normalize(source)
            assert before is not None and before[2] is not None
            expected = (
                before[0].size,
                before[0].tobytes(),
                before[1],
                before[2][0].tobytes(),
                before[2][1],
            )
            before[0].close()
            before[2][0].close()
        buffers = []
        for owner, name in [
            (Image, "new"),
            (Image.Image, "filter"),
            (Image.Image, "copy"),
            (Image.Image, "crop"),
            (Image.Image, "resize"),
        ]:
            original = getattr(owner, name)

            def capture(*args, _original=original, **kwargs):
                direct = sys._getframe(1).f_globals is axes.__dict__
                result = _original(*args, **kwargs)
                if direct:
                    buffers.append(result)
                return result

            monkeypatch.setattr(owner, name, capture)
        if case == "composite_failure":

            def fail(*args, **kwargs):
                raise OSError("controlled composite allocation failure")

            monkeypatch.setattr(Image, "composite", fail)
            with pytest.raises(OSError, match="controlled composite"):
                axes._normalize(source)
        else:
            after = axes._normalize(source)
            assert after is not None and after[2] is not None
            try:
                assert (
                    after[0].size,
                    after[0].tobytes(),
                    after[1],
                    after[2][0].tobytes(),
                    after[2][1],
                ) == expected
                buffers = [
                    buffer
                    for buffer in buffers
                    if buffer is not after[0] and buffer is not after[2][0]
                ]
            finally:
                after[0].close()
                after[2][0].close()
        for buffer in buffers:
            with pytest.raises(ValueError, match="closed"):
                buffer.getpixel((0, 0))
        assert source.tobytes() == pixels


@pytest.fixture(scope="module")
def original_subscript():
    with sailing_pdf.open(
        real_pdf("nasa-geos"), settings=sailing_pdf.Settings(ocr="off")
    ) as document:
        page = document._load(7)
        try:
            bitmap = page.render(scale=3, grayscale=True)
            try:
                with (
                    closing(bitmap.to_pil()) as view,
                    closing(view.crop((60, 840, 99, 1005))) as crop,
                ):
                    source = crop.rotate(270, expand=True, fillcolor=255)
            finally:
                bitmap.close()
        finally:
            page.close()
    try:
        yield source
    finally:
        source.close()


def test_actual_tick_probe_closes_crop_if_thresholding_fails(monkeypatch, original_axis):
    image, axis = original_axis
    # Controlled OCR false-letter metadata over one real tick region. No
    # fabricated PDF or pixels; classification accuracy is not asserted here.
    word = sailing_pdf.Word("I", sailing_pdf.Box(87.5, axis[1], 88.5, axis[1] + 4))
    line = sailing_pdf.TextLine(word.text, word.bbox)
    line.__dict__["words"] = (word,)
    crops = []
    crop = Image.Image.crop

    def captured(*args, **kwargs):
        result = crop(*args, **kwargs)
        crops.append(result)
        return result

    def fail(*args, **kwargs):
        raise OSError("controlled threshold failure")

    monkeypatch.setattr(Image.Image, "crop", captured)
    monkeypatch.setattr(Image.Image, "point", fail)
    with pytest.raises(OSError, match="controlled threshold"):
        axes._tick_strokes(
            image, [line], [axis], 2, 2, dict(probe_pixels=0, limited=False), 1000000, float("inf")
        )
    assert len(crops) == 1
    with pytest.raises(ValueError, match="closed"):
        crops[0].getpixel((0, 0))
    image.getpixel((0, 0))
