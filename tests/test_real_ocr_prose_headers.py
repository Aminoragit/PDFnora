# SPDX-License-Identifier: Apache-2.0
"""Replay frozen real words: ragged prose must not become spanning headers."""

from collections import defaultdict
import hashlib
import json
from pathlib import Path

import sailing_pdf
from sailing_pdf import Box, TextLine, Word, _ocr, _process
from sailing_pdf._human_order import Element, order_elements
from test_web_real import real_pdf

ROOT = Path(__file__).resolve().parents[1]


def snapshot_lines(words):
    groups = defaultdict(list)
    for word in words:
        groups[tuple(word[5:7])].append(word)
    return [
        TextLine(
            " ".join(w[4] for w in group),
            Box(
                min(w[0] for w in group),
                min(w[1] for w in group),
                max(w[2] for w in group),
                max(w[3] for w in group),
            ),
        )
        for group in groups.values()
    ]


def ordered(lines, width, height):
    return order_elements(
        [Element(i, line.bbox, line.text) for i, line in enumerate(lines)], width, height
    )


def test_real_nist_ragged_tails_do_not_turn_body_lines_into_headers():
    report = json.loads((ROOT / "docs/web-real-ocr-visual-nist-before.json").read_text())
    case = report["cases"][0]
    assert (
        case["input_sha256"] == "2274bff0b4707f762948f5277eeb2bc2c008f60d66421dd38209bdd1e72fbf41"
    )
    lines = snapshot_lines(case["evidence"]["words"])
    result = ordered(lines, 396, 633)
    paths = dict(zip(result.keys, result.paths))
    assert result.keys == tuple(range(len(lines)))
    assert not any(path.endswith(".header") for path in result.paths)
    assert paths[0] == paths[1]  # The opening sentence wraps across two lines.
    assert paths[2] == paths[3] == paths[4]  # Access ... accomplished by checking:


def test_real_dinov2_figure_header_and_payload_order_are_preserved():
    source = ROOT / "docs/web-real-hyphen-recovery-after.json"
    control = json.loads((ROOT / "docs/web-real-prose-header-control-before.json").read_text())
    assert hashlib.sha256(source.read_bytes()).hexdigest() == control["snapshot_sha256"]
    case = json.loads(source.read_text())
    assert (
        case["input_sha256"] == "3add205547f3ece5fb1ac7a91720aa9fabf02d9cde29a096643ff022449f3e91"
    )
    result = ordered(snapshot_lines(case["words"]), 612, 792)
    assert result.keys == tuple(control["keys"])
    paths = dict(zip(result.keys, result.paths))
    # The original render shows a diagram with several labels followed by a
    # full-width caption and single-column prose, not two prose columns.
    assert paths[0].endswith(".header")
    assert paths[7].endswith(".header")
    assert paths[8] == paths[9]  # Continuation of the same caption.
    assert not any(paths[key].endswith(".header") for key in range(8, 15))


def test_public_nist_extraction_reuses_frozen_ocr_and_joins_wrapped_prose(monkeypatch):
    case = json.loads((ROOT / "docs/web-real-ocr-visual-nist-before.json").read_text())["cases"][0]
    words = case["evidence"]["words"]
    lines = snapshot_lines(words)
    groups = defaultdict(list)
    for source in words:
        groups[tuple(source[5:7])].append(Word(source[4], Box(*source[:4])))
    for line, group in zip(lines, groups.values()):
        line.__dict__["words"] = tuple(group)

    def forbidden(*args, **kwargs):
        raise AssertionError("Frozen OCR replay started recognition")

    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    monkeypatch.setattr(_process, "run_bounded", forbidden)
    with sailing_pdf.open(
        real_pdf("nist-handbook"), settings=sailing_pdf.Settings(ocr="force", ocr_languages="eng")
    ) as document:
        page = document[40]
        page._memo.update(
            ocr_lines=(lines, 90), human_hints=((), (), ()), ocr_table_groups=[], ocr_source_dpi=100
        )
        result = page.extract()
        blocks = [block.content for block in result.blocks if block.type == "text"]
        assert blocks[0] == lines[0].text + " " + lines[1].text
        assert blocks[1] == " ".join(line.text for line in lines[2:5])
        assert " ".join(line.text for line in lines[5:16]) in blocks
        assert " ".join(line.text for line in lines[26:36]) in blocks
        actual = page.get_text("words")
        assert [tuple(w[:5]) for w in actual] == [tuple(w[:5]) for w in words]
        assert "".join(result.text.split()) == "".join(case["evidence"]["text"].split())
