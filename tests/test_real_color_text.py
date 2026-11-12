# SPDX-License-Identifier: Apache-2.0
"""Colored raster labels from the unchanged official TEMPO PDF/PPTX pair."""

from contextlib import closing
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import time
import unicodedata

from PIL import Image, ImageOps
import pytest

import sailing_pdf
from sailing_pdf import _ocr, _ocr_color_text as color
from sailing_pdf.paper_columnfix import Box, Glyph, TextLine, Word
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


def normalized(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()


def _lines(rows):
    lines = []
    for row in rows:
        line = TextLine(row["text"], Box(**row["rect"]))
        words = []
        for data in row["words"]:
            word = Word(data["text"], Box(**data["rect"]))
            word.__dict__["confidence"] = data["confidence"]
            words.append(word)
        line.__dict__["words"] = tuple(words)
        lines.append(line)
    return lines


def test_original_color_labels_match_independent_reference(monkeypatch):
    from sailing_pdf import _ocr_light_text

    # Keep this color-only control independent of the separately tested white prose.
    monkeypatch.setattr(_ocr_light_text, "refine_light_text", lambda _page, lines, *_a, **_k: (lines, ()))
    before = json.loads((ROOT / "docs/web-real-tempo-bullets-before.json").read_text())
    reference = json.loads(
        (ROOT / "docs/web-real-tempo-mixed-reference.json").read_text()
    )
    native = json.loads((ROOT / "docs/web-real-paragraph-reference.json").read_text())
    path = cached("web-real-corpus/tempo-paired.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before["input_sha256"]
    calls, frames = [], []
    run = _ocr.run_bounded
    expand = ImageOps.expand

    def expanded(*args, **kwargs):
        image = expand(*args, **kwargs)
        frames.append(image)
        return image

    def recognized(command, payload, **kwargs):
        tiff = payload.startswith((b"II*\0", b"MM\0*"))
        if tiff:
            assert frames
            for frame in frames:
                with pytest.raises(ValueError, match="closed"):
                    frame.getpixel((0, 0))
        result = run(command, payload, **kwargs)
        calls.append(
            dict(
                tiff=tiff,
                code=result[0],
                input_bytes=len(payload),
                tsv=result[1].decode("utf-8-sig", errors="replace"),
            )
        )
        return result

    monkeypatch.setattr(ImageOps, "expand", expanded)
    monkeypatch.setattr(_ocr, "run_bounded", recognized)
    start = time.perf_counter()
    with sailing_pdf.open(
        path,
        settings=sailing_pdf.Settings(ocr="auto", ocr_languages="eng", ocr_timeout=10),
    ) as document:
        page = document[1]
        result = page.extract()
        words = page.get_text("words")
        seconds = time.perf_counter() - start
        assert all(text in result.text for text in reference["poster_blue_lines"])
        native_blocks = [b for b in result.blocks if b.source == "native"]
        assert list(map(normalized, (b.content for b in native_blocks))) == list(
            map(normalized, native["expected_paragraphs"])
        )
        keys = {tuple(w[:5]) for w in before["words"]}
        assert [list(w[:5]) for w in words if tuple(w[:5]) in keys] == [
            w[:5] for w in before["words"]
        ]
        glyphs, chars = page._memo["prepared"]
        assert [
            (g.index, g.char, g.x0, g.y0, g.x1, g.y1, g.upright) for g in glyphs
        ] == [tuple(g) for g in before["glyphs"]]
        assert chars == before["raw_chars"]
        additions = [
            line
            for line in page._memo["ocr_lines"][0]
            if line.text in reference["poster_blue_lines"]
        ]
        assert len(additions) == 2
        x0, y0, x1, y1 = reference["poster_blue_region_source_points"]
        assert all(
            x0 <= word.bbox.x0 < word.bbox.x1 <= x1
            and y0 <= word.bbox.y0 < word.bbox.y1 <= y1
            for line in additions
            for word in line.words
        )
        assert page._memo["ocr_color_text_work"]["accepted"] == 2
        assert "ocr_color_text_restored" in result.diagnostics.warnings
        assert "ocr_low_confidence" in result.diagnostics.warnings
        assert len([c for c in calls if c["code"] == 0]) == 2
        if target := os.environ.get("SAILING_PDF_COLOR_TEXT_EVIDENCE"):
            Path(target).write_text(
                json.dumps(
                    dict(
                        source="tempo-paired-pdf",
                        page=2,
                        input_sha256=before["input_sha256"],
                        text=result.text,
                        words=words,
                        blocks=[
                            dict(text=b.content, source=b.source, rect=b.rect.__dict__)
                            for b in result.blocks
                        ],
                        ocr_lines=[
                            dict(
                                text=l.text,
                                rect=l.bbox.__dict__,
                                words=[
                                    dict(
                                        text=w.text,
                                        rect=w.bbox.__dict__,
                                        confidence=w.confidence,
                                    )
                                    for w in l.words
                                ],
                            )
                            for l in page._memo["ocr_lines"][0]
                        ],
                        warnings=result.diagnostics.warnings,
                        work=page._memo["ocr_color_text_work"],
                        calls=calls,
                        native_source_glyphs_preserved=len(glyphs),
                        native_word_geometry_text_order_preserved=len(before["words"]),
                        source_dpi=page._memo["ocr_source_dpi"],
                        seconds=seconds,
                    ),
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )


@pytest.mark.parametrize("control", ["photo", "neutral"])
def test_actual_photo_and_neutral_pixels_do_not_admit_color_ocr(control):
    path = (
        ROOT
        / "docs/assets"
        / (
            "tempo-page3-color-control.png"
            if control == "photo"
            else "tempo-poster-pdf-original.png"
        )
    )
    with closing(Image.open(path)) as source:
        if control == "neutral":
            with closing(source.convert("L")) as gray:
                image = gray.convert("RGB")
        else:
            image = source.convert("RGB")
        with closing(image):
            original = image.tobytes()
            assert color.find_regions(image, deadline=time.monotonic() + 2) == []
            assert image.tobytes() == original


@pytest.fixture(scope="module")
def original_page():
    before = json.loads((ROOT / "docs/web-real-tempo-bullets-before.json").read_text())
    baseline = json.loads((ROOT / "docs/web-real-tempo-mixed-before.json").read_text())
    with sailing_pdf.open(
        cached("web-real-corpus/tempo-paired.pdf"),
        settings=sailing_pdf.Settings(ocr="off"),
    ) as document:
        page = document._load(1)
        try:
            yield page, [Glyph(*g) for g in before["glyphs"]], baseline
        finally:
            page.close()


@pytest.mark.parametrize("guard", ["expired", "frame_budget", "pixel_budget"])
def test_color_refinement_rejects_resource_limits_before_rendering(
    monkeypatch, original_page, guard
):
    page, glyphs, baseline = original_page
    lines = _lines(baseline["ocr_lines"])

    def forbidden(*_args, **_kwargs):
        raise AssertionError(
            "rejected color refinement allocated pixels or started OCR"
        )

    monkeypatch.setattr(page, "render", forbidden)
    out, warnings = color.refine_color_text(
        page,
        lines,
        (792, 612),
        glyphs,
        baseline["source_dpi"] / 72,
        ["unused", "--psm", "3"],
        run=forbidden,
        settings=sailing_pdf.Settings(),
        env={},
        deadline=time.monotonic() + (-1 if guard == "expired" else 5),
        frame_budget=1 if guard == "frame_budget" else 4,
        pixel_budget=100 if guard == "pixel_budget" else 1000000,
    )
    assert out is lines
    assert warnings == (
        ("ocr_color_text_timeout",)
        if guard == "expired"
        else ("ocr_color_text_limit_exceeded",)
    )


@pytest.mark.parametrize(
    "case", ["disagreement", "already_read", "malformed", "char_budget", "accepted"]
)
def test_color_refinement_requires_agreement_and_does_not_repeat_known_text(
    original_page, case
):
    page, glyphs, baseline = original_page
    after = json.loads((ROOT / "docs/web-real-color-text-after.json").read_text())
    lines = _lines(
        after["ocr_lines"] if case == "already_read" else baseline["ocr_lines"]
    )
    successful = next(c for c in after["calls"] if c["tiff"] and c["code"] == 0)
    reader = csv.DictReader(io.StringIO(successful["tsv"]), delimiter="\t")
    rows = list(reader)
    assert any(r["page_num"] == "2" and r["text"] == "Tropospheric" for r in rows)
    for row in rows:
        if (
            case == "disagreement"
            and row["page_num"] == "2"
            and row["text"] == "Tropospheric"
        ):
            row["text"] = "Xropospheric"
        if case == "malformed" and row["text"] == "Tropospheric":
            row["left"] = ""
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=reader.fieldnames, delimiter="\t")
    writer.writeheader()
    writer.writerows(rows)
    calls = []

    def recognized(*_args, **_kwargs):
        assert case != "already_read", "already read color rows started duplicate OCR"
        calls.append(True)
        return 0, stream.getvalue().encode()

    memo = {}
    usage = {}
    char_limit = sum(
        len(row["text"])
        for row in rows
        if row["level"] == "5" and row["page_num"] == "1"
    )
    settings = (
        sailing_pdf.Settings(max_chars_per_page=char_limit)
        if case == "char_budget"
        else sailing_pdf.Settings()
    )
    out, warnings = color.refine_color_text(
        page,
        lines,
        (792, 612),
        glyphs,
        baseline["source_dpi"] / 72,
        ["unused", "--psm", "3"],
        run=recognized,
        settings=settings,
        env={},
        deadline=time.monotonic() + 5,
        frame_budget=4,
        pixel_budget=2000000,
        memo=memo,
        usage=usage,
    )
    if case == "accepted":
        reference = json.loads(
            (ROOT / "docs/web-real-tempo-mixed-reference.json").read_text()
        )
        assert [line.text for line in out[len(lines) :]] == reference[
            "poster_blue_lines"
        ]
        assert all(a is b for a, b in zip(lines, out))
        assert usage["frames"] == 2 and usage["pixels"] == 750391
        assert memo["ocr_color_text_work"]["compare_work"] <= color.MAX_COMPARE_WORK
    else:
        assert out is lines
    assert calls == ([] if case == "already_read" else [True])
    expected = {
        "disagreement": ("ocr_color_text_uncertain",),
        "already_read": (),
        "malformed": ("ocr_color_text_failed",),
        "char_budget": ("ocr_color_text_limit_exceeded",),
        "accepted": ("ocr_color_text_restored",),
    }
    assert warnings == expected[case]


def test_partial_color_preparation_reserves_pixels_and_closes_frame(
    monkeypatch, original_page
):
    from types import SimpleNamespace

    page, glyphs, baseline = original_page
    lines = _lines(baseline["ocr_lines"])
    clock = {"now": 0}
    frames = []
    monkeypatch.setattr(color, "time", SimpleNamespace(monotonic=lambda: clock["now"]))
    expand = ImageOps.expand

    def expanded(*args, **kwargs):
        image = expand(*args, **kwargs)
        frames.append(image)
        clock["now"] = 2
        return image

    monkeypatch.setattr(ImageOps, "expand", expanded)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("partial expired preparation started OCR")

    usage = {}
    memo = {}
    out, warnings = color.refine_color_text(
        page,
        lines,
        (792, 612),
        glyphs,
        baseline["source_dpi"] / 72,
        ["unused", "--psm", "3"],
        run=forbidden,
        settings=sailing_pdf.Settings(),
        env={},
        deadline=1,
        frame_budget=4,
        pixel_budget=2000000,
        usage=usage,
        memo=memo,
    )
    assert out is lines and warnings == ("ocr_color_text_timeout",)
    assert len(frames) == usage["frames"] == memo["ocr_color_text_work"]["frames"] == 1
    assert memo["ocr_color_text_work"]["frame_pixels"] == 74448
    assert usage["pixels"] >= 74448
    with pytest.raises(ValueError, match="closed"):
        frames[0].getpixel((0, 0))
