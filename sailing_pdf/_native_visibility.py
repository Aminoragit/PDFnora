# SPDX-License-Identifier: Apache-2.0
"""Exclude native glyphs demonstrably painted over by later opaque rectangles."""
from __future__ import annotations

import ctypes
import math
import time

from ._engine import PdfiumError, pdfium_raw as raw
from .paper_columnfix import Box, apply_rect, multiply, page_size, plain_sum, visible_matrix


def might_need_full_page(glyphs, height):
    """Cheap hint for footer-first slide content underneath later body objects."""
    if not 100 <= len(glyphs) <= 20000:
        return False
    bottom = max(glyph.cy for glyph in glyphs)
    return any(glyph.cy > height * .65 and glyph.cy + max(2, glyph.y1 - glyph.y0) < bottom
               for glyph in glyphs[:64])


def needs_geometry_before_layout(page, glyphs, *, prepared=None):
    """The tests of ``needs_geometry`` that do not depend on the layout.

    When one holds, ``needs_geometry`` holds for any layout, so callers can load
    the page with its paths before the first analysis instead of analyzing twice.
    """
    if hasattr(page, 'render') or not 0 < len(glyphs) <= 20000:
        return False
    if prepared is not None:
        from ._native_overprints import candidates
        if candidates(prepared):
            return True
        from ._native_plot_panels import markers
        if markers(*prepared):
            return True
    _width, height = page_size(page)
    return len(glyphs) < 100 or might_need_full_page(glyphs, height)


def needs_geometry(page, glyphs, layout=None, *, prepared=None):
    """Keep normal prose text-only; sparse/overpaint/panel candidates need paths."""
    if hasattr(page, 'render'):
        return False
    if layout is not None and 'native_math_geometry_needed' in layout.warnings:
        return True
    if not 0 < len(glyphs) <= 20000:
        return False
    if prepared is not None:
        from ._native_overprints import candidates
        if candidates(prepared):
            return True
        from ._native_plot_panels import markers
        if markers(*prepared):
            return True
    width, height = page_size(page)
    if len(glyphs) < 100 or might_need_full_page(glyphs, height):
        return True
    if layout is None or layout.kind not in ('two_column', 'unsupported_layout') or len(layout.lines) > 500:
        return False
    # Native panel recovery needs at least three populated panels. Two ordinary
    # prose columns cannot use it, so do not reparse their paths without evidence
    # of a third repeated text start. Indents within 5% of page width stay one start.
    starts, anchor, count = [], None, 0
    for x in sorted(line.bbox.x0 for line in layout.lines):
        if anchor is None or x - anchor >= width * .05:
            if count >= 3:
                starts.append(anchor)
            anchor, count = x, 1
        else:
            count += 1
    if count >= 3:
        starts.append(anchor)
    return len(starts) >= 3


def _key(handle):
    return ctypes.cast(handle, ctypes.c_void_p).value


def _addresses(function):
    """``function`` with a plain address (or None) result: no pointer object or cast per call."""
    if not isinstance(function, ctypes._CFuncPtr):
        return lambda *args: _key(function(*args))  # a patched Python callable
    copy = type(function)(ctypes.cast(function, ctypes.c_void_p).value)
    copy.argtypes, copy.restype = function.argtypes, ctypes.c_void_p
    return copy


class _Narrow:
    """Prove from one bounds query that a top-level path is too small for a size test.

    Its segment reads would then end in a rejection anyway. For an unstroked path,
    PDFium's bounds are the box of its points transformed by its matrix
    (CPDF_PathObject::CalcBoundingBox), so they contain every point; clipping
    affects neither, and callers never ask Form XObject children. The bounds are
    float32 sums: with at most one non-zero entry per matrix row, each is
    fl(fl(p) + e) for one product p, off by at most about 2**-24 * (2|bound| + |e|).
    The margin is over eight times the resulting error of each extent, carried
    through the visible matrix, plus 0.01 pt for double rounding, so the readers'
    own box stays below the limit. Strokes (bounds then follow the line width),
    other matrices, failed queries, NaN and infinity return False: the caller reads
    the segments as before.
    """

    def __init__(self, visible):
        a, b, c, d, e, f = visible
        self.linear = abs(a), abs(b), abs(c), abs(d)
        self.scale, self.offset = plain_sum(self.linear), abs(e) + abs(f)
        self.bounds = [ctypes.c_float() for _ in range(4)]
        self.fill, self.stroke, self.matrix = ctypes.c_int(), ctypes.c_int(), raw.FS_MATRIX()

    def __call__(self, handle, width, height, unstroked=False):
        """True only if every point of the path spans less than ``width`` or ``height``.

        ``unstroked``: the caller has already read a draw mode without a stroke.
        """
        bounds = self.bounds
        if not raw.FPDFPageObj_GetBounds(handle, *bounds):
            return False
        left, bottom, right, top = bounds[0].value, bounds[1].value, bounds[2].value, bounds[3].value
        # The visible extents of the bounds box, as apply_rect would give them.
        a, b, c, d = self.linear
        across, up = abs(right - left), abs(top - bottom)
        across, up = a * across + c * up, b * across + d * up
        if not (across < width or up < height):
            return False
        if not unstroked and (not raw.FPDFPath_GetDrawMode(handle, self.fill, self.stroke) or self.stroke.value):
            return False
        matrix = self.matrix
        if (not raw.FPDFPageObj_GetMatrix(handle, matrix)
                or not ((matrix.a == 0 or matrix.c == 0) and (matrix.b == 0 or matrix.d == 0))):
            return False
        margin = .01 + 1e-6 * (self.offset + self.scale * (
            abs(left) + abs(bottom) + abs(right) + abs(top) + abs(matrix.e) + abs(matrix.f)))
        return across < width - margin or up < height - margin


def _rectangle(handle, visible):
    from .tables import _matrix
    count = raw.FPDFPath_CountSegments(handle)
    if count not in (4, 5) or raw.FPDFPageObj_HasTransparency(handle):
        return None
    fill, stroke = ctypes.c_int(), ctypes.c_int()
    if not raw.FPDFPath_GetDrawMode(handle, ctypes.byref(fill), ctypes.byref(stroke)) or not fill.value:
        return None
    colors = [ctypes.c_uint() for _ in range(4)]
    if not raw.FPDFPageObj_GetFillColor(handle, *(ctypes.byref(value) for value in colors)) or colors[3].value != 255:
        return None
    matrix = _matrix(handle)
    if matrix is None:
        return None
    matrix = multiply(matrix, visible)
    points = []
    for i in range(count):
        segment = raw.FPDFPath_GetPathSegment(handle, i)
        x, y = ctypes.c_float(), ctypes.c_float()
        if (not segment or raw.FPDFPathSegment_GetType(segment) != (
                raw.FPDF_SEGMENT_MOVETO if i == 0 else raw.FPDF_SEGMENT_LINETO)
                or not raw.FPDFPathSegment_GetPoint(segment, ctypes.byref(x), ctypes.byref(y))):
            return None
        a, b, c, d, e, f = matrix
        points.append((a * x.value + c * y.value + e, b * x.value + d * y.value + f))
    if not raw.FPDFPathSegment_GetClose(segment):
        return None
    if count == 5:
        if max(abs(a - b) for a, b in zip(points[0], points[-1])) > .01:
            return None
        points.pop()
    if (not all(math.isfinite(value) for point in points for value in point)
            or any(min(abs(a[0] - b[0]), abs(a[1] - b[1])) > .01
                   for a, b in zip(points, (*points[1:], points[0])))):
        return None
    box = Box(min(p[0] for p in points), min(p[1] for p in points),
              max(p[0] for p in points), max(p[1] for p in points))
    if box.width < 2 or box.height < 2:
        return None
    corners = {(round((x - box.x0) / box.width), round((y - box.y0) / box.height)) for x, y in points}
    if (len(corners) != 4 or any(min(abs(x - box.x0), abs(x - box.x1)) > .01
                               or min(abs(y - box.y0), abs(y - box.y1)) > .01 for x, y in points)):
        return None
    return box, tuple(value.value for value in colors[:3])


def _covers(page, image_limit=8_000_000):
    """Top-level draw order only; bounded and conservative around Form objects."""
    count = raw.FPDFPage_CountObjects(page.raw)
    if not 1 <= count <= 2000:
        return None
    rectangles, texts, segments = [], {}, 0
    visible = visible_matrix(page)
    narrow = _Narrow(visible)
    for order in range(count):
        handle = raw.FPDFPage_GetObject(page.raw, order)
        kind = raw.FPDFPageObj_GetType(handle)
        if kind == raw.FPDF_PAGEOBJ_TEXT:
            texts[_key(handle)] = order
        elif kind == raw.FPDF_PAGEOBJ_FORM:
            return None  # Nested paint order and raster cost need separate evidence.
        elif kind == raw.FPDF_PAGEOBJ_IMAGE:
            width, height = ctypes.c_uint(), ctypes.c_uint()
            if (not raw.FPDFImageObj_GetImagePixelSize(handle, ctypes.byref(width), ctypes.byref(height))
                    or width.value * height.value > image_limit):
                return None
        elif kind == raw.FPDF_PAGEOBJ_PATH:
            n = max(0, raw.FPDFPath_CountSegments(handle))
            segments += n
            if segments > 250000:
                return None
            # _rectangle returns None for other segment counts and boxes under 2 x 2 pt.
            if texts and n in (4, 5) and not narrow(handle, 2, 2):
                rectangle = _rectangle(handle, visible)
                if rectangle is not None:
                    rectangles.append((*rectangle, order))
                    if len(rectangles) > 256:
                        return None
    # Adjacent same-color filled cells can jointly cover a footer glyph. Retain
    # the earliest paint rank so both components must follow the text.
    merged = []
    for box, color, order in rectangles:
        for i, (other, other_color, other_order) in enumerate(merged):
            vertical = (abs(box.x0 - other.x0) <= .01 and abs(box.x1 - other.x1) <= .01
                        and max(box.y0, other.y0) <= min(box.y1, other.y1) + .01)
            horizontal = (abs(box.y0 - other.y0) <= .01 and abs(box.y1 - other.y1) <= .01
                          and max(box.x0, other.x0) <= min(box.x1, other.x1) + .01)
            if color == other_color and (vertical or horizontal):
                merged[i] = (Box(min(box.x0, other.x0), min(box.y0, other.y0),
                                 max(box.x1, other.x1), max(box.y1, other.y1)), color, min(order, other_order))
                break
        else:
            merged.append((box, color, order))
    # Horizontal unions can expose new vertical joins (and vice versa).
    budget, changed = 100000, True
    while changed and budget > 0:
        changed = False
        for i, (box, color, order) in enumerate(merged):
            for j in range(i + 1, len(merged)):
                budget -= 1
                if budget < 0:
                    return None
                other, other_color, other_order = merged[j]
                vertical = (abs(box.x0 - other.x0) <= .01 and abs(box.x1 - other.x1) <= .01
                            and max(box.y0, other.y0) <= min(box.y1, other.y1) + .01)
                horizontal = (abs(box.y0 - other.y0) <= .01 and abs(box.y1 - other.y1) <= .01
                              and max(box.x0, other.x0) <= min(box.x1, other.x1) + .01)
                if color == other_color and (vertical or horizontal):
                    merged[i] = (Box(min(box.x0, other.x0), min(box.y0, other.y0),
                                     max(box.x1, other.x1), max(box.y1, other.y1)), color, min(order, other_order))
                    merged.pop(j)
                    changed = True
                    break
            if changed:
                break
    return texts, merged


def _background_only(image, color):
    """Uniform cover color, allowing narrow straight table-rule stripes."""
    def background(extremes):
        return all(high - low <= 2 and abs(low - target) <= 3 and abs(high - target) <= 3
                   for (low, high), target in zip(extremes, color))
    if background(image.getextrema()):
        return True
    # A cell border may cross a completely overwritten glyph. Require each
    # affected row to be spatially uniform and the cover to occupy >=60% of the
    # crop; actual character strokes vary across a row and fail this check.
    clear, stripes, in_stripe = 0, 0, False
    for y in range(image.height):
        with image.crop((0, y, image.width, y + 1)) as row:
            extremes = row.getextrema()
        if background(extremes):
            clear += 1
            in_stripe = False
        else:
            if any(high - low > 2 or high > target + 3 for (low, high), target in zip(extremes, color)):
                return False
            if not in_stripe:
                stripes += 1
                in_stripe = True
    return clear >= image.height * .6 and stripes <= 2


class _ProbeLimit(Exception):
    pass


class _Renders:
    """One shared budget for uniform and optional differential crops."""
    def __init__(self, page, settings):
        self.page = page
        self.width, self.height = page_size(page)
        self.deadline = time.monotonic() + 2
        self.limit = min(1_000_000, settings.max_page_pixels)
        self.pixels = self.count = 0

    def crop(self, box, scale, padding=0):
        x0 = max(0, math.floor((box.x0 - padding) * scale))
        y0 = max(0, math.floor((box.y0 - padding) * scale))
        x1 = min(math.floor(self.width * scale), math.ceil((box.x1 + padding) * scale))
        y1 = min(math.floor(self.height * scale), math.ceil((box.y1 + padding) * scale))
        crop = (x0 / scale, self.height - y1 / scale, self.width - x1 / scale, y0 / scale)
        # Match the binding's ceil-on-each-margin allocation, including floating
        # point rounding, before asking it to allocate the bitmap.
        margins = tuple(math.ceil(value * scale) for value in crop)
        pixels_w = math.ceil(self.width * scale) - margins[0] - margins[2]
        pixels_h = math.ceil(self.height * scale) - margins[1] - margins[3]
        cost = pixels_w * pixels_h
        if (min(pixels_w, pixels_h) <= 0 or self.pixels + cost > self.limit or self.count >= 64
                or time.monotonic() > self.deadline):
            raise _ProbeLimit
        self.pixels += cost
        self.count += 1
        bitmap = self.page.render(scale=scale, crop=crop, may_draw_forms=False)
        try:
            if bitmap.width != pixels_w or bitmap.height != pixels_h:
                raise _ProbeLimit
            with bitmap.to_pil() as view:
                return view.convert('RGB'), (x0, y0)
        finally:
            bitmap.warn_on_close = False
            bitmap.close()


def _differential(renders, candidates):
    """A chart line in the crop must not masquerade as the candidate's ink.

    Compare the same crop with its source text object inactive, then restored.
    Only exact equality is accepted. The original PDF is never saved or changed.
    """
    from PIL import ImageChops
    get_active = getattr(raw, 'FPDFPageObj_GetIsActive', None)
    set_active = getattr(raw, 'FPDFPageObj_SetIsActive', None)
    if get_active is None or set_active is None:
        return set()
    grouped = {}
    for glyph, box, obj in candidates:
        grouped.setdefault(_key(obj), (obj, []))[1].append((glyph, box))
    removed = set()
    for obj, group in grouped.values():
        active = ctypes.c_int()
        if not get_active(obj, ctypes.byref(active)) or not active.value:
            continue
        bounds = Box(min(box.x0 for _, box in group), min(box.y0 for _, box in group),
                     max(box.x1 for _, box in group), max(box.y1 for _, box in group))
        before = without = restored = None
        try:
            before, (x0, y0) = renders.crop(bounds, 4, padding=1)
            try:
                if not set_active(obj, False):
                    raise ValueError('native_visibility_deactivation_failed')
                if not get_active(obj, ctypes.byref(active)) or active.value:
                    raise ValueError('native_visibility_inactive_state_unconfirmed')
                without, _ = renders.crop(bounds, 4, padding=1)
            finally:
                # Never swallow a restoration failure into a successful result.
                # A second call also handles a transient API failure.
                if not set_active(obj, True) and not set_active(obj, True):
                    raise RuntimeError('native_visibility_restore_failed')
                if not get_active(obj, ctypes.byref(active)) or not active.value:
                    raise RuntimeError('native_visibility_restore_unconfirmed')
            restored, _ = renders.crop(bounds, 4, padding=1)
            if (before.size != without.size or before.size != restored.size
                    or before.tobytes() != restored.tobytes()):
                raise ValueError('native_visibility_restored_pixels_changed')
            with ImageChops.difference(before, without) as difference:
                for glyph, box in group:
                    region = (max(0, math.floor((box.x0 - .5) * 4) - x0),
                              max(0, math.floor((box.y0 - .5) * 4) - y0),
                              min(difference.width, math.ceil((box.x1 + .5) * 4) - x0),
                              min(difference.height, math.ceil((box.y1 + .5) * 4) - y0))
                    with difference.crop(region) as delta:
                        if delta.getbbox() is None:
                            removed.add(glyph.index)
        finally:
            for image in (before, without, restored):
                if image is not None:
                    image.close()
    return removed


def _covered_glyphs(page, prepared, settings, memo, renders=None):
    """A later rectangle and final pixels must both prove invisibility.

    <=20k glyphs, 2k objects, 256 covers, 64 cropped renders / one million
    candidate comparisons. A failure retains the entire original glyph list.
    """
    glyphs, chars = prepared
    if settings.ocr == 'force' or not glyphs or len(glyphs) > 20000 or not hasattr(page, 'render'):
        return prepared
    textpage = None
    try:
        known = _covers(page, min(8_000_000, settings.max_image_pixels))
        if known is None or not known[1]:
            return prepared
        texts, covers = known
        if len(glyphs) * len(covers) > 1_000_000:
            memo['native_visibility_warnings'] = ('native_visibility_limit_exceeded',)
            return prepared
        textpage = page.get_textpage()
        candidates = []
        matrix = visible_matrix(page)
        # A cover qualifies only when painted after the glyph's object (order > rank),
        # so glyphs at or after the last cover need no box. Plain object addresses and
        # reused box values replace a pointer object, a cast and four buffers per glyph.
        last = max(order for _cover, _color, order in covers)
        get_object, get_box, rank_of = _addresses(raw.FPDFText_GetTextObject), raw.FPDFText_GetCharBox, texts.get
        values = [ctypes.c_double() for _ in range(4)]
        refs, (left, right, bottom, top) = [ctypes.byref(value) for value in values], values
        isfinite, text_raw = math.isfinite, textpage.raw
        for glyph in glyphs:
            index = glyph.index
            rank = rank_of(get_object(text_raw, index))
            if rank is None or rank >= last or not get_box(text_raw, index, *refs):
                continue
            x0, y0, x1, y1 = apply_rect(matrix, (left.value, bottom.value, right.value, top.value))
            # Box.width / height <= 0 is x1 - x0 <= 0 for these finite values.
            if (not (isfinite(x0) and isfinite(y0) and isfinite(x1) and isfinite(y1))
                    or x1 - x0 <= 0 or y1 - y0 <= 0):
                continue
            owner = next((color for cover, color, order in covers if order > rank
                          and cover.x0 + .1 <= x0 and x1 <= cover.x1 - .1
                          and cover.y0 + .1 <= y0 and y1 <= cover.y1 - .1), None)
            if owner is not None:
                obj = raw.FPDFText_GetTextObject(text_raw, index)
                candidates.append((glyph, Box(x0, y0, x1, y1), owner, obj))
                if len(candidates) > 64:
                    memo['native_visibility_warnings'] = ('native_visibility_limit_exceeded',)
                    return prepared
        if not candidates:
            return prepared
        width, height = page_size(page)
        if max(width, height) > 1_000_000:
            memo['native_visibility_warnings'] = ('native_visibility_limit_exceeded',)
            return prepared
        renders = renders or _Renders(page, settings)
        removed, uncertain = set(), []
        for glyph, box, color, obj in candidates:
            image, _ = renders.crop(box, 2)
            with image:
                if _background_only(image, color):
                    removed.add(glyph.index)
                else:
                    uncertain.append((glyph, box, obj))
        additional = _differential(renders, uncertain) if uncertain else set()
        removed.update(additional)
        if not removed:
            return prepared
        memo['native_occluded_indices'] = frozenset(removed)
        memo['native_visibility_warnings'] = ('native_occluded_text_removed',)
        memo['native_visibility_work'] = dict(candidates=len(candidates), removed=len(removed), pixels=renders.pixels,
            renders=renders.count, differential_candidates=len(uncertain), differential_removed=len(additional))
        source = list(chars)
        for index in removed:
            source[index] = ''
        return [glyph for glyph in glyphs if glyph.index not in removed], source
    except _ProbeLimit:
        memo['native_visibility_warnings'] = ('native_visibility_limit_exceeded',)
        return prepared
    except (OSError, ValueError, PdfiumError):
        memo['native_visibility_warnings'] = ('native_visibility_failed',)
        return prepared
    finally:
        if textpage is not None:
            textpage.close()


def filter_glyphs(page, prepared, settings, memo):
    """Share the existing render budget between covers and repeated-line proof."""
    from ._native_overprints import candidates, hidden, render_safe
    if settings.ocr == 'force' or not hasattr(page, 'render'):
        return prepared
    groups = candidates(prepared)
    renders = _Renders(page, settings) if groups else None
    visible = _covered_glyphs(page, prepared, settings, memo, renders)
    if not groups:
        return visible
    textpage = None
    try:
        if not render_safe(page, settings, raw):
            return visible
        textpage = page.get_textpage()
        removed = hidden(renders, textpage, groups, raw)
        if not removed:
            return visible
        glyphs, chars = visible
        source = list(chars)
        for index in removed:
            source[index] = ''
        memo['native_occluded_indices'] = frozenset((*memo.get('native_occluded_indices', ()), *removed))
        memo['native_visibility_warnings'] = tuple(dict.fromkeys(
            (*memo.get('native_visibility_warnings', ()), 'native_occluded_text_removed')))
        memo['native_overprint_work'] = dict(groups=len(groups), removed=len(removed),
                                             renders=renders.count, pixels=renders.pixels)
        return [g for g in glyphs if g.index not in removed], source
    except _ProbeLimit:
        warning = 'native_visibility_limit_exceeded'
    except (OSError, ValueError, PdfiumError):
        warning = 'native_visibility_failed'
    finally:
        if textpage is not None:
            textpage.close()
    memo['native_visibility_warnings'] = tuple(dict.fromkeys(
        (*memo.get('native_visibility_warnings', ()), warning)))
    return visible
