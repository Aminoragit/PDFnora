# SPDX-License-Identifier: Apache-2.0
"""Preparation deadlines on the unchanged mixed native/raster TEMPO slide."""

import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from PIL import Image
import pytest

import sailing_pdf
from sailing_pdf import _ocr, _ocr_geometry, _ocr_runtime, _ocr_tables
from sailing_pdf import paper_columnfix as core
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def mixed_slide():
    native = json.loads((ROOT / "docs/web-real-tempo-bullets-before.json").read_text())
    original = json.loads((ROOT / "docs/web-real-tempo-mixed-before.json").read_text())
    path = cached("web-real-corpus/tempo-paired.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == native["input_sha256"]
    prepared = ([core.Glyph(*g) for g in native["glyphs"]], native["raw_chars"])
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(1)
        try:
            layout = core._analyze(page, 2, document.settings, prepared=prepared)
            assert layout.markdown == native["markdown"]
            yield page, prepared, layout, original
        finally:
            page.close()


@pytest.mark.parametrize(
    "phase",
    ["entry", "runtime", "scale", "render", "skew", "hints", "encode", "normal"],
)
def test_real_mixed_page_checks_deadline_between_preparation_stages(
    monkeypatch, mixed_slide, phase
):
    page, prepared, layout, original = mixed_slide
    clock = {"now": 2 if phase == "entry" else 0}
    memo = {"ocr_has_images": True}
    if phase != "normal":
        memo["ocr_deadline"] = 1
    settings = sailing_pdf.Settings(
        ocr="auto", ocr_languages="eng", ocr_timeout=10, ocr_refine=False
    )
    stages, views, images, bitmaps, closes, runs = [], [], [], [], [], []
    monkeypatch.setattr(_ocr, "time", SimpleNamespace(monotonic=lambda: clock["now"]))

    def entered(name, normal_time):
        assert clock["now"] < memo.get("ocr_deadline", 10), (
            f"expired preparation reached {name}"
        )
        stages.append(name)
        clock["now"] = 2 if phase == name else normal_time

    def command(_settings):
        entered("runtime", 0.1)
        return ["unused-ocr"]

    monkeypatch.setattr(_ocr_runtime, "command", command)
    scan = _ocr._scan_scale

    def scan_scale(*args, **kwargs):
        result = scan(*args, **kwargs)
        entered("scale", 0.2)
        return result

    monkeypatch.setattr(_ocr, "_scan_scale", scan_scale)
    render = page.render

    def rendered(*args, **kwargs):
        assert clock["now"] < memo.get("ocr_deadline", 10), (
            "expired call rendered PDF pixels"
        )
        result = render(*args, **kwargs)
        bitmaps.append(result)
        entered("render", 0.3)
        return result

    monkeypatch.setattr(page, "render", rendered)
    close, to_pil = core.pdfium.PdfBitmap.close, core.pdfium.PdfBitmap.to_pil

    def closed(bitmap, *args, **kwargs):
        closes.append(id(bitmap))
        return close(bitmap, *args, **kwargs)

    def view(bitmap, *args, **kwargs):
        assert clock["now"] < memo.get("ocr_deadline", 10), (
            "expired render copied a bitmap view"
        )
        result = to_pil(bitmap, *args, **kwargs)
        views.append(result)
        return result

    monkeypatch.setattr(core.pdfium.PdfBitmap, "close", closed)
    monkeypatch.setattr(core.pdfium.PdfBitmap, "to_pil", view)
    copy = Image.Image.copy

    def copied(image, *args, **kwargs):
        result = copy(image, *args, **kwargs)
        if sys._getframe(1).f_code.co_name == "recover":
            images.append(result)
        return result

    monkeypatch.setattr(Image.Image, "copy", copied)
    skew = _ocr_geometry.skew_angle

    def skew_angle(*args, **kwargs):
        assert clock["now"] < memo.get("ocr_deadline", 10)
        result = skew(*args, **kwargs)
        entered("skew", 0.4)
        return result

    monkeypatch.setattr(_ocr_geometry, "skew_angle", skew_angle)
    hints = _ocr._layout_hints

    def layout_hints(*args, **kwargs):
        result = hints(*args, **kwargs)
        entered("hints", 0.5)
        return result

    monkeypatch.setattr(_ocr, "_layout_hints", layout_hints)
    rules = _ocr_tables.raster_rules

    def raster_rules(*args, **kwargs):
        assert clock["now"] < memo.get("ocr_deadline", 10), (
            "expired hints continued table preparation"
        )
        return rules(*args, **kwargs)

    monkeypatch.setattr(_ocr_tables, "raster_rules", raster_rules)
    recognition_input = _ocr._recognition_input

    def encoded(*args, **kwargs):
        assert clock["now"] < memo.get("ocr_deadline", 10), (
            "expired geometry started image encoding"
        )
        result = recognition_input(*args, **kwargs)
        entered("encode", 0.6)
        return result

    monkeypatch.setattr(_ocr, "_recognition_input", encoded)

    def recognize(_command, payload, **kwargs):
        assert phase == "normal", "expired preparation started a model"
        runs.append(True)
        assert kwargs["timeout"] == pytest.approx(9.4)
        assert len(payload) == original["calls"][0]["input_bytes"]
        return 0, original["calls"][0]["tsv"].encode()

    monkeypatch.setattr(_ocr, "run_bounded", recognize)
    result = _ocr.recover(page, layout, prepared[0], settings, memo)
    if phase == "normal":
        from sailing_pdf._native_code import preserve
        from sailing_pdf._native_paragraphs import repair

        result = repair(
            preserve(result, memo), (792, 612), chars=prepared[1], memo=memo
        )
        assert [p.text for p in result.paragraphs] == [
            b["text"] for b in original["blocks"] if b["type"] == "text"
        ]
        assert runs == [True] and memo["ocr_deadline"] == 10
    else:
        assert not runs and memo["ocr_failure"] == "ocr_timeout"
        assert result.paragraphs is layout.paragraphs and result.lines is layout.lines
        assert result.markdown == layout.markdown
        assert "ocr_timeout" in result.warnings
    for bitmap in bitmaps:
        assert closes.count(id(bitmap)) == 1
    for owned in [*views, *images]:
        with pytest.raises(ValueError, match="closed"):
            owned.getpixel((0, 0))


@pytest.mark.parametrize("retry", ["rotation", "despeckle"])
def test_optional_preparation_timeout_keeps_the_original_real_ocr(
    monkeypatch, mixed_slide, retry
):
    from sailing_pdf import _ocr_refine
    from sailing_pdf._native_code import preserve
    from sailing_pdf._native_paragraphs import repair

    page, prepared, layout, original = mixed_slide
    clock = {"now": 0}
    monkeypatch.setattr(_ocr, "time", SimpleNamespace(monotonic=lambda: clock["now"]))
    monkeypatch.setattr(_ocr_runtime, "command", lambda *_args: ["unused-ocr"])
    recognize_input = _ocr._recognition_input
    inputs, runs, owned = [], [], []

    def encoded(*args, **kwargs):
        inputs.append(True)
        if len(inputs) == 2:
            clock["now"] = 11
        return recognize_input(*args, **kwargs)

    monkeypatch.setattr(_ocr, "_recognition_input", encoded)
    if retry == "rotation":
        monkeypatch.setattr(_ocr, "_non_horizontal", lambda *_args: True)
        skew = _ocr_geometry.skew_angle
        monkeypatch.setattr(
            _ocr_geometry,
            "skew_angle",
            lambda *args, **kwargs: (
                (90, 2) if kwargs.get("sideways") else skew(*args, **kwargs)
            ),
        )
        rotate = _ocr_geometry.rotate

        def rotated(*args, **kwargs):
            result = rotate(*args, **kwargs)
            owned.append(result[0])
            return result

        monkeypatch.setattr(_ocr_geometry, "rotate", rotated)
    else:

        def cleaned(image, _protected):
            result = image.copy()
            owned.append(result)
            return result

        monkeypatch.setattr(_ocr_geometry, "despeckle", cleaned)

    def recognized(*_args, **_kwargs):
        runs.append(True)
        assert len(runs) == 1, "expired optional preparation started another model"
        return 0, original["calls"][0]["tsv"].encode()

    monkeypatch.setattr(_ocr, "run_bounded", recognized)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("expired optional preparation began word refinement")

    monkeypatch.setattr(_ocr_refine, "refine_words", forbidden)
    memo = {"ocr_has_images": True}
    settings = sailing_pdf.Settings(ocr="auto", ocr_languages="eng", ocr_timeout=10)
    result = _ocr.recover(page, layout, prepared[0], settings, memo)
    result = repair(preserve(result, memo), (792, 612), chars=prepared[1], memo=memo)
    assert [p.text for p in result.paragraphs] == [
        b["text"] for b in original["blocks"] if b["type"] == "text"
    ]
    assert runs == [True] and len(inputs) == 2 and "ocr_failure" not in memo
    assert "ocr_applied" in result.warnings
    assert (
        "ocr_geometry_timeout" if retry == "rotation" else "ocr_despeckle_timeout"
    ) in result.warnings
    assert "ocr_refinement_timeout" in result.warnings
    for image in owned:
        with pytest.raises(ValueError, match="closed"):
            image.getpixel((0, 0))
