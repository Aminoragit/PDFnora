# SPDX-License-Identifier: Apache-2.0
"""Recover failed TeX symbol mappings from bounded font and ink evidence."""

from __future__ import annotations

import ctypes
import re
from bisect import bisect_left

from ._engine import PdfiumError, pdfium_raw as raw
from ._native_math_shapes import ShapeLimit, ShapeVerifier

MAX_PROBES = 128
MAX_PRIME_PROBES = 64
MAX_OVERLAY_PROBES = 32
MAX_FONTS = 8
MAX_FONT_BYTES = 262144
MAX_TOTAL_BYTES = 1048576
MAX_HEADER_BYTES = 65536
_CODES = frozenset("PQRXYZ")
_PRIME_CODES = frozenset("0")
_PRIME_NAMES = {"prime": "′"}
_OVERLAY_CODES = frozenset("6")
_OVERLAY_NAMES = {"negationslash": "≠"}
_NAMES = {
    name + style: value
    for name, value in (("summation", "∑"), ("product", "∏"), ("integral", "∫"))
    for style in ("text", "display")
}
_PREFIX = re.compile(
    rb"/Encoding\s+256\s+array\s+0\s+1\s+255\s+\{\s*1\s+index\s+exch\s+/\.notdef\s+put\s*\}\s+for\s+"
)
_ENTRY = re.compile(rb"dup\s+([0-9]{1,3})\s+/([A-Za-z][A-Za-z0-9._]{0,63})\s+put")
_SUFFIX = re.compile(rb"readonly\s+def\s+currentdict\s+end\s*")


def encoding(data):
    """Parse one literal encoding only; never evaluate PostScript or eexec."""
    end = data.find(b"currentfile eexec", 0, MAX_HEADER_BYTES)
    if end < 0 or not data.startswith(b"%!PS-AdobeFont"):
        return None
    header = re.sub(rb"%[^\r\n]*", b"", data[:end])
    if (
        not re.search(rb"/FontType\s+1\s+def", header)
        or header.count(b"/Encoding") != 1
    ):
        return None
    body = header[header.index(b"/Encoding") :].strip()
    match = _PREFIX.match(body)
    if match is None:
        return None
    position, result = match.end(), {}
    while True:
        while position < len(body) and body[position] in b" \t\r\n\f\v":
            position += 1
        item = _ENTRY.match(body, position)
        if item is None:
            return result if result and _SUFFIX.fullmatch(body, position) else None
        code = int(item[1])
        if code > 255 or code in result:
            return None
        result[code] = item[2].decode("ascii")
        position = item.end()


def _overlay_base(textpage, slash, glyphs):
    from ._native_math_overlays import aligned

    candidates = []
    for index in (slash.index - 1, slash.index + 1):
        position = bisect_left(glyphs, index, key=lambda glyph: glyph.index)
        if position >= len(glyphs):
            continue
        base = glyphs[position]
        if base.index != index or base.char != "=" or not aligned(slash, base):
            continue
        if raw.FPDFText_HasUnicodeMapError(
            textpage.raw, index
        ) == 0 and raw.FPDFText_GetUnicode(textpage.raw, index) == ord("="):
            candidates.append(base)
    return candidates[0] if len(candidates) == 1 else None


def restore(textpage, prepared):
    """Use an existing text page. Valid Unicode maps always win over names."""
    glyphs, chars = prepared
    fonts, replacements = {}, {}
    shapes = ShapeVerifier()
    total = 0
    counts, warnings, overlays = [], [], []
    any_evidenced = False
    # Digits must not consume the established operator probe allowance. Both
    # passes share font/raster limits; a failed optional pass keeps earlier,
    # independently confirmed corrections, with an explicit diagnostic.
    for codes, unicode_names, limit in (
        (_CODES, _NAMES, MAX_PROBES),
        (_PRIME_CODES, _PRIME_NAMES, MAX_PRIME_PROBES),
        (_OVERLAY_CODES, _OVERLAY_NAMES, MAX_OVERLAY_PROBES),
    ):
        probes = 0
        found, found_pairs = {}, {}
        evidenced = limited = uncertain = failed = False
        try:
            for glyph in glyphs:
                if glyph.char not in codes:
                    continue
                if probes >= limit:
                    limited = True
                    break
                probes += 1
                error = raw.FPDFText_HasUnicodeMapError(textpage.raw, glyph.index)
                if error != 1:
                    if error not in (0, 1):
                        failed = True
                        break
                    continue
                evidenced = True
                obj = raw.FPDFText_GetTextObject(textpage.raw, glyph.index)
                font = raw.FPDFTextObj_GetFont(obj) if obj else None
                if not font:
                    uncertain = True
                    continue
                key = ctypes.cast(font, ctypes.c_void_p).value
                if key not in fonts:
                    if len(fonts) >= MAX_FONTS:
                        limited = True
                        break
                    fonts[key] = None
                    if raw.FPDFFont_GetIsEmbedded(font) != 1:
                        uncertain = True
                        continue
                    length = ctypes.c_size_t()
                    if not raw.FPDFFont_GetFontData(
                        font, None, 0, ctypes.byref(length)
                    ):
                        failed = True
                        break
                    size = length.value
                    if size > MAX_FONT_BYTES or total + size > MAX_TOTAL_BYTES:
                        limited = True
                        break
                    if not size:
                        uncertain = True
                        continue
                    buffer = (ctypes.c_uint8 * size)()
                    if (
                        not raw.FPDFFont_GetFontData(
                            font, buffer, size, ctypes.byref(length)
                        )
                        or length.value != size
                    ):
                        failed = True
                        break
                    total += size
                    data = bytes(buffer)
                    names = encoding(data)
                    fonts[key] = (names, data) if names else None
                record = fonts[key]
                names, data = record if record else (None, None)
                revised = (
                    unicode_names.get(names.get(ord(glyph.char))) if names else None
                )
                base = None
                if revised is not None and unicode_names is _OVERLAY_NAMES:
                    base = _overlay_base(textpage, glyph, glyphs)
                    if base is None:
                        uncertain = True
                        continue
                if revised is None or not shapes.matches(
                    textpage, obj, glyph, key, data
                ):
                    uncertain = True
                elif base is not None:
                    found_pairs[glyph.index] = (glyph.index, base.index, revised)
                else:
                    found[glyph.index] = revised
        except ShapeLimit:
            limited = True
        except ImportError:
            uncertain = True
            found.clear()
            found_pairs.clear()
        except (AttributeError, OSError, ValueError, OverflowError, PdfiumError):
            failed = True
        counts.append(probes)
        if not evidenced:
            continue
        any_evidenced = True
        if failed or limited:
            found.clear()  # Each pass is atomic on resource/metadata failure.
            found_pairs.clear()
        base_counts = {}
        for _, base_index, _ in found_pairs.values():
            base_counts[base_index] = base_counts.get(base_index, 0) + 1
        for pair in found_pairs.values():
            if base_counts[pair[1]] == 1:
                overlays.append(pair)
            else:
                uncertain = True
        replacements.update(found)
        if failed:
            warnings.append("native_math_mapping_failed")
        elif limited:
            warnings.append("native_math_mapping_limit_exceeded")
        elif uncertain:
            warnings.append("native_math_mapping_uncertain")
    if not any_evidenced:
        return prepared
    from .paper_columnfix import Glyph
    from ._native_text_clusters import PreparedCharacters

    if replacements:
        warnings.insert(0, "native_math_mapping_restored")
    if overlays:
        warnings.append("native_math_overlay_confirmed")
    updated = list(chars) if replacements else chars
    result_glyphs = [] if replacements else glyphs
    if replacements:
        for glyph in glyphs:
            revised = replacements.get(glyph.index)
            if revised is not None:
                updated[glyph.index] = revised
                glyph = Glyph(
                    glyph.index,
                    revised,
                    glyph.x0,
                    glyph.y0,
                    glyph.x1,
                    glyph.y1,
                    glyph.upright,
                )
            result_glyphs.append(glyph)
    result = PreparedCharacters(
        result_glyphs, updated, getattr(prepared, "cluster_metadata", {})
    )
    result.font_mapping_info = dict(
        probes=sum(counts),
        operator_probes=counts[0],
        prime_probes=counts[1],
        overlay_probes=counts[2],
        overlays=tuple(sorted(overlays)),
        fonts=len(fonts),
        font_bytes=total,
        shape_renders=shapes.renders,
        shape_raster_work=shapes.raster_work,
        changed=tuple(sorted(replacements)),
        warnings=tuple(dict.fromkeys(warnings)),
    )
    return result
