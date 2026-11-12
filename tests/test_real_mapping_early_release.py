# SPDX-License-Identifier: Apache-2.0
"""Encoded native OCR crops need geometry, not live pixels, during recognition."""

from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageOps
import pytest

import sailing_pdf
from sailing_pdf import _native_mapping as mapping, _ocr_regions, _ocr_runtime, _process
from sailing_pdf.paper_columnfix import Glyph
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def original_word():
    source = json.loads((ROOT / "docs/web-real-tempo-prose-before.json").read_text())
    path = cached("web-real-corpus/tempo-paired.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["input_sha256"]
    prepared = ([Glyph(*g) for g in source["glyphs"]], source["raw_chars"])
    group = next(
        group
        for group in mapping._candidates(prepared[0])
        if "".join(g.char for g in group) == "DescripFon"
    )
    replay = json.loads(
        (ROOT / "docs/web-real-tempo-prose-auto-probe.json").read_text()
    )
    checks = [row for row in replay["checks"] if row["native"] == "DescripFon"]
    assert len(checks) == 2
    assert all(row["recognized"] == "Description" for row in checks)
    settings = sailing_pdf.Settings(ocr="auto", ocr_languages="eng")
    with sailing_pdf.open(path, settings=settings) as document:
        page = document._load(22)
        try:
            yield page, prepared, group, checks, settings
        finally:
            page.close()


@pytest.mark.parametrize("outcome", ["success", "timeout", "fallback"])
def test_encoded_original_word_releases_pixels_before_recognition(
    monkeypatch, original_word, outcome
):
    page, prepared, group, checks, settings = original_word
    frames, sizes, modes, calls = [], [], [], []
    expand = ImageOps.expand

    def captured_expand(*args, **kwargs):
        frame = expand(*args, **kwargs)
        frames.append(frame)
        sizes.append(frame.size)
        modes.append(frame.mode)
        return frame

    monkeypatch.setattr(ImageOps, "expand", captured_expand)
    # Select the actual word whose old model output is independently frozen.
    monkeypatch.setattr(mapping, "_candidates", lambda *_args: [group])
    monkeypatch.setattr(mapping, "_initial_candidates", lambda *_args: [])
    monkeypatch.setattr(_ocr_runtime, "command", lambda *_args: (
        ["unused-ocr", "native-adapter.py"] if outcome == "fallback" else ["unused-ocr"]
    ))
    monkeypatch.setattr(_ocr_runtime, "external_command", lambda: ["unused-fallback"])
    monkeypatch.setattr(_ocr_runtime, "native_unavailable", lambda: None)

    def recognize(command, payload, **_kwargs):
        calls.append(command[0])
        assert len(frames) == 2
        for frame in frames:
            with pytest.raises(ValueError, match="closed"):
                frame.getpixel((0, 0))
        with closing(Image.open(io.BytesIO(payload))) as encoded:
            assert encoded.n_frames == 2
            for index, expected in enumerate(sizes):
                encoded.seek(index)
                assert encoded.size == expected
                encoded.load()
        if outcome == "timeout":
            raise TimeoutError
        return (77 if outcome == "fallback" and len(calls) == 1 else 0), b""

    def replay_words(_data, geometry, _settings):
        assert [frame.size for frame in geometry] == sizes
        assert all(not isinstance(frame, Image.Image) for frame in geometry)
        return {
            i: [SimpleNamespace(**word) for word in check["words"]]
            for i, check in enumerate(checks)
        }

    monkeypatch.setattr(_process, "run_bounded", recognize)
    monkeypatch.setattr(_ocr_regions, "_frame_words", replay_words)
    memo = {}
    revised = mapping.repair(page, prepared, settings, memo)
    assert calls == (
        ["unused-ocr", "unused-fallback"] if outcome == "fallback" else ["unused-ocr"]
    )
    for frame in frames:
        with pytest.raises(ValueError, match="closed"):
            frame.getpixel((0, 0))
    if outcome == "timeout":
        assert revised is prepared
        assert memo["native_mapping_warnings"] == ("native_mapping_timeout",)
    else:
        assert [g.index for g in revised[0]] == [g.index for g in prepared[0]]
        assert [g.bbox for g in revised[0]] == [g.bbox for g in prepared[0]]
        assert next(g.char for g in revised[0] if g.index == 99) == "ti"
        assert memo["native_mapping_indices"] == frozenset({99})
        assert memo["native_mapping_warnings"] == ("native_mapping_refined",)
    if target := os.environ.get("SAILING_PDF_MAPPING_RELEASE_EVIDENCE"):
        evidence = dict(
            source="tempo-paired-pdf",
            page=23,
            word="DescripFon",
            outcome=outcome,
            frame_sizes=sizes,
            frame_modes=modes,
            encoded_frames=2,
            live_frame_pixel_buffers_at_each_model_call=0,
            prepared_frame_pixels=sum(w * h for w, h in sizes),
            external_model_invocations=0,
            frozen_original_ocr_replay=True,
            calls=calls,
            warnings=memo["native_mapping_warnings"],
            original_geometry_preserved=outcome != "timeout",
        )
        path = Path(target)
        path.with_name(path.stem + "-" + outcome + path.suffix).write_text(
            json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
        )
