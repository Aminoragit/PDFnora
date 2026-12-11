# SPDX-License-Identifier: Apache-2.0
"""White raster prose on dark backgrounds, with bounded two-signal agreement."""

from contextlib import closing
import ctypes
import math
import re

from .paper_columnfix import TextLine, Word, median, plain_sum, union_box


def graphic_fragment(image, box, *, deadline, work, pixel_budget):
    """A symbol-sized OCR box may enclose only part of a long thin painted rule."""
    from ._ocr_color_text import _check

    height = max(box[2] - box[0], box[3] - box[1])
    if not 3 <= height <= 64:
        return False
    margin = math.ceil(height * 2)
    bounds = (max(0, math.floor(box[0]) - margin), max(0, math.floor(box[1]) - margin),
              min(image.width, math.ceil(box[2]) + margin), min(image.height, math.ceil(box[3]) + margin))
    cost = (bounds[2] - bounds[0]) * (bounds[3] - bounds[1])
    if cost <= 0 or cost > min(65536, pixel_budget):
        work["limited"] = True
        return False
    work["graphic_probe_pixels"] += cost
    _check(deadline)
    with (
        closing(image.crop(bounds)) as crop,
        closing(white_signal(crop)) as signal,
        closing(signal.point(lambda p: 255 if p >= 160 else 0)) as mask,
    ):
        data, width = mask.tobytes(), mask.width
    points, inside = [], []
    for index, value in enumerate(data):
        if index % 4096 == 0:
            _check(deadline)
        if not value:
            continue
        x, y = index % width + bounds[0] + .5, index // width + bounds[1] + .5
        points.append((x, y))
        if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
            inside.append((x, y))
    if len(inside) < 6:
        return False
    mx, my = (plain_sum(p[axis] for p in inside) / len(inside) for axis in (0, 1))
    xx = plain_sum((x - mx) ** 2 for x, y in inside) / len(inside)
    yy = plain_sum((y - my) ** 2 for x, y in inside) / len(inside)
    xy = plain_sum((x - mx) * (y - my) for x, y in inside) / len(inside)
    minor = (xx + yy - math.hypot(xx - yy, 2 * xy)) / 2
    if minor > 1:
        return False
    angle = math.atan2(2 * xy, xx - yy) / 2
    dx, dy = math.cos(angle), math.sin(angle)
    targets = [(x - mx) * dx + (y - my) * dy for x, y in inside]
    low, high = min(targets), max(targets)
    if high - low < height * .65:
        return False
    bins = sorted({math.floor((x - mx) * dx + (y - my) * dy) for x, y in points
                   if abs(-(x - mx) * dy + (y - my) * dx) <= 1.5})
    start = previous = None
    for position in [*bins, math.inf]:
        if previous is not None and position - previous > 2:
            if (previous - start >= height * 3
                    and max(low - start, previous - high) >= height * 1.5
                    and min(previous, high) - max(start, low) >= (high - low) * .8):
                return True
            start = None
        if start is None:
            start = position
        previous = position
    return False


def remove_graphic_words(lines, removed):
    output = []
    for line in lines:
        words = tuple(w for w in line.words if id(w) not in removed)
        if len(words) == len(line.words):
            output.append(line)
        elif words:
            revised = TextLine(" ".join(w.text for w in words), union_box([w.bbox for w in words]))
            revised.__dict__["words"] = words
            if hasattr(line, "raster_prose_group"):
                revised.__dict__["raster_prose_group"] = line.raster_prose_group
            output.append(revised)
    return output


def graphic_candidates(image, lines, *, left, top, sx, sy, deadline, work, pixel_budget):
    found = set()
    initial_pixels = work["graphic_probe_pixels"]
    for line in lines:
        if not any(re.search(r"[A-Za-z]{3}", word.text) for word in line.words):
            continue
        for word in line.words:
            if (not re.fullmatch(r"[\\|/§]{1,3}", word.text)
                    or getattr(word, "confidence", 100) >= 70):
                continue
            box = (word.bbox.x0 * sx - left, word.bbox.y0 * sy - top,
                   word.bbox.x1 * sx - left, word.bbox.y1 * sy - top)
            if not (0 <= box[0] < box[2] <= image.width and 0 <= box[1] < box[3] <= image.height):
                continue
            if work["graphic_probes"] >= 8:
                work["limited"] = True
                return found
            work["graphic_probes"] += 1
            if graphic_fragment(image, box, deadline=deadline, work=work,
                                pixel_budget=pixel_budget - (work["graphic_probe_pixels"] - initial_pixels)):
                found.add(id(word))
    return found


def render_aligned(page, box, size):
    """Render the painted page, aligning an upright image's native pixel grid."""
    from ._engine import pdfium, pdfium_raw as raw

    width, height = size
    sx, sy = width / box.width, height / box.height
    # RenderPageBitmapWithMatrix already starts in visible top-left page space.
    matrix = raw.FS_MATRIX(sx, 0, 0, sy, -box.x0 * sx, -box.y0 * sy)
    clip = raw.FS_RECTF(0, 0, width, height)
    bitmap = pdfium.PdfBitmap.new_native(width, height, raw.FPDFBitmap_BGRx)
    try:
        bitmap.fill_rect((255, 255, 255, 255), 0, 0, width, height)
        raw.FPDF_RenderPageBitmapWithMatrix(
            bitmap.raw, page.raw, ctypes.byref(matrix), ctypes.byref(clip), raw.FPDF_ANNOT
        )
        return bitmap
    except BaseException:
        bitmap.close()
        raise


def minimum_signal(image):
    from PIL import ImageChops

    channels = image.split()
    try:
        with closing(ImageChops.darker(channels[0], channels[1])) as first:
            return ImageChops.darker(first, channels[2])
    finally:
        for channel in channels:
            channel.close()


def white_signal(image):
    """Keep neutral bright strokes; suppress colored antialias/background fringe."""
    from PIL import ImageChops

    channels = image.split()
    try:
        with (
            closing(ImageChops.darker(channels[0], channels[1])) as rg_min,
            closing(ImageChops.lighter(channels[0], channels[1])) as rg_max,
            closing(ImageChops.darker(rg_min, channels[2])) as minimum,
            closing(ImageChops.lighter(rg_max, channels[2])) as maximum,
            closing(ImageChops.subtract(maximum, minimum)) as chroma,
        ):
            return ImageChops.subtract(minimum, chroma)
    finally:
        for channel in channels:
            channel.close()


def find_regions(image, *, deadline, work=None):
    from ._ocr_color_text import (
        ColorLimit, MAX_DETECT_PIXELS, MAX_LINES, MAX_REGIONS, MAX_REGION_PIXELS,
        _check, _components, _connected_mask,
    )

    work = {} if work is None else work
    _check(deadline)
    if image.mode != "RGB" or image.width * image.height > MAX_DETECT_PIXELS:
        raise ColorLimit
    lines = []
    with (
        closing(white_signal(image)) as signal,
        closing(signal.point(lambda p: 255 if p >= 160 else 0)) as mask,
        closing(_connected_mask(mask)) as connected,
    ):
        for x0, y0, x1, y1 in _components(connected, deadline, work):
            if not (4 <= y1 - y0 <= 25 and x1 - x0 >= max(30, (y1 - y0) * 3)):
                continue
            with closing(mask.crop((x0, y0, x1, y1))) as local:
                ink = local.getbbox()
                density = local.histogram()[255] / (local.width * local.height)
            if ink is None or not 0.08 <= density <= 0.65:
                continue
            left, top, right, bottom = ink
            lines.append((x0 + left, y0 + top, x0 + right, y0 + bottom))
            if len(lines) > MAX_LINES:
                raise ColorLimit
    groups = []
    for box in sorted(lines, key=lambda b: (b[1], b[0])):
        _check(deadline)
        height = box[3] - box[1]
        for group in reversed(groups):
            prior = group[-1]
            prior_height = prior[3] - prior[1]
            if (
                0 <= box[1] - prior[3] <= max(6, prior_height * 2)
                and abs(box[0] - prior[0]) <= max(3, min(height, prior_height) * .6)
                and .5 <= height / prior_height <= 2
            ):
                group.append(box)
                break
        else:
            groups.append([box])
    regions, heights, rows = [], [], []
    for group in groups:
        if len(group) < 3:
            continue
        box = (max(0, min(b[0] for b in group) - 3),
               max(0, min(b[1] for b in group) - 3),
               min(image.width, max(b[2] for b in group) + 3),
               min(image.height, max(b[3] for b in group) + 3))
        if (box[2] - box[0]) * (box[3] - box[1]) > MAX_REGION_PIXELS:
            continue
        regions.append(box)
        heights.append(median([b[3] - b[1] for b in group]))
        rows.append(group)
        if len(regions) >= MAX_REGIONS:
            break
    work.update(lines=len(lines), regions=len(regions), region_heights=heights,
                region_rows=rows)
    return regions


def agreed_words(primary, secondary, context_a, context_b):
    """Primary strokes decide letters; two context frames may resolve possessive case."""
    if not primary or not len(primary) == len(secondary) == len(context_a) == len(context_b):
        return None
    selected = []
    for a, b, c, d in zip(primary, secondary, context_a, context_b):
        scores = [getattr(w, "confidence", 0) for w in (a, b, c, d)]
        if a.text == b.text:
            four_agree = (a.text == c.text == d.text and min(scores) >= 40
                          and sum(score >= 70 for score in scores) >= 3
                          and max(scores) >= 80)
            if not four_agree and (min(scores[:2]) < 80 or max(scores[:2]) < 85):
                return None
            text = a.text
        elif (
            re.fullmatch(r"[A-Z]{2,12}['’][sS]", a.text)
            and a.text.casefold() == b.text.casefold() == c.text.casefold() == d.text.casefold()
            and c.text == d.text
            and min(scores[2:]) >= 20
            and max(scores[2:]) >= 80
        ):
            text = c.text
        else:
            return None
        word = Word(text, a.bbox)
        word.__dict__["confidence"] = max(scores[:2])
        selected.append(word)
    return selected


def refine_light_text(*args, **kwargs):
    from ._ocr_color_text import refine_color_text

    return refine_color_text(*args, **kwargs, light=True)
