# SPDX-License-Identifier: Apache-2.0
"""Cache identity and input ownership on one pinned published table page."""

from dataclasses import FrozenInstanceError, replace
import hashlib
import json
from pathlib import Path

import pytest
import sailing_pdf
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def source():
    path = cached("web-real-corpus/tempo-paired.pdf")
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == (
        "628567964c4cec8c36fc1fe2a9d10de6321b9a7dbaffd9563bdea7a03caccee7"
    )
    return data


def test_warm_cache_cannot_change_page_identity_or_document_settings(source, monkeypatch):
    settings = sailing_pdf.Settings(ocr="off")
    with sailing_pdf.open(source, settings=settings) as document:
        page = document[22]
        first = page.extract()

        def forbidden(*_args, **_kwargs):
            raise AssertionError("a read-only identity check loaded another page")

        monkeypatch.setattr(document, "_load", forbidden)
        with pytest.raises(AttributeError):
            document.settings = replace(settings, ocr="force")
        with pytest.raises(AttributeError):
            page.number = 1
        with pytest.raises(FrozenInstanceError):
            document.settings.ocr = "force"
        assert document.settings is settings and page.number == 22
        assert page.extract() is first and first.number == 23
        assert page.get_text() == first.text
        assert page.find_tables()[0].rows == next(b.rows for b in first.blocks if b.type == "table")


def test_mutable_caller_buffer_is_snapshot_before_cache_analysis(source):
    buffer = bytearray(source)
    expected = json.loads(
        (ROOT / "docs/web-real-worker-result-reference.json").read_text(encoding="utf-8")
    )["result"]["pages"][0]
    with sailing_pdf.open(buffer, settings=sailing_pdf.Settings(ocr="off")) as document:
        buffer[:] = b"\x00" * len(buffer)
        page = document[22]
        result = page.extract()
        actual = json.loads(json.dumps(result.to_dict()))
        actual["number"] = 1  # Frozen worker reference contains this page alone.
        assert actual == expected
        assert page.extract() is result


def test_warm_cache_validates_format_and_document_lifetime(source, monkeypatch):
    document = sailing_pdf.open(source, settings=sailing_pdf.Settings(ocr="off"))
    try:
        page = document[22]
        result = page.extract()
        words = page.get_text("words")
        tables = page.find_tables()
        assert words and tables

        def forbidden(*_args, **_kwargs):
            raise AssertionError("a cached/closed lookup loaded a native page")

        monkeypatch.setattr(document._loader, "load", forbidden)
        with pytest.raises(ValueError, match="^invalid_text_format$"):
            page.get_text("html")
        assert page.extract() is result
        document.close()
        for call in (
            page.extract, page.get_text, lambda: page.get_text("dict"),
            lambda: page.get_text("words"), lambda: page.get_text("blocks"),
            page.find_tables, page.get_pixmap, lambda: page.rect, lambda: page.rotation,
        ):
            with pytest.raises(ValueError, match="^document_closed$"):
                call()
    finally:
        document.close()
