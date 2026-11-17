# SPDX-License-Identifier: Apache-2.0
"""Region cut pruning and reuse must not change results: compared with the code they replaced.

``reference_cut`` is a verbatim copy of ``_native_regions.cut`` at git 76f20b2,
with module names qualified.
"""
from __future__ import annotations

import pytest

import sailing_pdf
from sailing_pdf import _native_regions as regions
from sailing_pdf.paper_columnfix import median
from test_perf_equivalence import real_pdf


def reference_cut(lines, accept, *, headings=False, heading_share=.68, guides=()) :
    """Line groups in reading order, or None when no vertical cut is accepted.

    A region is cut at the widest vertical whitespace gap of its line boxes when
    ``accept(left, right)`` holds (left side first), otherwise at its widest
    horizontal gap (upper side first). Regions with no accepted vertical cut below
    them stay one group, so paragraph assembly sees the same lines as before.
    """
    lines = list(lines)
    if len(lines) < 2 or len(lines) > regions.MAX_CUT_LINES:
        return None

    spent = 0

    def visit(region, depth):
        nonlocal spent
        if len(region) < 2 or depth >= regions.MAX_CUT_DEPTH:
            return [region], False
        height = median([max(1.0, line.bbox.height) for line in region])
        selected = None
        for xgap, left, right in regions._xcuts(region, max(4.0, (.4 if headings else .6) * height)):
            spent += len(region)
            if spent > regions.MAX_CHANNEL_WORK:
                return [region], False
            if accept(left, right, xgap):
                selected = left, right
                break
        if selected is not None:
            left, right = selected
            trailing = []
            if headings:
                # An unpaired text note below BOTH numeric panels belongs to
                # their band, even when its box is short and left aligned.
                for side, other in ((left, right), (right, left)):
                    edge = max(l.bbox.y1 for l in other)
                    notes = [l for l in side if l.bbox.y0 > edge
                             and len(regions._LETTER.findall(l.text)) >= 8
                             and not any('0' <= c <= '9' for c in l.text)]
                    if len(notes) == 1:
                        trailing.extend(notes)
                left = [l for l in left if all(l is not n for n in trailing)]
                right = [l for l in right if all(l is not n for n in trailing)]
            return (visit(left, depth + 1)[0] + visit(right, depth + 1)[0]
                    + ([trailing] if trailing else [])), True
        for channel in guides[:64]:
            spent += len(region)
            if spent > regions.MAX_CHANNEL_WORK:
                return [region], False
            above = [l for l in region if l.y < channel[2]]
            body = [l for l in region if channel[2] <= l.y <= channel[3]]
            below = [l for l in region if l.y > channel[3]]
            if not body or not (above or below):
                continue
            left = [l for l in body if l.bbox.x1 <= channel[0] + .01]
            right = [l for l in body if l.bbox.x0 >= channel[1] - .01]
            if (left and right and len(left) + len(right) == len(body)
                    and accept(left, right, channel[1] - channel[0])):
                ordered = []
                for part in (above, left, right, below):
                    if part:
                        ordered.extend(visit(part, depth + 1)[0])
                return ordered, True
        if headings:
            x0, x1 = min(l.bbox.x0 for l in region), max(l.bbox.x1 for l in region)
            top = min(l.bbox.y0 for l in region)
            wide = [l for l in region if l.bbox.width >= heading_share * (x1 - x0)
                    and l.bbox.y0 <= top + height]
            if wide:
                header = min(wide, key=lambda l: l.y)
                above = [l for l in region if l is not header and l.y < header.y]
                below = [l for l in region if l is not header and l.y >= header.y]
                a, ca = visit(above, depth + 1) if above else ([], False)
                b, cb = visit(below, depth + 1) if below else ([], False)
                if ca or cb:
                    return a + [[header]] + b, True
        ygap, above, below = regions._gap(region, "y0", "y1")
        if ygap >= max(3.0, 0.65 * height) and above and below:
            upper, cut_above = visit(above, depth + 1)
            lower, cut_below = visit(below, depth + 1)
            if cut_above or cut_below:
                return upper + lower, True
        return [region], False

    groups, accepted = visit(lines, 0)
    return groups if accepted and spent <= regions.MAX_CHANNEL_WORK else None


@pytest.mark.parametrize("budget", [None, 3000])
@pytest.mark.parametrize(("source", "pages"), [("kdi-outlook", range(60)), ("samsung-korean", range(40))])
def test_pruned_region_cut_matches_the_full_search(monkeypatch, source, pages, budget):
    cut, calls = regions.cut, []

    def compared(lines, accept, **options):
        lines = list(lines)
        limit = regions.MAX_CHANNEL_WORK
        if budget is not None:  # a small budget sends regions through the exact fallback
            regions.MAX_CHANNEL_WORK = budget
        try:
            expected = reference_cut(lines, accept, **{k: v for k, v in options.items() if k != "possible"})
            result = cut(lines, accept, **options)
        finally:
            regions.MAX_CHANNEL_WORK = limit
        assert result == expected
        calls.append(result is not None)
        return result

    monkeypatch.setattr(regions, "cut", compared)
    with sailing_pdf.open(real_pdf(source), settings=sailing_pdf.Settings(ocr="off")) as document:
        for index in pages:
            if index < len(document):
                document[index].get_text()
    assert len(calls) >= 10 and (budget is not None or any(calls))
