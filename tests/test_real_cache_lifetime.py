# SPDX-License-Identifier: Apache-2.0
"""Concurrent lookups and interrupted analysis retain no mapped PDF after close."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import threading
import weakref

import pytest
import sailing_pdf
from sailing_pdf import document as facade
from sailing_pdf.paper_columnfix import _map_file
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def original():
    path = cached("web-real-corpus/tempo-paired.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "628567964c4cec8c36fc1fe2a9d10de6321b9a7dbaffd9563bdea7a03caccee7"
    )
    return path


def _expected():
    return json.loads(
        (ROOT / "docs/web-real-worker-result-reference.json").read_text(encoding="utf-8")
    )["result"]["pages"][0]


def _compare(result):
    actual = json.loads(json.dumps(result.to_dict()))
    actual["number"] = 1
    assert actual == _expected()


def test_concurrent_formats_share_one_analysis_and_release_mapped_input(original, monkeypatch):
    source = _map_file(original)
    assert not isinstance(source, Path), "Selected host must support mapped input"
    reference = weakref.ref(source)
    document = sailing_pdf.open(source, settings=sailing_pdf.Settings(ocr="off"))
    del source
    try:
        page = document[22]
        analyze = facade.extract_page
        analyses = []

        def counted(*args, **kwargs):
            analyses.append(True)
            return analyze(*args, **kwargs)

        monkeypatch.setattr(facade, "extract_page", counted)
        start = threading.Barrier(2)

        def lookup(kind):
            start.wait(timeout=5)
            return page.extract() if kind == "result" else page.get_text("words")

        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(lookup, "result")
            b = pool.submit(lookup, "words")
            result, words = a.result(timeout=5), b.result(timeout=5)
        _compare(result)
        assert words == page.get_text("words") and len(analyses) == 1
        # Returned word lists are detached from the memo and from each other.
        words.clear()
        assert page.get_text("words")
        document.close()
        assert reference() is None
        assert document._pdf.raw is None and document._loader._source is None
        # Keeping both Page and its result alive does not keep the mapped input.
        _compare(result)
        with pytest.raises(ValueError, match="^document_closed$"):
            page.extract()
    finally:
        document.close()


def test_failed_analysis_can_retry_without_publishing_partial_result(original, monkeypatch):
    analyze = facade.extract_page
    calls = []

    def interrupted(*args, **kwargs):
        result = analyze(*args, **kwargs)
        calls.append(True)
        if len(calls) == 1:
            raise RuntimeError("injected failure after analysis")
        return result

    monkeypatch.setattr(facade, "extract_page", interrupted)
    with sailing_pdf.open(original, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[22]
        with pytest.raises(RuntimeError, match="^injected failure after analysis$"):
            page.extract()
        assert page._memo["results"] == {}
        assert page._memo["prepared"] and page._memo["tables"]
        result = page.extract()
        _compare(result)
        assert page.extract() is result and len(calls) == 2
        assert page.get_text("words")
