# SPDX-License-Identifier: Apache-2.0
"""Conservative paragraph repair for OCR ink boxes, without re-recognition."""

from __future__ import annotations

import re

from .paper_columnfix import Paragraph, median, union_box


def _ascender_height(line):
    """Compare Latin words with tall letters and without descending strokes.

    A whole line's ink height changes when its last descender disappears, even
    with the same type size. Require at least two comparable word boxes rather
    than treating that one line extremum as font metadata.
    """
    heights = []
    for word in line.words:
        text = word.text.strip(".,:;!?()[]{}'\"“”‘’")
        if (
            len(text) >= 2
            and text.isascii()
            and text.isalpha()
            and not any(char in "gjpqy" for char in text)
            and any(char in "bdfhklt" or char.isupper() for char in text)
            and word.bbox.height > 0
        ):
            heights.append(word.bbox.height)
    return median(heights) if len(heights) >= 2 else None


def rejoin_ink_size_boundaries(blocks, settings, ocr_ids):
    """Undo a size-only break only with matching OCR word-height evidence.

    Keep source ownership, real gaps, indentation, punctuation and numbered
    headings as separate boundaries. Native glyph type-size logic is untouched.
    """
    if len(blocks) < 2:
        return blocks
    normal_gap = max(
        3.0,
        median([max(2.0, line.bbox.height) for block in blocks for line in block.lines])
        * settings.paragraph_gap_factor,
    )
    groups = [[blocks[0]]]
    for block in blocks[1:]:
        previous = groups[-1][-1]
        last, first = previous.lines[-1], block.lines[0]
        smaller = min(last.bbox.height, first.bbox.height)
        candidate = (
            id(last) in ocr_ids
            and id(first) in ocr_ids
            and len(last.text) > 3
            and len(first.text) > 3
            and abs(last.bbox.height - first.bbox.height) > smaller * 0.25
            and 0 <= first.bbox.y0 - last.bbox.y1 <= normal_gap
            and first.bbox.x0 - last.bbox.x0 <= smaller * 0.75
            and not last.text.rstrip().endswith((".", "!", "?", ":", ";"))
            and not re.match(r"^\d+(?:\.\d+)*\.?\s+[A-Z]", first.text)
        )
        if candidate:
            before, after = _ascender_height(last), _ascender_height(first)
            if (
                before is not None
                and after is not None
                and abs(before - after) <= min(before, after) * 0.15
            ):
                groups[-1].append(block)
                continue
        groups.append([block])
    result = []
    for group in groups:
        if len(group) == 1:
            result.append(group[0])
            continue
        # Accumulate once: repeatedly extending a merged string/tuple would
        # copy the whole paragraph at every size boundary on adversarial input.
        parts = [group[0].text]
        for previous, block in zip(group, group[1:]):
            parts.append("" if previous.text.endswith("-") and block.text[:1].islower() else " ")
            parts.append(block.text)
        result.append(
            Paragraph(
                "".join(parts),
                union_box([block.bbox for block in group]),
                tuple(line for block in group for line in block.lines),
            )
        )
    return result
