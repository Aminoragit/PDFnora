# SPDX-License-Identifier: Apache-2.0
"""One real Form-containing diagram against an independent PDF content reader."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PIL import Image
import pytest

import sailing_pdf
from sailing_pdf import extraction

ROOT = Path(__file__).resolve().parents[1]


def test_original_form_image_placements_match_independent_content_stream(tmp_path):
    source = json.loads(
        (ROOT / "docs/web-real-nested-images-corpus.json").read_text(encoding="utf-8")
    )["sources"][0]
    reference = json.loads(
        (ROOT / "docs/web-real-nested-image-reference.json").read_text(encoding="utf-8")
    )
    path = ROOT / ".venv/web-real-corpus" / source["filename"]
    if not path.is_file():
        pytest.skip("Published original is not cached")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]
    assert reference["input_sha256"] == source["sha256"]
    assert len(reference["images"]) == 26
    assert all(len(i["path"]) == 2 for i in reference["images"])
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        assets = extraction._Assets(tmp_path, document.settings)
        try:
            result = extraction.extract_page(
                document, 3, assets=assets, extract_images=True, tables=False
            )
            assets.finish()
        finally:
            assets.finish(raise_errors=False)
    images = [b for b in result.blocks if b.type == "image"]
    assert len(images) == 26
    assert "image_object_limit_exceeded" not in result.diagnostics.warnings
    assert "image_extraction_failed" not in result.diagnostics.warnings
    remaining = list(reference["images"])
    for block in images:
        actual = (block.rect.x0, block.rect.y0, block.rect.x1, block.rect.y1)
        expected = min(
            remaining, key=lambda item: max(abs(a - b) for a, b in zip(actual, item["box"]))
        )
        assert max(abs(a - b) for a, b in zip(actual, expected["box"])) < 0.001
        remaining.remove(expected)
    assert not remaining
    for name in {b.image_path for b in images}:
        with Image.open(tmp_path / name) as image:
            image.load()
            assert image.format == "PNG"
