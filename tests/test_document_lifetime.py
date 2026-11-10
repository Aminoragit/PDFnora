# SPDX-License-Identifier: Apache-2.0
"""Input ownership after closing an unchanged published slide PDF."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import weakref

import pytest

import sailing_pdf
from sailing_pdf.paper_columnfix import _map_file


@pytest.fixture
def original():
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / "docs/web-real-corpus.json").read_text(encoding="utf-8"))
    source = next(s for s in manifest["sources"] if s["id"] == "tempo-paired-pdf")
    path = root / ".venv/web-real-corpus" / source["filename"]
    if not path.is_file():
        pytest.skip("Published original is not cached")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]
    return path


@pytest.mark.parametrize("kind", ["bytes", "mapped"])
def test_closed_document_releases_input_and_page_checks(original, kind):
    source = original.read_bytes() if kind == "bytes" else _map_file(original)
    if kind == "mapped" and isinstance(source, Path):
        pytest.skip("Memory mapping is unavailable")
    reference = weakref.ref(source) if kind == "mapped" else None
    document = sailing_pdf.open(source, settings=sailing_pdf.Settings(ocr="off"))
    del source
    try:
        page = document[0]
        assert page.rect.width > 0
        page_reference = weakref.ref(page)
        del page
        assert page_reference() is None  # The document does not retain Page caches.
        assert document._loader._flat
        if reference is not None:
            assert reference() is not None  # Native input must stay alive until close.
    finally:
        document.close()
    document.close()  # Closing remains idempotent.
    assert document._source is None
    assert document._loader._source is None
    assert document._loader._password == ""
    assert document._loader._flat == {}
    if reference is not None:
        assert reference() is None
    with pytest.raises(ValueError, match="document_closed"):
        document[0]


def test_scratch_close_failure_still_releases_main_input(original):
    document = sailing_pdf.open(original.read_bytes(), settings=sailing_pdf.Settings(ocr="off"))

    class FailedScratch:
        calls = 0

        def close(self):
            self.calls += 1
            raise RuntimeError("injected scratch close failure")

    scratch = FailedScratch()
    document._loader._scratch = scratch
    with pytest.raises(RuntimeError, match="injected scratch close failure"):
        document.close()
    assert document._pdf.raw is None
    assert document._source is None
    assert document._loader._source is None
    assert document._loader._scratch is None
    document.close()
    assert scratch.calls == 1
