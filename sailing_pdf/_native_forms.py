# SPDX-License-Identifier: Apache-2.0
"""Line-level payloads for ruled native forms; margin notes remain paragraphs."""
from bisect import bisect_right

from .paper_columnfix import Paragraph, _text_rows, median, paragraph_blocks, union_box


def has_widgets(pdf, index):
    """Check the source page, before flattening removes form annotations."""
    from ._engine import pdfium_raw as raw
    if raw.FPDF_GetFormType(pdf.raw) not in (raw.FORMTYPE_ACRO_FORM, raw.FORMTYPE_XFA_FOREGROUND):
        return False
    page = pdf[index]
    try:
        for i in range(min(raw.FPDFPage_GetAnnotCount(page.raw), 256)):
            annot = raw.FPDFPage_GetAnnot(page.raw, i)
            if not annot:
                continue
            try:
                if raw.FPDFAnnot_GetSubtype(annot) == raw.FPDF_ANNOT_WIDGET:
                    return True
            finally:
                raw.FPDFPage_CloseAnnot(annot)
    finally:
        page.close()
    return False


def _gutter(lines):
    """``(cut_x0, cut_x1)`` of the widest vertical gap no line crosses, or None."""
    ordered = sorted(lines, key=lambda l: l.bbox.x0)
    reach, best = ordered[0].bbox.x1, None
    for line in ordered[1:]:
        if line.bbox.x0 - reach > (best[1] - best[0] if best else 0):
            best = (reach, line.bbox.x0)
        reach = max(reach, line.bbox.x1)
    return best


def _continues(previous, line, right):
    """Whether ``line`` carries on the sentence that ``previous`` wrapped at ``right``."""
    if (abs(line.bbox.x0 - previous.bbox.x0) > 2
            or not 0 <= line.bbox.y0 - previous.bbox.y1 <= previous.bbox.height * .6):
        return False
    tail = previous.text.rstrip()
    return line.text[:1].islower() or (
        previous.bbox.x1 >= right - (right - previous.bbox.x0) * .1
        and tail[-1:].isalpha() and tail[-1:].islower())


def _prose_flows(lines, dividers, width):
    """Paragraphs of wrapped prose beside field labels within one ruled band.

    A band whose lines split at a clear vertical gap, with at least two wrapped
    sentence joints on the left, is an instruction text next to its fields (the
    TIN part of IRS Form W-9). Its rows are not line items: the text is read as
    paragraphs before the labels. Line item rows never wrap, so they keep rows.
    """
    edges = sorted(set(dividers))
    bands = {}
    for line in lines:
        bands.setdefault(bisect_right(edges, line.bbox.y0), []).append(line)
    flows = []
    for members in bands.values():
        if len(members) < 4:
            continue
        gap = _gutter(members)
        if gap is None or gap[1] - gap[0] < 6 or gap[0] < width * .3:
            continue
        side = [l for l in members if l.bbox.x0 >= gap[1]]
        if not side:
            continue
        # Only text beside the fields; a heading below them is a row of its own.
        limit = max(l.bbox.y1 for l in side)
        left = sorted((l for l in members if l.bbox.x1 <= gap[0] and l.bbox.y0 < limit),
                      key=lambda l: (l.y, l.bbox.x0))
        if len(left) < 3:
            continue
        right = max(l.bbox.x1 for l in left)
        joints = sum(_continues(a, b, right) for a, b in zip(left, left[1:]))
        if joints < 2:
            continue
        # A wider line pitch starts the next paragraph (a note below the text).
        pitch = median([b.bbox.y0 - a.bbox.y0 for a, b in zip(left, left[1:])])
        flows.append([left[0]])
        for a, b in zip(left, left[1:]):
            if b.bbox.y0 - a.bbox.y0 > pitch * 1.35:
                flows.append([])
            flows[-1].append(b)
    return flows


def paragraphs(layout, chars, settings, width, dividers=()):
    from ._native_regions import channels, reline
    if len(layout.lines) > 4000 or any(l._word_texts for l in layout.lines):
        return None
    glyphs = [g for l in layout.lines for group in l._groups for g in group]
    if len(glyphs) > 50000:
        return None
    found = channels(_text_rows(glyphs), minimum_rows=4)
    # A persistent gutter near the left edge separates instructions in the
    # margin from numbered line items. Interior field gaps retain row order.
    margins = [c for c in found if c[1] < width * .16 and c[5] >= 3]
    lines = reline(layout.lines, margins, chars, settings)
    boundary = max((c[1] for c in margins), default=0)
    notes = [l for l in lines if l.bbox.x1 <= boundary and l.bbox.width < width * .18]
    if notes:
        # The short last line of a paragraph that crosses the margin is its tail.
        crossing = [l for l in lines if l.bbox.x1 > boundary]
        notes = [n for n in notes if not any(
            abs(n.bbox.x0 - l.bbox.x0) <= 1.5 and 0 <= n.bbox.y0 - l.bbox.y1 <= n.bbox.height
            for l in crossing)]
    note_ids = {id(l) for l in notes}
    groups = []
    for item in sorted(notes, key=lambda l: (l.y, l.bbox.x0)):
        previous = groups[-1][-1] if groups else None
        if (previous is None
                or max(item.bbox.height, previous.bbox.height) > 1.25 * min(item.bbox.height, previous.bbox.height)
                or item.bbox.y0 - previous.bbox.y1 > previous.bbox.height
                or previous.text.endswith(('.', ':')) and 'A' <= item.text[:1] <= 'Z'):
            groups.append([])
        groups[-1].append(item)
    notes = [Paragraph(' '.join(l.text for l in group), union_box([l.bbox for l in group]), tuple(group))
             for group in groups]
    flows = _prose_flows([l for l in lines if id(l) not in note_ids], dividers, width)
    flow_ids = {id(l) for flow in flows for l in flow}
    prose = [p for flow in flows for p in paragraph_blocks(flow, settings)]
    output = [*(Paragraph(l.text, l.bbox, (l,)) for l in lines
                if id(l) not in note_ids and id(l) not in flow_ids), *prose, *notes]
    size = median([l.bbox.height for l in lines]) if lines else 9
    return output, frozenset(p.bbox for p in notes
                             if len(p.lines) > 1 or p.bbox.height < size * 1.2),         frozenset(p.bbox for p in prose)


def order(elements, dividers, width, height, *, margin_boxes=(), flow_boxes=()):
    from ._human_order import HumanOrder, MAX_ELEMENTS, _rows, order_elements
    if len(elements) > MAX_ELEMENTS:
        return order_elements(elements, width, height, horizontal=dividers)
    edges = sorted(set(dividers))
    bands = {}
    for element in elements:
        # Margin paragraphs keep their original content in one atomic element.
        band = bisect_right(edges, element.bbox.y0)
        bands.setdefault(band, []).append(element)
    ordered, paths = [], []
    for band, members in sorted(bands.items()):
        notes = [e for e in members if e.bbox in margin_boxes]
        body = [e for e in members if e.bbox not in margin_boxes]
        prose = [e for e in body if e.bbox in flow_boxes]
        cut = max((e.bbox.x1 for e in prose), default=0)
        side = [e for e in body if e.bbox.x1 > cut + .5]
        if prose and side and all(e.bbox.x0 >= cut for e in side):
            # Finish the instruction text before the field labels beside it;
            # a heading below both (touching the next rule) still comes last.
            bottom = max(e.bbox.y1 for e in [*prose, *side])
            tail = [e for e in body if e.bbox.y0 >= bottom]
            text = [e for e in body if e.bbox.x1 <= cut + .5 and e.bbox.y0 < bottom]
            side = [e for e in side if e.bbox.y0 < bottom]
            ordered.extend(e.key for e in [*_rows(text, top_aligned=True), *_rows(side, top_aligned=True),
                                           *_rows(tail, top_aligned=True)])
            paths.extend([f'root.form:{band}.text'] * len(text) + [f'root.form:{band}.fields'] * len(side)
                         + [f'root.form:{band}.rows'] * len(tail))
        else:
            ordered.extend(e.key for e in _rows(body, top_aligned=True))
            paths.extend([f'root.form:{band}.rows'] * len(body))
        # Complete the line items before the section's contiguous margin notes.
        ordered.extend(e.key for e in sorted(notes, key=lambda e: e.bbox.y0))
        paths.extend([f'root.form:{band}.notes'] * len(notes))
    return HumanOrder(tuple(ordered), tuple(paths), ())
