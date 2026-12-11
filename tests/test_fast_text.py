# SPDX-License-Identifier: Apache-2.0
"""extract_text / get_text("raw"): page text in content order, with the usual limits."""
import pytest

import pdfnora
from builders import paper


def test_plain_text_matches_page_raw_text_and_keeps_limits(tmp_path):
    path = paper(tmp_path / "paper.pdf", pages=2)
    texts = pdfnora.extract_text(path)
    with pdfnora.open(path) as document:
        assert texts == [page.get_text("raw") for page in document]
        sorted_words = set(document[0].get_text().split())
    assert len(texts) == 2 and all(texts)
    assert set(texts[0].split()) == sorted_words  # same words, PDF order instead of reading order
    assert pdfnora.extract_text(path.read_bytes()) == texts
    with pytest.raises(ValueError, match="^output_limit_exceeded$"):
        pdfnora.extract_text(path, settings=pdfnora.Settings(max_output_chars=len(texts[0])))
