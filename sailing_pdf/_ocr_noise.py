# SPDX-License-Identifier: Apache-2.0
"""Conservative, bounded rejection of OCR boxes on rules and native masks.

Confidence or language alone never rejects a word. Coordinates remain in source
space; reading boxes are used only for shape tests on rotated OCR text.
"""
from .paper_columnfix import TextLine, median, union_box

MAX_WORDS = 20_000
MAX_MASK_ENTRIES = 100_000
MAX_OVERLAP_WORK = 500_000


def _letters_or_digits(text):
    # Restrict the aspect-ratio rule to scripts whose ink geometry it models.
    # Standalone punctuation may be deliberately flat or rotated in a table.
    return any('0' <= c <= '9' or 'A' <= c <= 'Z' or 'a' <= c <= 'z'
               or '\uac00' <= c <= '\ud7a3' for c in text)


def _area(rectangles):
    """Union area, without counting overlapping native glyph masks twice."""
    xs = sorted({x for box in rectangles for x in (box[0], box[2])})
    area = 0.0
    for left, right in zip(xs, xs[1:]):
        intervals = sorted((y0, y1) for x0, y0, x1, y1 in rectangles
                           if x0 < right and x1 > left)
        reach, total = float('-inf'), 0.0
        for top, bottom in intervals:
            total += max(0.0, bottom - max(top, reach))
            reach = max(reach, bottom)
        area += (right - left) * total
    return area


def rejected(lines, glyphs=(), *, masked=True):
    from ._ocr_geometry import reading_box
    words = [word for line in lines for word in line.words]
    if not words or len(words) > MAX_WORDS:
        return {}
    removed = {}
    for line in lines:
        run = []
        for word in (*line.words, None):
            if word is not None and word.text in ('|', '\u3163'):
                run.append(word)
                continue
            if len(run) >= 3:
                boxes = [reading_box(w) for w in run]
                steps = [b.x0 - a.x0 for a, b in zip(boxes, boxes[1:])]
                pitch = median(steps)
                if (pitch > 0 and all(pitch * .6 <= s <= pitch * 1.6 for s in steps)
                        and all(b.width <= b.height * .6 for b in boxes)):
                    removed.update((id(w), 'stripes') for w in run)
            run = []
    for word in words:
        score = getattr(word, 'confidence', 100)
        box = reading_box(word)
        ratio = box.width / max(1e-6, len(word.text) * box.height)
        # Flat texture boxes and a tall supposed ellipsis cannot describe their
        # recognized ink. Genuine short ellipses and uncertain words stay intact.
        if _letters_or_digits(word.text) and (score < 50 and ratio > 4 or score < 90 and ratio > 12):
            removed[id(word)] = 'geometry'
        elif (score < 20 and word.text in ('...', '\u2026')
              and box.height > box.width * .6):
            removed[id(word)] = 'punctuation_shape'
    if not masked or not glyphs or len(glyphs) > MAX_MASK_ENTRIES:
        return removed
    rows, entries = {}, 0
    for glyph in glyphs:
        first, last = int(glyph.y0 // 16), int(glyph.y1 // 16)
        entries += last - first + 1
        if entries > MAX_MASK_ENTRIES:
            return removed
        for band in range(first, last + 1):
            rows.setdefault(band, []).append(glyph)
    work = 0
    for word in words:
        score = getattr(word, 'confidence', 100)
        if id(word) in removed or score >= 90:
            continue
        box = word.bbox
        if box.width <= 0 or box.height <= 0:
            continue
        first, last = int(box.y0 // 16), int(box.y1 // 16)
        if last - first > 64:
            continue
        seen, rectangles = set(), []
        for band in range(first, last + 1):
            for glyph in rows.get(band, ()):
                work += 1
                if work > MAX_OVERLAP_WORK:
                    return removed
                if id(glyph) in seen:
                    continue
                seen.add(id(glyph))
                x0, x1 = max(box.x0, glyph.x0), min(box.x1, glyph.x1)
                y0, y1 = max(box.y0, glyph.y0), min(box.y1, glyph.y1)
                if x1 > x0 and y1 > y0:
                    rectangles.append((x0, y0, x1, y1))
        # Exact union is quadratic, so count its work before evaluating it.
        work += len(rectangles) ** 2
        if work > MAX_OVERLAP_WORK:
            return removed
        # Several independent masks and poor recognition provide stronger
        # evidence that the box comes from the gaps between masked letters.
        fraction = .55 if score < 50 and len(rectangles) >= 3 else .65
        if _area(rectangles) >= box.width * box.height * fraction:
            removed[id(word)] = 'native_mask'
    return removed


def without_words(lines, removed):
    from ._ocr import _word_text
    from ._ocr_geometry import reading_box
    output = []
    for line in lines:
        words = tuple(word for word in line.words if id(word) not in removed)
        if len(words) == len(line.words):
            output.append(line)
        elif words:
            revised = TextLine(_word_text(words), union_box([w.bbox for w in words]))
            revised.__dict__['words'] = words
            for key in ('axis_label', 'raster_prose_group'):
                if key in line.__dict__:
                    revised.__dict__[key] = line.__dict__[key]
            if 'reading_bbox' in line.__dict__:
                revised.__dict__['reading_bbox'] = union_box([reading_box(w) for w in words])
            output.append(revised)
    return output
