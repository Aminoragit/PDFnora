# SPDX-License-Identifier: Apache-2.0
"""Guard size-only joining with real OCR boxes and controlled metadata faults."""

from collections import defaultdict
from dataclasses import replace
import json
from pathlib import Path

import pytest

from sailing_pdf import Box, Settings, Word
from sailing_pdf._ocr_paragraphs import rejoin_ink_size_boundaries
from sailing_pdf.paper_columnfix import paragraph_blocks
from test_real_ocr_prose_headers import snapshot_lines


@pytest.mark.parametrize(
    "case", ["larger_type", "vertical_gap", "mixed_source", "insufficient_words"]
)
def test_real_ocr_size_boundary_requires_matching_supported_word_heights(case):
    root = Path(__file__).resolve().parents[1]
    source = json.loads((root / "docs/web-real-ocr-visual-nist-before.json").read_text())["cases"][
        0
    ]
    assert (
        source["input_sha256"] == "2274bff0b4707f762948f5277eeb2bc2c008f60d66421dd38209bdd1e72fbf41"
    )
    raw = source["evidence"]["words"]
    groups = defaultdict(list)
    for item in raw:
        groups[tuple(item[5:7])].append(Word(item[4], Box(*item[:4])))
    lines = snapshot_lines(raw)
    for line, words in zip(lines, groups.values()):
        line.__dict__["words"] = tuple(words)
    last, first = lines[9:11]
    original = [(w.text, w.bbox) for line in (last, first) for w in line.words]
    scale = 1.5 if case == "larger_type" else 1
    shift = 20 if case == "vertical_gap" else 0

    def transform(box):
        x, y = first.bbox.x0, first.bbox.y0
        return Box(
            x + (box.x0 - x) * scale,
            y + (box.y0 - y) * scale + shift,
            x + (box.x1 - x) * scale,
            y + (box.y1 - y) * scale + shift,
        )

    if case in ("larger_type", "vertical_gap"):
        revised = replace(first, bbox=transform(first.bbox))
        revised.__dict__["words"] = tuple(Word(w.text, transform(w.bbox)) for w in first.words)
        pair = [last, revised]
    elif case == "insufficient_words":
        revised = replace(first)
        revised.__dict__["words"] = (first.words[0],)
        pair = [last, revised]
    else:
        pair = [last, first]
    blocks = paragraph_blocks(pair, Settings())
    assert len(blocks) == 2
    ids = {id(pair[0])} if case == "mixed_source" else {id(line) for line in pair}
    result = rejoin_ink_size_boundaries(blocks, Settings(), ids)
    assert len(result) == 2
    assert all(actual is expected for actual, expected in zip(result, blocks))
    assert [(w.text, w.bbox) for line in (last, first) for w in line.words] == original
