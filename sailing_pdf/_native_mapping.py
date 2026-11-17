# SPDX-License-Identifier: Apache-2.0
"""Bounded, pixel-confirmed repair of broken native Latin ligature mappings."""
from __future__ import annotations

import ctypes
import csv
import io
import math
import os
import re
import time
from contextlib import closing

from ._engine import PdfiumError, pdfium, pdfium_raw as raw
from .paper_columnfix import Glyph, Box, apply_rect, visible_matrix, page_size
from ._ocr_frames import release_frames

_INTERIOR = re.compile('[a-z][A-Z][a-z]')
_MISSING = re.compile('[a-z][\x01-\x08\x0e-\x1f\x7f][a-z]')


def _is_missing(char):
    return len(char) == 1 and (1 <= ord(char) <= 8 or 14 <= ord(char) <= 31 or ord(char) == 127)


def _missing_candidates(page, textpage, glyphs, chars):
    """Recover geometry, never text, for interior control-mapped visible slots."""
    index = {g.index: g for g in glyphs}
    missing = []
    width, height = page_size(page)
    matrix = visible_matrix(page)
    for i in range(1, len(chars) - 1):
        if not _is_missing(chars[i]) or i in index:
            continue
        a, b = index.get(i-1), index.get(i+1)
        if (a is None or b is None or not a.upright or not b.upright
                or not ('a' <= a.char <= 'z' and 'a' <= b.char <= 'z')):
            continue
        obj = raw.FPDFText_GetTextObject(textpage, i)
        if (not obj or raw.FPDFTextObj_GetTextRenderMode(obj) != 0
                or any(_key(raw.FPDFText_GetTextObject(textpage, g.index)) != _key(obj) for g in (a, b))):
            continue
        rect = raw.FS_RECTF()
        if not raw.FPDFText_GetLooseCharBox(textpage, i, ctypes.byref(rect)):
            continue
        box = Box(*apply_rect(matrix, (rect.left, rect.bottom, rect.right, rect.top)))
        if (not all(math.isfinite(v) for v in (box.x0, box.y0, box.x1, box.y1))
                or not (0 <= box.x0 < box.x1 <= width and 0 <= box.y0 < box.y1 <= height)
                or box.width > box.height * 3 or box.height > max(a.y1-a.y0, b.y1-b.y0) * 1.5
                or abs(a.cy-b.cy) > box.height * .3
                or not (a.x0 <= box.x0 and box.x1 <= b.x1 + box.height * .3)
                or abs(box.center_y - (a.cy+b.cy)/2) > box.height * .35):
            continue
        missing.append(Glyph(i, chars[i], box.x0, box.y0, box.x1, box.y1, True))
        if len(missing) > 32:
            return ()
    return tuple(missing)


def _candidates(glyphs, initial_codes=()):
    def accepted(group):
        if initial_codes:
            return (3 <= len(group) <= 48 and group[0].char in initial_codes
                    and all('a' <= g.char <= 'z' for g in group[1:]))
        return (4 <= len(group) <= 48 and (_INTERIOR.search(''.join(g.char for g in group))
                                         or any(_is_missing(g.char) for g in group)))

    groups, group = [], []
    for glyph in glyphs:
        if (not ('A' <= glyph.char <= 'Z' or 'a' <= glyph.char <= 'z' or _is_missing(glyph.char))
                or group and glyph.index != group[-1].index + 1):
            if accepted(group):
                groups.append(group)
                if len(groups) >= 64:
                    return groups
            group = []
        if 'A' <= glyph.char <= 'Z' or 'a' <= glyph.char <= 'z' or _is_missing(glyph.char):
            group.append(glyph)
    if accepted(group):
        groups.append(group)
    return groups


def _key(handle):
    return ctypes.cast(handle, ctypes.c_void_p).value


def _font_key(textpage, glyph):
    obj = raw.FPDFText_GetTextObject(textpage, glyph.index)
    return _key(raw.FPDFTextObj_GetFont(obj)) if obj else None


def _initial_candidates(textpage, glyphs, carriers):
    """A known broken interior code may also begin a word in the same font.

    Width is still only admission evidence; both OCR frames must confirm every
    actual replacement. Ordinary title words never create new carrier evidence.
    """
    if not carriers:
        return []
    found = []
    for group in _candidates(glyphs, {code for code, _font in carriers})[:32]:
        first = group[0]
        if ((first.char, _font_key(textpage, first)) in carriers
                and _width_mismatch(textpage, first)):
            found.append(group)
    return found


def _width_mismatch(textpage, glyph):
    obj = raw.FPDFText_GetTextObject(textpage, glyph.index)
    if not obj:
        return False
    font = raw.FPDFTextObj_GetFont(obj)
    width, matrix = ctypes.c_float(), raw.FS_MATRIX()
    if (not font or not raw.FPDFFont_GetGlyphWidth(font, ord(glyph.char), 1, ctypes.byref(width))
            or not raw.FPDFText_GetMatrix(textpage, glyph.index, ctypes.byref(matrix))):
        return False
    expected = width.value * raw.FPDFText_GetFontSize(textpage, glyph.index) * math.hypot(matrix.a, matrix.b)
    actual = glyph.x1 - glyph.x0
    return (math.isfinite(expected) and expected > 0 and abs(actual - expected) > .5
            and abs(actual / expected - 1) > .15)


def _expansions(native, words):
    """Exact surrounding payload; capitals expand to two, control slots to 1-3."""
    revised = ''.join(word.text for word in words)
    if len(native) > 512 or not len(native) <= len(revised) <= len(native) + 32:
        return None
    scores = [getattr(word, 'confidence', 0) for word in words for _ in word.text]
    if not scores or min(scores) < 80:
        return None
    pending, solutions, work = [(0, 0, {})], [], 0
    while pending:
        i, j, edits = pending.pop()
        while i < len(native) and j < len(revised) and native[i] == revised[j]:
            i += 1
            j += 1
        work += i + 1
        if work > 4096:
            return None
        if i == len(native) and j == len(revised):
            if edits:
                solutions.append(edits)
                if len(solutions) > 1:
                    return None
            continue
        if not (0 < i < len(native)-1 and j < len(revised) and len(edits) < 16
                and 'a' <= native[i-1] <= 'z' and 'a' <= native[i+1] <= 'z'):
            continue
        sizes = (1, 2, 3) if _is_missing(native[i]) else (2,) if 'A' <= native[i] <= 'Z' else ()
        for size in sizes:
            if (j+size <= len(revised) and all('a' <= c <= 'z' for c in revised[j:j+size])
                    and min(scores[j:j+size]) >= 93):
                pending.append((i+1, j+size, {**edits, i: revised[j:j+size]}))
    return solutions[0] if len(solutions) == 1 else None


def _missing_ink(page, obj, members, image):
    """Require actual central glyph ink, rather than a guess from context."""
    values = [ctypes.c_float() for _ in range(4)]
    matrix = raw.FS_MATRIX()
    if (not raw.FPDFPageObj_GetBounds(obj, *(ctypes.byref(v) for v in values))
            or not raw.FPDFPageObj_GetMatrix(obj, ctypes.byref(matrix))
            or abs(matrix.b) > .001 or abs(matrix.c) > .001 or matrix.a <= 0 or matrix.d <= 0):
        return False
    box = Box(*apply_rect(visible_matrix(page), tuple(v.value for v in values)))
    if box.width <= 0 or box.height <= 0:
        return False
    for g in members:
        if not _is_missing(g.char):
            continue
        x0 = max(0, math.floor((g.x0 + (g.x1-g.x0)*.25-box.x0) / box.width * image.width))
        x1 = min(image.width, math.ceil((g.x1 - (g.x1-g.x0)*.25-box.x0) / box.width * image.width))
        if x1 <= x0:
            return False
        with closing(image.crop((x0, 0, x1, image.height))) as crop:
            histogram = crop.histogram()
            if sum(histogram[:128]) < 3:
                return False
    return True


def _object_ink(page, obj, budget, scale=3):
    from PIL import ImageOps
    if not math.isfinite(scale) or not 1 <= scale <= 24:
        return False
    values = [ctypes.c_float() for _ in range(4)]
    if not raw.FPDFPageObj_GetBounds(obj, *(ctypes.byref(value) for value in values)):
        return None
    left, bottom, right, top = (value.value for value in values)
    if not all(math.isfinite(v) for v in (left, bottom, right, top)):
        return None
    width, height = right - left, top - bottom
    if width <= 0 or height <= 0:
        return None
    # Check raster bounds before PDFium allocates. Text-only page loads contain
    # the same native text objects, so this does not require a full-page render.
    w, h = math.ceil(width * scale) + 2, math.ceil(height * scale) + 2
    if max(w, h) > 10000 or (w * 2 + 20) * (h * 2 + 20) * 2 > budget:
        return False
    document = getattr(page, 'pdf', None) or getattr(page, '_document', None)
    handle = raw.FPDFTextObj_GetRenderedBitmap(document.raw, page.raw, obj, scale)
    if not handle:
        return None
    bitmap = pdfium.PdfBitmap.from_raw(handle)
    try:
        if (bitmap.width * 2 + 20) * (bitmap.height * 2 + 20) * 2 > budget:
            return False
        with closing(bitmap.to_pil()) as view:
            if view.mode != 'RGBA':
                return None  # Alpha gives ink coverage independently of text color.
            with closing(view.getchannel('A')) as alpha:
                if alpha.getextrema()[1] == 0:
                    return None  # Hidden OCR layers have no painted glyph pixels.
                return ImageOps.invert(alpha)
    finally:
        # No PIL view or borrowed buffer survives; close the owned handle once.
        bitmap.warn_on_close = False
        bitmap.close()


def repair(page, prepared, settings, memo):
    """Keep source geometry/indices; change text only after two pixel confirmations.

    A width mismatch is an evidence gate, not an answer. At most 32 native text
    objects / 64 frames share the OCR deadline and pixel limit. No document name,
    font name, dictionary or reference transcription is used.
    """
    if (settings.ocr != 'auto' or not settings.ocr_refine
            or 'eng' not in settings.ocr_languages.casefold().split('+')
            or not (hasattr(page, 'pdf') or hasattr(page, '_document')) or len(prepared[0]) > 20000):
        return prepared
    glyphs, chars = prepared
    joined = ''.join(chars)
    has_missing = bool(_MISSING.search(joined))
    if not _INTERIOR.search(joined) and not has_missing:
        return prepared  # C-level scan keeps ordinary/CJK pages off the Python probe path.
    textpage, frames = page.get_textpage(), []
    warning = 'native_mapping_uncertain'
    evidenced = False
    try:
        missing = _missing_candidates(page, textpage.raw, glyphs, chars) if has_missing else ()
        missing_indices = {g.index for g in missing}
        if missing:
            glyphs = sorted((*glyphs, *missing), key=lambda g: g.index)
        candidates = _candidates(glyphs)
        if not candidates:
            return prepared
        carriers = set()
        for group in candidates:
            for i, glyph in enumerate(group):
                if (0 < i < len(group) - 1 and group[i - 1].char.islower()
                        and glyph.char.isupper() and group[i + 1].char.islower()
                        and _width_mismatch(textpage.raw, glyph)):
                    font = _font_key(textpage.raw, glyph)
                    if font is not None:
                        carriers.add((glyph.char, font))
        if not missing and not carriers:
            return prepared
        evidenced = True
        deadline = memo.setdefault('ocr_deadline', time.monotonic() + settings.ocr_timeout)
        if time.monotonic() >= deadline:
            warning = 'native_mapping_timeout'
            return prepared
        if carriers and len(candidates) < 64:
            candidates.extend(_initial_candidates(textpage.raw, glyphs, carriers)[:64-len(candidates)])
            if time.monotonic() >= deadline:
                warning = 'native_mapping_timeout'
                return prepared
        from PIL import Image, ImageOps
        from . import _ocr_runtime
        from ._ocr_regions import _frame_words
        from ._ocr_service import run as run_bounded
        command = _ocr_runtime.command(settings)
        if command is None:
            warning = 'native_mapping_unavailable'
            return prepared
        native_prefix = len(command) > 1
        if getattr(command, 'fallback', False):
            memo['ocr_runtime_fallback'] = True
        if time.monotonic() >= deadline:
            warning = 'native_mapping_timeout'
            return prepared
        objects = {}
        for group in candidates:
            obj = raw.FPDFText_GetTextObject(textpage.raw, group[0].index)
            if obj and all(_key(raw.FPDFText_GetTextObject(textpage.raw, glyph.index)) == _key(obj) for glyph in group):
                objects.setdefault(_key(obj), (obj, []))
            if len(objects) >= 32:
                break
        for glyph in glyphs:
            key = _key(raw.FPDFText_GetTextObject(textpage.raw, glyph.index))
            if key in objects:
                objects[key][1].append(glyph)
        selected, pixels, limited = [], 0, False
        budget = min(settings.max_ocr_pixels, settings.max_page_pixels)
        for obj, members in objects.values():
            if time.monotonic() >= deadline:
                warning = 'native_mapping_timeout'
                return prepared
            if not 4 <= len(members) <= 512 or any(len(glyph.char) != 1 for glyph in members):
                continue
            ink = _object_ink(page, obj, budget - pixels)
            if ink is False:
                limited = True
                continue
            if ink is None:
                continue
            with closing(ink):
                if any(_is_missing(g.char) for g in members) and not _missing_ink(page, obj, members, ink):
                    continue
                size = ink.width * 2, ink.height * 2
                pixels += (size[0] + 20) * (size[1] + 20) * 2
                for mode in (Image.Resampling.BICUBIC, Image.Resampling.BILINEAR):
                    if time.monotonic() >= deadline:
                        warning = 'native_mapping_timeout'
                        return prepared
                    with closing(ink.resize(size, mode)) as resized:
                        if time.monotonic() >= deadline:
                            warning = 'native_mapping_timeout'
                            return prepared
                        frames.append(ImageOps.expand(resized, border=10, fill=255))
                selected.append(members)
        if not frames:
            warning = 'native_mapping_limit_exceeded' if limited else 'native_mapping_uncertain'
            return prepared
        memo['native_mapping_work'] = dict(objects=len(selected), frames=len(frames), pixels=pixels)
        textpage.close()
        textpage = None
        if time.monotonic() >= deadline:
            warning = 'native_mapping_timeout'
            return prepared
        with io.BytesIO() as stream:
            frames[0].save(stream, format='TIFF', save_all=True, append_images=frames[1:], compression='tiff_lzw')
            payload = stream.getvalue()
        # Recognition and TSV parsing need the encoded bytes and dimensions,
        # not the expanded pixel buffers competing with the OCR process.
        frame_geometry = release_frames(frames)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            warning = 'native_mapping_timeout'
            return prepared
        command = [*command, 'stdin', 'stdout', '-l', 'eng', '--oem', '1', '--psm', '7',
                   '--tessdata-dir', settings.tessdata_dir or str(_ocr_runtime.TESSDATA),
                   '-c', 'tessedit_create_tsv=1']
        env = dict(os.environ, OMP_THREAD_LIMIT='1', OMP_NUM_THREADS='1', SAILING_PDF_OCR_PIXEL_LIMIT=str(budget))
        output_limit = min(settings.max_json_bytes, settings.max_chars_per_page * 256, 4_000_000)
        code, data = run_bounded(command, payload, timeout=remaining, max_bytes=output_limit, env=env)
        if code == 77 and settings.tesseract_command == 'auto' and native_prefix:
            _ocr_runtime.native_unavailable()
            fallback = _ocr_runtime.external_command()
            if fallback is None:
                warning = 'native_mapping_unavailable'
                return prepared
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                warning = 'native_mapping_timeout'
                return prepared
            arguments = command[command.index('stdin'):]
            memo['ocr_runtime_fallback'] = True
            code, data = run_bounded([*fallback, *arguments], payload, timeout=remaining,
                                    max_bytes=output_limit, env=env)
        if code:
            warning = 'native_mapping_failed'
            return prepared
        alternatives = _frame_words(data, frame_geometry, settings)
        replacements = {}
        for i, members in enumerate(selected):
            native = ''.join(glyph.char for glyph in members)
            first = _expansions(native, alternatives.get(i * 2, ()))
            second = _expansions(native, alternatives.get(i * 2 + 1, ()))
            if not first or first != second:
                continue
            for offset, revised in first.items():
                replacements[members[offset].index] = revised
        if not replacements:
            return prepared
        if len(chars) + sum(len(value) - 1 for value in replacements.values()) > settings.max_chars_per_page:
            warning = 'native_mapping_limit_exceeded'
            return prepared
        updated, source = [], list(chars)
        for glyph in glyphs:
            revised = replacements.get(glyph.index)
            if glyph.index in missing_indices and revised is None:
                continue  # Unconfirmed control glyphs never enter public layout.
            if revised is not None:
                source[glyph.index] = revised
                glyph = Glyph(glyph.index, revised, glyph.x0, glyph.y0, glyph.x1, glyph.y1, glyph.upright)
            updated.append(glyph)
        warning = 'native_mapping_refined'
        memo['native_mapping_indices'] = frozenset(replacements)
        memo['native_mapping_boxes'] = tuple(glyph.bbox for glyph in updated if glyph.index in replacements)
        return updated, source
    except TimeoutError:
        warning = 'native_mapping_timeout'
        return prepared
    except (OSError, ValueError, KeyError, UnicodeError, csv.Error, PdfiumError):
        warning = 'native_mapping_failed'
        return prepared
    finally:
        if textpage is not None:
            textpage.close()
        for frame in frames:
            frame.close()
        # A normal page that never passed the evidence gate produces no warning.
        if evidenced:
            memo['native_mapping_warnings'] = (warning,)
