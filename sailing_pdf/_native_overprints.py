# SPDX-License-Identifier: Apache-2.0
"""Find nearby repeated source lines; only pixel evidence may remove one."""
from __future__ import annotations

import ctypes
import re
from collections import Counter

from .paper_columnfix import Box, char_source


def render_safe(page, settings, raw):
    """Bound nested Forms and image decompression before any pixel probe."""
    stack = [(page.raw, False, 0)]
    objects = segments = pixels = 0
    while stack:
        parent, form, depth = stack.pop()
        count = raw.FPDFFormObj_CountObjects(parent) if form else raw.FPDFPage_CountObjects(parent)
        objects += max(0, count)
        if count < 0 or objects > 2000 or depth > 8:
            return False
        for i in range(count):
            obj = raw.FPDFFormObj_GetObject(parent, i) if form else raw.FPDFPage_GetObject(parent, i)
            kind = raw.FPDFPageObj_GetType(obj)
            if kind == raw.FPDF_PAGEOBJ_FORM:
                stack.append((obj, True, depth + 1))
            elif kind == raw.FPDF_PAGEOBJ_PATH:
                segments += max(0, raw.FPDFPath_CountSegments(obj))
                if segments > 250000:
                    return False
            elif kind == raw.FPDF_PAGEOBJ_IMAGE:
                width, height = ctypes.c_uint(), ctypes.c_uint()
                if not raw.FPDFImageObj_GetImagePixelSize(obj, ctypes.byref(width), ctypes.byref(height)):
                    return False
                pixels += width.value * height.value
                if pixels > min(8_000_000, settings.max_image_pixels):
                    return False
    return True


def candidates(prepared):
    glyphs, chars = prepared
    if not 0 < len(glyphs) <= 20000 or len(chars) > 100000:
        return ()
    source = char_source(chars)
    # A line pairs only with an earlier copy of its text: a text seen once never
    # reaches the comparison, so it is passed over before its per-character tests.
    counts = Counter(line.strip() for line in re.findall(r'[^\r\n]+', source))
    if not any(count > 1 for count in counts.values()):
        return ()
    seen, index, groups, keys = {}, None, [], set()
    budget = 200000
    for match in re.finditer(r'[^\r\n]+', source):
        text = match.group().strip()
        if counts[text] < 2:
            continue
        if not 6 <= len(text) <= 512 or '\0' in text or sum(c.isalpha() for c in text) < 4:
            continue
        start = match.start() + len(match.group()) - len(match.group().lstrip())
        positions = tuple(start + i for i, char in enumerate(text) if not char.isspace())
        previous = seen.setdefault(text, [])
        if previous:
            if index is None:
                index = {g.index: g for g in glyphs}
            for earlier in previous:
                budget -= len(positions)
                if budget < 0:
                    return ()
                a, b = [index.get(i) for i in earlier], [index.get(i) for i in positions]
                if any(g is None for g in (*a, *b)):
                    continue
                if any(x.char != y.char for x, y in zip(a, b)):
                    continue
                height = max(g.y1 - g.y0 for g in (*a, *b))
                # Merely a hint: visible repetitions survive the pixel proof.
                if (abs(a[0].x0 - b[0].x0) > height
                        or abs(a[0].cy - b[0].cy) > height):
                    continue
                for key, group in ((earlier, a), (positions, b)):
                    if key not in keys:
                        keys.add(key)
                        groups.append(group)
                        if len(groups) >= 16:
                            return tuple(groups)
        if len(previous) < 16:
            previous.append(positions)
    return tuple(groups)


def hidden(renders, textpage, groups, raw):
    """Deactivate a whole line, restoring every attempted object in all cases.

    Character-per-object exports need three renders per line, rather than per
    glyph. Fill-only text and padded loose bounds keep the proof local.
    """
    get_active = getattr(raw, 'FPDFPageObj_GetIsActive', None)
    set_active = getattr(raw, 'FPDFPageObj_SetIsActive', None)
    if get_active is None or set_active is None:
        return set()
    top_level = {ctypes.cast(raw.FPDFPage_GetObject(renders.page.raw, i), ctypes.c_void_p).value
                 for i in range(raw.FPDFPage_CountObjects(renders.page.raw))}
    removed = set()
    for group in groups:
        # Identical ink may make either copy independently pixel-redundant.
        # Keep a complete nearby witness, so both copies cannot be discarded.
        witness = False
        for other in groups:
            if other is group or len(other) != len(group) or any(g.index in removed for g in other):
                continue
            height = max(g.y1 - g.y0 for g in (*group, *other))
            if (abs(group[0].x0 - other[0].x0) <= height
                    and abs(group[0].cy - other[0].cy) <= height
                    and all(a.char == b.char for a, b in zip(group, other))):
                witness = True
                break
        if not witness:
            continue
        objects = {}
        for glyph in group:
            obj = raw.FPDFText_GetTextObject(textpage.raw, glyph.index)
            if not obj or raw.FPDFTextObj_GetTextRenderMode(obj) != 0:
                break
            key = ctypes.cast(obj, ctypes.c_void_p).value
            if key not in top_level:
                break  # Nested Form rendering may cache child objects.
            objects[key] = obj
        else:
            if not 1 <= len(objects) <= 256:
                continue
            active = ctypes.c_int()
            if any(not get_active(obj, ctypes.byref(active)) or not active.value
                   for obj in objects.values()):
                continue
            box = Box(min(g.x0 for g in group), min(g.y0 for g in group),
                      max(g.x1 for g in group), max(g.y1 for g in group))
            before = without = restored = None
            attempted = []
            try:
                before, _ = renders.crop(box, 4, padding=1)
                try:
                    for obj in objects.values():
                        attempted.append(obj)
                        if not set_active(obj, False):
                            raise ValueError('native_overprint_deactivation_failed')
                        if not get_active(obj, ctypes.byref(active)) or active.value:
                            raise ValueError('native_overprint_inactive_state_unconfirmed')
                    without, _ = renders.crop(box, 4, padding=1)
                finally:
                    failed = False
                    for obj in reversed(attempted):
                        try:
                            success = set_active(obj, True) or set_active(obj, True)
                            confirmed = get_active(obj, ctypes.byref(active)) and active.value
                            failed = failed or not success or not confirmed
                        except Exception:
                            failed = True  # Still restore every remaining object.
                    if failed:
                        raise RuntimeError('native_overprint_restore_failed')
                restored, _ = renders.crop(box, 4, padding=1)
                if before.size != restored.size or before.tobytes() != restored.tobytes():
                    raise ValueError('native_overprint_restored_pixels_changed')
                if before.size == without.size and before.tobytes() == without.tobytes():
                    removed.update(g.index for g in group)
            finally:
                for image in (before, without, restored):
                    if image is not None:
                        image.close()
    return removed
