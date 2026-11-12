# SPDX-License-Identifier: Apache-2.0
"""PNG memory streams on unchanged pixels of the official paired TEMPO image."""

from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import sys

from PIL import Image
import pytest

import sailing_pdf
from sailing_pdf import document as facade, extraction
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def original():
    evidence = json.loads(
        (ROOT / "docs/web-real-poster-image-evidence.json").read_text()
    )["images"][0]
    path = ROOT / "docs/assets/tempo-poster-pdf-original.png"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == evidence["png_sha256"]
    with closing(Image.open(path)) as source:
        image = source.convert("RGB")
    try:
        assert (
            hashlib.sha256(image.tobytes()).hexdigest() == evidence["rgb_pixels_sha256"]
        )
        yield image, evidence
    finally:
        image.close()


def _streams(monkeypatch, module):
    base = io.BytesIO
    streams = []

    class Tracked(base):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            if sys._getframe(1).f_globals is module.__dict__:
                streams.append(self)

    monkeypatch.setattr(module.io, "BytesIO", Tracked)
    return streams


@pytest.mark.parametrize("failure", ["write", "encode", "normal"])
def test_actual_png_queue_closes_stream_and_transferred_image(
    monkeypatch, tmp_path, original, failure
):
    source, evidence = original
    streams = _streams(monkeypatch, extraction)
    save = Image.Image.save
    if failure == "encode":

        def failed_save(image, *args, **kwargs):
            save(image, *args, **kwargs)
            raise OSError("injected after actual PNG encoding")

        monkeypatch.setattr(Image.Image, "save", failed_save)
    assets = extraction._Assets(tmp_path, sailing_pdf.Settings(ocr="off"))
    if failure == "write":

        def failed_write(*_args):
            raise OSError("injected PNG destination write failure")

        monkeypatch.setattr(assets, "write", failed_write)
    transferred = source.copy()
    assets.png(transferred, "page-0001.png")
    if failure == "normal":
        assets.finish()
    else:
        with pytest.raises(OSError, match="injected"):
            assets.finish()
    assert len(streams) == 1 and streams[0].closed
    with pytest.raises(ValueError, match="closed"):
        transferred.getpixel((0, 0))
    assert hashlib.sha256(source.tobytes()).hexdigest() == evidence["rgb_pixels_sha256"]
    if failure == "normal":
        with closing(Image.open(tmp_path / "page-0001.png")) as image:
            assert image.size == tuple(evidence["size"])
            assert (
                hashlib.sha256(image.tobytes()).hexdigest()
                == evidence["rgb_pixels_sha256"]
            )


@pytest.mark.parametrize("failure", [True, False])
def test_actual_pixmap_encoding_closes_stream_and_keeps_caller_pixels(
    monkeypatch, original, failure
):
    source, evidence = original
    streams = _streams(monkeypatch, facade)
    save = Image.Image.save
    if failure:

        def failed_save(image, *args, **kwargs):
            save(image, *args, **kwargs)
            raise OSError("injected after actual pixmap encoding")

        monkeypatch.setattr(Image.Image, "save", failed_save)
    with facade.Pixmap(source.copy()) as pixmap:
        if failure:
            with pytest.raises(OSError, match="injected"):
                pixmap.tobytes()
        else:
            payload = pixmap.tobytes()
            with closing(Image.open(io.BytesIO(payload))) as decoded:
                assert decoded.size == tuple(evidence["size"])
                assert (
                    hashlib.sha256(decoded.tobytes()).hexdigest()
                    == evidence["rgb_pixels_sha256"]
                )
        assert len(streams) == 1 and streams[0].closed
        with closing(pixmap.to_pil()) as detached:
            assert (
                hashlib.sha256(detached.tobytes()).hexdigest()
                == evidence["rgb_pixels_sha256"]
            )


def test_real_pdf_pixmap_remains_usable_after_native_document_closes(monkeypatch):
    source = json.loads((ROOT / "docs/web-real-korean-list-before.json").read_text())
    path = cached("web-real-corpus", source["source"]["filename"])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["source"]["sha256"]
    streams = _streams(monkeypatch, facade)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        pixmap = document[112].get_pixmap(dpi=72)
    try:
        with closing(pixmap.to_pil()) as detached:
            expected = hashlib.sha256(detached.tobytes()).hexdigest()
            payload = pixmap.tobytes()
            assert len(streams) == 1 and streams[0].closed
            pixmap.close()
            assert hashlib.sha256(detached.tobytes()).hexdigest() == expected
            with closing(Image.open(io.BytesIO(payload))) as decoded:
                assert decoded.size == detached.size
                assert hashlib.sha256(decoded.tobytes()).hexdigest() == expected
            if target := os.environ.get("SAILING_PDF_PNG_STREAM_EVIDENCE"):
                Path(target).write_text(
                    json.dumps(
                        dict(
                            source_sha256=source["source"]["sha256"],
                            page=113,
                            dpi=72,
                            size=detached.size,
                            mode=detached.mode,
                            pixels_sha256=expected,
                            png_bytes=len(payload),
                            encoding_stream_closed=True,
                            detached_image_and_png_survive_document_and_pixmap_close=True,
                        ),
                        indent=2,
                    )
                    + "\n",
                    encoding="utf-8",
                )
    finally:
        pixmap.close()
