# SPDX-License-Identifier: Apache-2.0
"""Line-level payloads for ruled native forms; margin notes remain paragraphs."""
from .paper_columnfix import Paragraph, _text_rows, median, union_box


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


def paragraphs(layout, chars, settings, width):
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
    output = [*(Paragraph(l.text, l.bbox, (l,)) for l in lines if id(l) not in note_ids), *notes]
    size = median([l.bbox.height for l in lines]) if lines else 9
    return output, frozenset(p.bbox for p in notes
                             if len(p.lines) > 1 or p.bbox.height < size * 1.2)


def order(elements, dividers, width, height, *, margin_boxes=()):
    from bisect import bisect_right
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
        ordered.extend(e.key for e in _rows(body, top_aligned=True))
        paths.extend([f'root.form:{band}.rows'] * len(body))
        # Complete the line items before the section's contiguous margin notes.
        ordered.extend(e.key for e in sorted(notes, key=lambda e: e.bbox.y0))
        paths.extend([f'root.form:{band}.notes'] * len(notes))
    return HumanOrder(tuple(ordered), tuple(paths), ())
