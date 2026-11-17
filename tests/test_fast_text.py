# SPDX-License-Identifier: Apache-2.0
"""extract_text / get_text("raw"): page text in content order, with the usual limits."""
import pytest

import sailing_pdf
from builders import paper


def test_plain_text_matches_page_raw_text_and_keeps_limits(tmp_path):
    path = paper(tmp_path / "paper.pdf", pages=2)
    texts = sailing_pdf.extract_text(path)
    with sailing_pdf.open(path) as document:
        assert texts == [page.get_text("raw") for page in document]
        sorted_words = set(document[0].get_text().split())
    assert len(texts) == 2 and all(texts)
    assert set(texts[0].split()) == sorted_words  # same words, PDF order instead of reading order
    assert sailing_pdf.extract_text(path.read_bytes()) == texts
    with pytest.raises(ValueError, match="^output_limit_exceeded$"):
        sailing_pdf.extract_text(path, settings=sailing_pdf.Settings(max_output_chars=len(texts[0])))
