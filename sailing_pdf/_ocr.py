# SPDX-License-Identifier: Apache-2.0
"""Lazy, local Tesseract OCR. No model downloads or extra Python dependencies."""
from __future__ import annotations

import csv
import io
import math
import os
import time
from contextlib import closing
from dataclasses import replace

from ._engine import PdfiumError, pdfium_raw
from ._ocr_service import run as run_bounded
from .paper_columnfix import (Box, LayoutResult, TextLine, Word,
                              page_size, union_box, median, paragraph_blocks, Paragraph)


def _segmentation(image, *, korean=False):
    """Cheap ink projections avoid Tesseract's poor automatic Korean segmentation.

    A reduced bitmap is inspected in C by Pillow. A persistent internal gutter
    needs automatic column segmentation (PSM 3); a single text region uses PSM 6.
    Thin connected graphics on white paper use sparse-label segmentation (PSM 11).
    """
    from PIL import Image
    size = (max(1, round(image.width * min(1, 1000 / max(image.size)))),
            max(1, round(image.height * min(1, 1000 / max(image.size)))))
    with image.resize(size, Image.Resampling.BOX) as small:
        with small.point(lambda p: 255 if p < 180 else 0) as ink:
            bounds = ink.getbbox()
            if bounds is None:
                return 6
            _xs, ys = ink.getprojection()
            spans, start = [], None
            for y, value in enumerate([*ys, 0]):
                if value and start is None:
                    start = y
                elif not value and start is not None:
                    spans.append((start, y))
                    start = None
            # A photograph/map with continuous dark content is not a single
            # paragraph. PSM 6 forces its texture into text and can spend many
            # seconds inventing fragments. Let automatic layout reject texture
            # while retaining text embedded in figures and logos.
            connected = max((bottom - top for top, bottom in spans), default=0) >= small.height * .45
            density = ink.histogram()[255] / (small.width * small.height)
            if connected and density >= .35:
                return 3
            if connected:
                top, bottom = max(spans, key=lambda span: span[1] - span[0])
                with ink.crop((0, top, ink.width, bottom)) as band:
                    active = band.getbbox()
                    with band.crop(active) as content:
                        local_density = content.histogram()[255] / (content.width * content.height)
                # White page margins must not dilute a photograph into a sparse
                # chart. Measure the connected content's own bounding rectangle.
                if local_density >= .35:
                    return 3
            # Thin axes and curves connect many rows while occupying little ink.
            # A paragraph recognizer turns these graphics into words. Sparse
            # text keeps separated captions, legends and numeric tick labels.
            # Require a mostly white page, so pale photographs are not treated
            # as sparse labels. Ruled scan tables still select PSM 6 below when
            # their cell geometry is confirmed in _recognition_input().
            if (connected and .01 <= density <= .25 and bounds[2] - bounds[0] >= small.width * .5
                    and sum(small.histogram()[245:]) >= small.width * small.height * .55):
                return 11
            if korean:
                return 6
            height = median([b - a for a, b in spans]) if spans else 1
            gutter_votes = {}
            for top, bottom in spans:
                with ink.crop((bounds[0], top, bounds[2], bottom)) as row:
                    xs, _ys = row.getprojection()
                run = 0
                for x, value in enumerate(xs):
                    if not value:
                        run += 1
                    elif run:
                        if (run > max(10, height * 1.5) and x - run > height * 2
                                and len(xs) - x > height * 2):
                            bucket = round((x - run / 2) / max(4, height))
                            gutter_votes[bucket] = gutter_votes.get(bucket, 0) + 1
                        run = 0
            if any(votes >= 3 for votes in gutter_votes.values()):
                return 3
            bands = [[spans[0][0], spans[0][1]]] if spans else []
            for a, b in spans[1:]:
                if a - bands[-1][1] > height * 2:
                    bands.append([a, b])
                else:
                    bands[-1][1] = b
            for top, bottom in bands:
                if bottom - top < height * 2:
                    continue
                with ink.crop((bounds[0], top, bounds[2], bottom)) as region:
                    xs, _ys = region.getprojection()
                gap = 0
                first, last = next((i for i, v in enumerate(xs) if v), 0), next(
                    (len(xs) - 1 - i for i, v in enumerate(reversed(xs)) if v), 0)
                for x in range(first, last + 1):
                    gap = 0 if xs[x] else gap + 1
                    if gap > max(10, height * 1.5):
                        return 3
    return 6


def _candidate(page, glyphs, settings, memo=None):
    if settings.ocr == "off":
        return False
    if settings.ocr == "force":
        return True
    if not hasattr(page, "get_objects"):
        # A lightweight page with no raster objects does not need to be reloaded.
        return False
    return needs_full_page(page, settings, {} if memo is None else memo, glyphs)


def _uncovered_scan(box, glyphs, width, height):
    area = max(0, min(width, box.x1) - max(0, box.x0)) * max(
        0, min(height, box.y1) - max(0, box.y0))
    if area < width * height * 0.20:
        return False
    inside = [g for g in glyphs if box.x0 <= (g.x0 + g.x1) / 2 <= box.x1
              and box.y0 <= g.cy <= box.y1]
    if len(inside) >= 64:
        covered = union_box([g.bbox for g in inside])
        if covered.width * covered.height >= area * 0.35:
            return False
    return True


def needs_full_page(page, settings, memo, glyphs=()):
    """Probe object types without allocating Python wrappers or decoding images.

    The text-only PDFium parser retains lazy image objects. A long native header
    therefore cannot hide a scan, while an ordinary text page stays lightweight.
    """
    if settings.ocr == "force":
        return True
    if "ocr_has_images" in memo:
        return memo["ocr_has_images"]
    import ctypes
    from .paper_columnfix import apply_rect, visible_matrix
    from ._ocr_objects import images, ObjectLimit, ObjectScanFailed
    width, height = page_size(page)
    visible = visible_matrix(page)
    # A scan can be stored as hundreds of strips, none individually page-sized.
    # A fixed occupancy grid bounds both work and storage and counts overlaps once.
    coverage = [0] * 128
    extent = None
    glyph_budget = 4_000_000

    def uncovered(box):
        nonlocal glyph_budget
        area = max(0, min(width, box.x1) - max(0, box.x0)) * max(
            0, min(height, box.y1) - max(0, box.y0))
        if area < width * height * .20:
            return False
        glyph_budget -= len(glyphs)
        if glyph_budget < 0:
            raise ObjectLimit
        return _uncovered_scan(box, glyphs, width, height)

    def cover(box):
        nonlocal extent
        if not all(math.isfinite(v) for v in (box.x0, box.y0, box.x1, box.y1)):
            return
        x0, x1 = (max(0, min(128, round(v * 128 / width))) for v in (box.x0, box.x1))
        y0, y1 = (max(0, min(128, round(v * 128 / height))) for v in (box.y0, box.y1))
        if x1 > x0 and y1 > y0:
            clipped = Box(max(0, box.x0), max(0, box.y0), min(width, box.x1), min(height, box.y1))
            extent = union_box((extent, clipped)) if extent is not None else clipped
            bits = ((1 << (x1 - x0)) - 1) << x0
            for y in range(y0, y1):
                coverage[y] |= bits

    detected = False
    try:
        for obj, transform in images(page):
            coords = [ctypes.c_float() for _ in range(4)]
            if not pdfium_raw.FPDFPageObj_GetBounds(obj, *coords):
                memo["ocr_probe_warning"] = "ocr_object_scan_failed"
                detected = True  # Preserve full-render fallback for unreadable image bounds.
                break
            box = tuple(value.value for value in coords)
            if transform:
                box = apply_rect(transform, box)
            box = Box(*apply_rect(visible, box))
            cover(box)
            if uncovered(box):
                detected = True
                break
        if (not detected and extent is not None
                and sum(row.bit_count() for row in coverage) >= 128 * 128 * .20):
            detected = uncovered(extent)
    except (ObjectLimit, ObjectScanFailed) as error:
        memo["ocr_probe_warning"] = ("ocr_object_limit_exceeded" if isinstance(error, ObjectLimit)
                                     else "ocr_object_scan_failed")
    memo["ocr_has_images"] = detected
    return memo["ocr_has_images"]


def _scan_scale(page, requested, *, memo=None):
    """Do not upsample a dominant scan: it costs memory and can harm recognition."""
    from .paper_columnfix import apply_rect, visible_matrix
    from ._ocr_objects import images, ObjectLimit, ObjectScanFailed
    import ctypes
    width, height = page_size(page)
    largest, source_scale = 0, requested
    visible = visible_matrix(page)
    try:
        for obj, parent in images(page):
            coords = [ctypes.c_float() for _ in range(4)]
            if not pdfium_raw.FPDFPageObj_GetBounds(obj, *coords):
                raise ObjectScanFailed
            bounds = tuple(value.value for value in coords)
            if parent:
                bounds = apply_rect(parent, bounds)
            box = Box(*apply_rect(visible, bounds))
            area = box.width * box.height
            if not math.isfinite(area) or area <= 0:
                continue
            if area >= width * height * .01 and area > largest:
                px, py = ctypes.c_uint(), ctypes.c_uint()
                if not pdfium_raw.FPDFImageObj_GetImagePixelSize(obj, px, py):
                    raise ObjectScanFailed
                if px.value > 0 and py.value > 0:
                    largest = area
                    source_scale = min(requested, max(1.0, math.sqrt(px.value * py.value / area)))
                    if area >= width * height * .5:
                        break
    except (ObjectLimit, ObjectScanFailed) as error:
        if memo is not None:
            memo['ocr_probe_warning'] = ('ocr_object_limit_exceeded' if isinstance(error, ObjectLimit)
                                          else 'ocr_object_scan_failed')
        return requested  # Full rendering is still bounded by max_ocr_pixels.
    return source_scale


def _axis_panels(ink, rules, dimensions, state=None):
    """Repeated L-shaped axes bound separate plot rows, including tick labels."""
    width, height = ink.size
    groups = []
    for rule in rules:
        y, left, right = rule
        if not width * .18 <= right - left <= width * .55:
            continue
        for group in groups:
            if abs(left - group[0][1]) <= 3 and abs(right - group[0][2]) <= 3:
                if y - group[-1][0] > 3:
                    group.append(rule)
                break
        else:
            groups.append([rule])
    panels = []
    for group in groups:
        if not 3 <= len(group) <= 8:
            continue
        step = median([b[0] - a[0] for a, b in zip(group, group[1:])])
        if (not height * .08 <= step <= height * .25
                or any(abs(b[0] - a[0] - step) > step * .2 for a, b in zip(group, group[1:]))):
            continue
        # A repeated horizontal curve by itself is not an axis. Verify the
        # short vertical rule rising from every left endpoint in the pixels.
        sides = []
        for y, left, _right in group:
            with ink.crop((max(0, left - 1), max(0, round(y - step * .7)), min(width, left + 2), y)) as side:
                _xs, rows = side.getprojection()
                sides.append(sum(bool(value) for value in rows) / max(1, len(rows)))
        if min(sides) < .6:
            continue
        for i, (y, left, right) in enumerate(group):
            top = group[i - 1][0] + step * .2 if i else y - step * 1.1
            box = Box(max(0, left - step * .6) * dimensions[0] / width,
                      max(0, top) * dimensions[1] / height,
                      min(width, right + step * .2) * dimensions[0] / width,
                      min(height, y + step * .2) * dimensions[1] / height)
            if any(min(box.x1, old.x1) > max(box.x0, old.x0)
                   and min(box.y1, old.y1) > max(box.y0, old.y0) for old in panels):
                continue
            panels.append(box)
            if state is not None:
                state.setdefault('ocr_axis_ticks', []).append((left * dimensions[0] / width,
                    y * dimensions[1] / height, right * dimensions[0] / width, step * dimensions[1] / height))
        if len(panels) >= 24:
            break
    return tuple(panels)


def _layout_hints(image, dimensions, *, sparse=False, state=None):
    """Raster rules/panels for THR, at <= 800 px; no neural layout detector."""
    from PIL import Image
    ratio = min(1, 800 / max(image.size))
    size = max(1, round(image.width * ratio)), max(1, round(image.height * ratio))
    with image.resize(size, Image.Resampling.BOX) as small:
        with small.point(lambda p: 255 if p < 180 else 0) as ink:
            width, height = ink.size
            with ink.resize((1, height), Image.Resampling.BOX) as projection:
                amounts = list(projection.get_flattened_data()) if hasattr(projection, "get_flattened_data") else list(projection.getdata())
            rules = []
            for y, amount in enumerate(amounts):
                if amount < 255 * 0.15:
                    continue
                with ink.crop((0, y, width, y + 1)) as row:
                    xs, _ys = row.getprojection()
                start = None
                for x, value in enumerate([*xs, 0]):
                    if value and start is None:
                        start = x
                    elif not value and start is not None:
                        if x - start >= width * 0.18:
                            if not rules or y - rules[-1][0] > 2 or abs(start - rules[-1][1]) > 2:
                                rules.append((y, start, x))
                        start = None
                if len(rules) >= 256:
                    break
            horizontal = [y * dimensions[1] / height for y, left, right in rules
                          if right - left >= width * 0.68 and height * 0.025 < y < height * 0.975]
            with ink.resize((width, 1), Image.Resampling.BOX) as projection:
                amounts = list(projection.get_flattened_data()) if hasattr(projection, "get_flattened_data") else list(projection.getdata())
            vertical = [x * dimensions[0] / width for x, amount in enumerate(amounts)
                        if amount >= 255 * 0.55 and width * 0.025 < x < width * 0.975]
            panels = []
            # At most 256^2 cheap bound comparisons, and <=32 verified panels.
            for i, (top, left, right) in enumerate(rules):
                for bottom, other_left, other_right in rules[i + 1:]:
                    if (bottom - top < height * 0.10 or abs(left - other_left) > 2
                            or abs(right - other_right) > 2):
                        continue
                    sides = []
                    for x in (left, right - 1):
                        with ink.crop((max(0, x - 1), top, min(width, x + 2), bottom)) as side:
                            with side.resize((1, 1), Image.Resampling.BOX) as average:
                                sides.append(average.getpixel((0, 0)))
                    if min(sides) > 255 * 0.50:
                        box = Box(left * dimensions[0] / width, top * dimensions[1] / height,
                                  right * dimensions[0] / width, bottom * dimensions[1] / height)
                        # A thick border creates several near-identical scan rows.
                        # Keep one panel, otherwise every text center has two owners.
                        if not any(max(abs(a - b) for a, b in zip(
                                (box.x0, box.y0, box.x1, box.y1),
                                (old.x0, old.y0, old.x1, old.y1))) <= max(
                                    3 * dimensions[0] / width, min(box.width, box.height) * 0.03)
                                   for old in panels):
                            panels.append(box)
                        break
                if len(panels) >= 32:
                    break
            if sparse and not panels:
                panels = _axis_panels(ink, rules, dimensions, state)
                if panels and state is not None:
                    state['human_row_containers'] = panels
    return tuple(horizontal), tuple(vertical), tuple(panels)


def _parse_tsv(data: bytes, image_size, page_dimensions, settings):
    width, height = image_size
    sx, sy = page_dimensions[0] / width, page_dimensions[1] / height
    groups, confidence, count, characters = {}, 0.0, 0, 0
    for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig")), delimiter="\t",
                              quoting=csv.QUOTE_NONE):
        if row.get("level") != "5":
            continue
        text = (row.get("text") or "").strip()
        if not text:
            continue
        score = float(row["conf"])
        x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
        if not math.isfinite(score) or not 0 <= score <= 100 or w <= 0 or h <= 0:
            continue
        if x < 0 or y < 0 or x + w > width or y + h > height:
            continue
        characters += len(text)
        if characters > settings.max_chars_per_page:
            raise ValueError("char_limit_exceeded")
        key = tuple(row[k] for k in ("block_num", "par_num", "line_num"))
        word = Word(text, Box(x * sx, y * sy, (x + w) * sx, (y + h) * sy))
        word.__dict__["confidence"] = score
        groups.setdefault(key, []).append(word)
        confidence += score * len(text)
        count += len(text)
    lines = _reconstruct_lines(groups.values())
    return lines, confidence / max(1, count)


def _reconstruct_lines(groups):
    """Repair OCR's merged columns and fragmented sentences using word geometry.

    Tesseract line IDs are proposals: some PSM/model/image combinations put an
    entire multi-column row in one line, while others split 'Item 101.' from the
    rest of its sentence. Split large gaps first, then join only nearby aligned
    fragments. Every word is retained exactly once; no extra OCR is required.
    """
    from ._ocr_geometry import reading_box
    fragments = []
    for words in groups:
        heights = [reading_box(word).height for word in words]
        # Typewritten archival scans have shallow ink boxes and two spaces after
        # punctuation. Height alone mistakes those spaces for column gutters,
        # then THR moves an inline numbered clause ahead of its sentence.
        widths = [reading_box(word).width / len(word.text) for word in words if len(word.text) >= 2]
        gap_limit = max(8.0, median(heights) * 1.5,
                        (median(widths) if widths else median(heights) * 0.5) * 5)
        group = [words[0]]
        for previous, word in zip(words, words[1:]):
            if reading_box(word).x0 - reading_box(previous).x1 >= gap_limit:
                fragments.append((union_box([reading_box(w) for w in group]), group))
                group = []
            group.append(word)
        fragments.append((union_box([reading_box(w) for w in group]), group))
    rows = []
    for box, words in sorted(fragments, key=lambda fragment: fragment[0].center_y):
        if rows and abs(box.center_y - rows[-1][0][0].center_y) <= max(
                2.0, min(box.height, rows[-1][0][0].height) * 0.5):
            rows[-1].append((box, words))
        else:
            rows.append([(box, words)])
    merged = []
    for row in rows:
        ordered = sorted(row, key=lambda fragment: fragment[0].x0)
        previous_box, group = ordered[0][0], list(ordered[0][1])
        for box, words in ordered[1:]:
            gap = box.x0 - previous_box.x1
            if 0 <= gap <= max(6.0, min(box.height, previous_box.height) * 0.8):
                group.extend(words)
                previous_box = union_box([previous_box, box])
            else:
                merged.append(group)
                previous_box, group = box, list(words)
        merged.append(group)
    lines = []
    for words in merged:
        text = _word_text(words)
        line = TextLine(text, union_box([word.bbox for word in words]))
        line.__dict__["words"] = tuple(words)  # same lazy Word API as native lines
        if any(hasattr(word, 'reading_bbox') for word in words):
            line.__dict__['reading_bbox'] = union_box([reading_box(word) for word in words])
        lines.append(line)
    return lines


def _word_text(words):
    """Recover separators geometrically; TSV may split a Korean word into syllables."""
    from ._ocr_geometry import reading_box
    def cjk(char):
        return ("\u2e80" <= char <= "\u9fff" or "\uac00" <= char <= "\ud7af"
                or "\u1100" <= char <= "\u11ff")

    text = words[0].text
    for previous, word in zip(words, words[1:]):
        pixel_space = getattr(word, "space_before", None)
        if pixel_space is not None:
            text += (" " if pixel_space else "") + word.text
            continue
        gap = reading_box(word).x0 - reading_box(previous).x1
        close = gap <= 0.35 * min(reading_box(previous).height, reading_box(word).height)
        adjacent = cjk(previous.text[-1]) or cjk(word.text[0]) or word.text[0] in ",.;:!?)]}"
        text += ("" if close and adjacent else " ") + word.text
    return text


def _small_print(image):
    """Only a tiny source bitmap is inspected; photos and large print stay cheap."""
    with image.point(lambda p: 255 if p < 180 else 0) as ink:
        _xs, ys = ink.getprojection()
    heights, start = [], None
    for y, value in enumerate([*ys, 0]):
        if value and start is None:
            start = y
        elif not value and start is not None:
            heights.append(y - start)
            start = None
    return len(heights) >= 3 and median(heights) < 12


def _check_deadline(deadline):
    if deadline is not None and time.monotonic() >= deadline:
        raise TimeoutError


def _recognition_input(page, image, dimensions, settings, *, frame=None, native=False, deadline=None):
    """Raster/table hints and recognition pixels in the same reading frame."""
    from ._ocr_tables import raster_rules, _faint_cells, grid_geometry, grid_only, without_rules
    from . import tables
    _check_deadline(deadline)
    psm = settings.ocr_psm or _segmentation(image, korean='kor' in settings.ocr_languages.casefold().split('+'))
    _check_deadline(deadline)
    state = {}
    state['human_hints'] = _layout_hints(image, dimensions, sparse=psm == 11, state=state)
    _check_deadline(deadline)
    try:
        state['ocr_table_rules'] = raster_rules(image, dimensions)
        if frame is None:
            grids = grid_geometry(page, state)
        else:
            grids = tables.find_cell_groups(*state['ocr_table_rules'])
            # Orthogonal rotations preserve vector cell geometry exactly.
            if abs(frame.angle / 90 - round(frame.angle / 90)) < 1e-8:
                native = grid_geometry(page, {})
                for cells in native:
                    mapped = [frame.to_reading(Box(*cell)) for cell in cells]
                    cells = [(b.x0, b.y0, b.x1, b.y1) for b in mapped]
                    box = Box(*tables.cells_bbox(cells))
                    from ._ocr_tables import _overlap
                    if not any(_overlap(box, Box(*tables.cells_bbox(old))) > .7 for old in grids):
                        grids.append(cells)
        if grids:
            state['ocr_faint_rules'] = raster_rules(image, dimensions, faint=True)
            grids = [_faint_cells(cells, state['ocr_faint_rules']) for cells in grids]
        state['ocr_table_groups'] = grids
    except tables.TooComplex:
        state['ocr_table_rules'], state['ocr_table_groups'] = ((), ()), []
        grids = []
    _check_deadline(deadline)
    if (not settings.ocr_psm and psm == 11 and not state.get('human_row_containers')
            and any(len(cells) >= 4 for cells in grids)):
        psm = 6
        state.pop('human_row_containers', None)
    with io.BytesIO() as stream:
        if (any(len(cells) >= 4 for cells in grids)
                and (not native or 'kor' not in settings.ocr_languages.casefold().split('+')
                     or grid_only(image, grids, dimensions))
                and (not native or settings.ocr == 'force')):
            with without_rules(image, grids, dimensions,
                               softened=bool(frame and abs(frame.angle / 90 - round(frame.angle / 90)) > 1e-8)) as cleaned:
                _check_deadline(deadline)
                cleaned.save(stream, format='PNG', compress_level=1)
            if not settings.ocr_psm:
                psm = 6
        else:
            _check_deadline(deadline)
            image.save(stream, format='PNG', compress_level=1)
        return stream.getvalue(), psm, state


def recover(page, layout, glyphs, settings, memo):
    """Return layout with OCR for missing text, cached independently of export DPI."""
    if "ocr_layout" in memo and memo.get("ocr_native_text") == layout.markdown:
        return memo["ocr_layout"]
    if "ocr_lines" in memo:
        return _compose(page, layout, settings, memo, *memo["ocr_lines"])
    if "ocr_failure" in memo:
        return replace(layout, warnings=(*layout.warnings, memo["ocr_failure"]))
    def failed(code):
        if settings.ocr == "force":
            raise RuntimeError(code)
        warning = memo.get('ocr_probe_warning')
        extra = (warning,) if warning and warning not in layout.warnings else ()
        if memo.get('ocr_runtime_fallback') and 'ocr_runtime_fallback' not in layout.warnings:
            extra = (*extra, 'ocr_runtime_fallback')
        if memo.get('ocr_noise_removed'):
            extra = (*extra, 'ocr_noise_words_removed')
        result = replace(layout, warnings=(*layout.warnings, *extra, code))
        if memo.get("ocr_source_dpi", 300) < 120:
            result = replace(result, warnings=(*result.warnings, "ocr_low_resolution"))
        memo["ocr_failure"] = code
        memo["ocr_layout"] = result
        memo["ocr_native_text"] = layout.markdown
        return result

    candidate_started = time.monotonic()
    try:
        if not _candidate(page, glyphs, settings, memo):
            warning = memo.get("ocr_probe_warning")
            return replace(layout, warnings=(*layout.warnings, warning)) if warning else layout
    except (PdfiumError, OSError):
        return failed("ocr_failed")

    # Admission, runtime initialization and image preparation consume the same
    # page budget as recognition; an existing native-repair deadline is kept.
    deadline = memo.setdefault('ocr_deadline', candidate_started + settings.ocr_timeout)
    if time.monotonic() >= deadline:
        return failed('ocr_timeout')
    from . import _ocr_runtime
    prefix = _ocr_runtime.command(settings)
    if prefix is None:
        return failed("ocr_unavailable")
    if getattr(prefix, 'fallback', False):
        memo['ocr_runtime_fallback'] = True
    if time.monotonic() >= deadline:
        return failed('ocr_timeout')
    width, height = page_size(page)
    budget = min(settings.max_ocr_pixels, settings.max_page_pixels)
    try:
        scale = min(_scan_scale(page, settings.ocr_dpi / 72.0, memo=memo), math.sqrt(budget / (width * height)))
    except (PdfiumError, OSError):
        return failed("ocr_failed")
    if time.monotonic() >= deadline:
        return failed('ocr_timeout')
    # ceil() can exceed the pixel budget; decrease until both sides fit.
    while math.ceil(width * scale) * math.ceil(height * scale) > budget:
        scale *= 0.999
    if scale * 72 < 72:
        return failed("ocr_pixel_limit_exceeded")
    memo["ocr_source_dpi"] = scale * 72
    image = refinement_source = None
    images = []
    frame = None
    dimensions = (width, height)
    try:
        _check_deadline(deadline)
        bitmap = page.render(scale=scale, grayscale=True)
        try:
            _check_deadline(deadline)
            with closing(bitmap.to_pil()) as view:
                _check_deadline(deadline)
                image = view.copy()
                images.append(image)
        finally:
            bitmap.close()
        _check_deadline(deadline)
        refinement_source = image
        if image.width * image.height > budget:
            return failed("ocr_pixel_limit_exceeded")
        # Preserve native text and mask its pixels to prevent duplicate OCR text.
        if glyphs and settings.ocr != "force":
            from PIL import ImageDraw
            draw = ImageDraw.Draw(image)
            for glyph in glyphs:
                draw.rectangle((glyph.x0 * scale - 1, glyph.y0 * scale - 1,
                                glyph.x1 * scale + 1, glyph.y1 * scale + 1), fill=255)
        _check_deadline(deadline)
        low, high = image.getextrema()
        if low == high:
            return failed("ocr_no_text")
        if (scale * 72 < 120 and scale * 144 <= settings.ocr_dpi
                and image.width * image.height * 4 <= budget and _small_print(image)):
            _check_deadline(deadline)
            from PIL import Image
            enlarged = image.resize((image.width * 2, image.height * 2), Image.Resampling.BICUBIC)
            image = enlarged
            images.append(image)
            scale *= 2
            memo["ocr_upscaled"] = True
        _check_deadline(deadline)
        base_image = image
        from ._ocr_geometry import rotate, skew_angle
        angle, gain = skew_angle(base_image)
        _check_deadline(deadline)
        if 4 <= abs(angle) <= 20 and gain >= 1.35:
            image, frame = rotate(base_image, (width, height), angle, budget)
            images.append(image)
            dimensions = frame.size
        _check_deadline(deadline)
        pixels, psm, state = _recognition_input(page, image, dimensions, settings,
                                               frame=frame, native=bool(glyphs), deadline=deadline)
        command = [*prefix, "stdin", "stdout", "-l", settings.ocr_languages,
                   "--oem", "1", "--psm", str(psm), "--dpi", str(round(scale * 72))]
        command.extend(["--tessdata-dir", settings.tessdata_dir or str(_ocr_runtime.TESSDATA)])
        command.extend(["-c", "tessedit_create_tsv=1"])
        env = dict(os.environ, OMP_THREAD_LIMIT="1", OMP_NUM_THREADS="1",
                   SAILING_PDF_OCR_PIXEL_LIMIT=str(budget))
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return failed('ocr_timeout')
        code, output = run_bounded(command, pixels, timeout=remaining,
                                   max_bytes=min(settings.max_json_bytes,
                                                 settings.max_chars_per_page * 256), env=env)
        if code == 77 and settings.tesseract_command == "auto" and len(prefix) > 1:
            _ocr_runtime.native_unavailable()
            fallback = _ocr_runtime.external_command()
            if fallback is None:
                return failed("ocr_unavailable")
            command = [*fallback, *command[len(prefix):]]
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return failed("ocr_timeout")
            memo["ocr_runtime_fallback"] = True
            code, output = run_bounded(command, pixels, timeout=remaining,
                max_bytes=min(settings.max_json_bytes, settings.max_chars_per_page * 256), env=env)
        if code:
            return failed("ocr_failed")
        lines, confidence = _parse_tsv(output, image.size, dimensions, settings)
        sideways = _non_horizontal(lines)
        if sideways or confidence < 65 and sum(len(line.text) for line in lines) >= 20:
            orthogonal = skew_angle(base_image, sideways=True)[0]
            angles = ((orthogonal, orthogonal + 180) if sideways else
                      ((frame.angle if frame else 0) + 180, orthogonal, orthogonal + 180))
            for candidate_angle in angles:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    memo['ocr_geometry_warnings'] = ('ocr_geometry_timeout',)
                    break
                candidate, candidate_frame = rotate(base_image, (width, height), candidate_angle, budget)
                images.append(candidate)
                try:
                    payload, candidate_psm, candidate_state = _recognition_input(
                        page, candidate, candidate_frame.size, settings, frame=candidate_frame, native=bool(glyphs), deadline=deadline)
                except TimeoutError:
                    memo['ocr_geometry_warnings'] = ('ocr_geometry_timeout',)
                    break  # Keep the already recognized original orientation.
                retry = list(command)
                retry[retry.index('--psm') + 1] = str(candidate_psm)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    memo['ocr_geometry_warnings'] = ('ocr_geometry_timeout',)
                    break
                try:
                    code, data = run_bounded(retry, payload, timeout=remaining,
                        max_bytes=min(settings.max_json_bytes, settings.max_chars_per_page * 256), env=env)
                except TimeoutError:
                    memo['ocr_geometry_warnings'] = ('ocr_geometry_timeout',)
                    break
                if code:
                    candidate.close()
                    memo['ocr_geometry_warnings'] = ('ocr_geometry_failed',)
                    continue
                try:
                    alternatives, score = _parse_tsv(data, candidate.size, candidate_frame.size, settings)
                except (UnicodeError, KeyError, csv.Error, ValueError) as error:
                    if str(error) in ('char_limit_exceeded', 'output_limit_exceeded'):
                        raise
                    candidate.close()
                    memo['ocr_geometry_warnings'] = ('ocr_geometry_failed',)
                    continue
                count = lambda values: sum(char.isalnum() for line in values for char in line.text)
                sufficient = count(alternatives) >= max(12, count(lines) * .7)
                improves = (score >= 80 and not _non_horizontal(alternatives)
                            and (score >= confidence + 10 or sideways and score >= confidence - 3))
                if improves:
                    from ._ocr_geometry import preserves_ink
                    conserved = preserves_ink(payload, lines, frame, alternatives, candidate_frame)
                    if conserved is False:
                        sufficient = False
                    elif conserved is True and score >= max(90, confidence + 25):
                        sufficient = True
                if sufficient and improves:
                    if image is not base_image:
                        image.close()
                    image, frame, dimensions = candidate, candidate_frame, candidate_frame.size
                    lines, confidence, command, state = alternatives, score, retry, candidate_state
                    break
                candidate.close()
        if settings.ocr_refine and confidence < 95 and deadline > time.monotonic():
            from ._ocr_geometry import despeckle
            sx, sy = image.width / dimensions[0], image.height / dimensions[1]
            protected = [Box(word.bbox.x0 * sx, word.bbox.y0 * sy, word.bbox.x1 * sx, word.bbox.y1 * sy)
                         for line in lines for word in line.words
                         if getattr(word, 'confidence', 0) >= 85 and sum(c.isalnum() for c in word.text) >= 2]
            cleaned = despeckle(image, protected)
            if cleaned is not None:
                images.append(cleaned)
                try:
                    payload, cleaned_psm, cleaned_state = _recognition_input(
                        page, cleaned, dimensions, settings, frame=frame, native=bool(glyphs), deadline=deadline)
                    retry = list(command)
                    retry[retry.index('--psm') + 1] = str(cleaned_psm)
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError
                    code, data = run_bounded(retry, payload, timeout=remaining,
                        max_bytes=min(settings.max_json_bytes, settings.max_chars_per_page * 256), env=env)
                    if not code:
                        revised, score = _parse_tsv(data, cleaned.size, dimensions, settings)
                        count = lambda values: sum(char.isalnum() for line in values for char in line.text)
                        if score >= max(80, confidence + 2) and count(revised) >= max(12, count(lines) * .95):
                            image, lines, confidence, command, state = cleaned, revised, score, retry, cleaned_state
                            memo['ocr_despeckled'] = True
                except TimeoutError:
                    memo['ocr_geometry_warnings'] = ('ocr_despeckle_timeout',)
                except (UnicodeError, KeyError, csv.Error, ValueError) as error:
                    if str(error) in ('char_limit_exceeded', 'output_limit_exceeded'):
                        raise
                    memo['ocr_geometry_warnings'] = ('ocr_despeckle_failed',)
                if cleaned is not image:
                    cleaned.close()  # Rejected candidates are not needed by later refinements.
        memo.update(state)
        grids = state['ocr_table_groups']
        if settings.ocr_refine and deadline > time.monotonic():
            from ._ocr_refine import refine_punctuation, refine_spacing, refine_words
            lines, refinement_warnings = refine_words(image if frame or memo.get('ocr_despeckled') else refinement_source,
                lines, dimensions, command,
                run=run_bounded, settings=settings, env=env, deadline=deadline,
                low_resolution=memo.get("ocr_source_dpi", 300) < 120)
            from ._ocr_regions import refine_regions
            region_usage = {}
            lines, region_warnings = refine_regions(image, lines, dimensions, grids, command,
                run=run_bounded, settings=settings, env=env, deadline=deadline,
                low_resolution=memo.get("ocr_source_dpi", 300) < 120,
                sparse=command[command.index('--psm') + 1] == '11', usage=region_usage)
            memo['ocr_region_work'] = region_usage
            color_warnings = ()
            color_usage = {}
            if frame is None and confidence < 85 and deadline > time.monotonic():
                from ._ocr_color_text import refine_color_text
                lines, color_warnings = refine_color_text(page, lines, dimensions, glyphs, scale, command,
                    run=run_bounded, settings=settings, env=env, deadline=deadline,
                    frame_budget=64-region_usage.get('frames',0),
                    pixel_budget=budget-region_usage.get('pixels',0),usage=color_usage,memo=memo)
            light_warnings = ()
            light_usage = {}
            if frame is None and confidence < 85 and deadline > time.monotonic():
                from ._ocr_light_text import refine_light_text
                lines, light_warnings = refine_light_text(page, lines, dimensions, glyphs, scale, command,
                    run=run_bounded, settings=settings, env=env, deadline=deadline,
                    frame_budget=64-region_usage.get('frames',0)-color_usage.get('frames',0),
                    pixel_budget=budget-region_usage.get('pixels',0)-color_usage.get('pixels',0),
                    usage=light_usage,memo=memo)
            axis_warnings = ()
            if state.get('ocr_axis_ticks'):
                from ._ocr_axes import refine_axes
                lines, axis_warnings = refine_axes(image, lines, dimensions, state['ocr_axis_ticks'], command,
                    run=run_bounded, settings=settings, env=env, deadline=deadline,
                    frame_budget=64 - region_usage.get('frames', 0) - color_usage.get('frames',0) - light_usage.get('frames',0),
                    pixel_budget=budget - region_usage.get('pixels', 0) - color_usage.get('pixels',0) - light_usage.get('pixels',0), memo=memo)
            punctuation_count = 0
            if deadline > time.monotonic():
                lines, punctuation_count = refine_punctuation(image, lines, dimensions,
                    low_resolution=memo.get("ocr_source_dpi", 300) < 120)
                lines = refine_spacing(image, lines, dimensions)
            memo["ocr_refinement_warnings"] = (*refinement_warnings, *region_warnings, *color_warnings, *light_warnings, *axis_warnings,
                *(("ocr_punctuation_refined",) if punctuation_count else ()))
        elif settings.ocr_refine:
            memo['ocr_refinement_warnings'] = ('ocr_refinement_timeout',)
    except TimeoutError:
        return failed("ocr_timeout")
    except (OSError, PdfiumError, UnicodeError, KeyError, csv.Error):
        return failed("ocr_failed")
    except ValueError as error:
        if str(error) in ("char_limit_exceeded", "output_limit_exceeded"):
            raise
        return failed("ocr_failed")
    finally:
        for owned in images:
            owned.close()
    if not lines:
        return failed("ocr_no_text")
    if frame:
        from ._ocr_geometry import to_source
        lines = to_source(lines, frame)
        memo['ocr_frame'] = frame
    from ._ocr_noise import rejected, without_words
    removed = rejected(lines, glyphs, masked=settings.ocr != 'force')
    if removed:
        memo['ocr_noise_removed'] = tuple(
            (word.text, word.bbox, getattr(word, 'confidence', None), removed[id(word)])
            for line in lines for word in line.words if id(word) in removed
        )
        lines = without_words(lines, removed)
        if not lines:
            return failed('ocr_no_text')
    memo["ocr_lines"] = (lines, confidence)
    return _compose(page, layout, settings, memo, lines, confidence)


def _non_horizontal(lines):
    from ._ocr_geometry import reading_box
    characters, turned = 0, 0
    for line in lines:
        for word in line.words:
            if len(word.text) >= 3:
                characters += len(word.text)
                if reading_box(word).height > reading_box(word).width * 1.5:
                    turned += len(word.text)
    return characters >= 20 and turned >= characters * .60


def _compose(page, layout, settings, memo, lines, confidence):
    from ._human_order import Element, order_elements
    width, height = page_size(page)
    native = [] if settings.ocr == "force" else list(layout.lines)
    combined = [*native, *lines]
    frame = memo.get('ocr_frame')
    physical_by_id = {}
    if frame:
        from ._ocr_geometry import to_reading
        working = [to_reading(line, frame) for line in combined]
        all_ocr = memo.get('ocr_lines', (lines, 0))[0]
        if all_ocr:
            original_body = union_box([line.bbox for line in all_ocr])
            reading_body = union_box([getattr(line, 'reading_bbox', frame.to_reading(line.bbox)) for line in all_ocr])
            memo['ocr_source_body'], memo['ocr_reading_body'] = original_body, reading_body
            horizontal, vertical, containers = memo['human_hints']
            memo['human_hints'] = (tuple(sorted(set((*horizontal, reading_body.y0 - 2, reading_body.y1 + 2)))),
                                   vertical, containers)
            for index, line in enumerate(native):
                box = frame.exterior(line.bbox, original_body, reading_body)
                if box is None:
                    continue
                # Header/footer text outside a rotated scan keeps its page-level
                # position; only the raster body's reading frame is rotated.
                working[index] = TextLine(line.text, box)
        physical_by_id = {id(current): original for current, original in zip(working, combined)}
        width, height = frame.size
    else:
        working = combined
    horizontal, vertical, containers = memo["human_hints"]
    # Adding a raster label must not split an already reconstructed native
    # paragraph into separate columns. Order its lines as one geometric unit,
    # then expand the exact original payloads for paragraph/word APIs.
    units, assigned = [], set()
    native_positions = {id(line): i for i, line in enumerate(native)}
    for paragraph in layout.paragraphs if native else ():
        indices = tuple(native_positions.get(id(line)) for line in paragraph.lines)
        if (len(indices) > 1 and all(i is not None and i not in assigned for i in indices)
                and len(set(indices)) == len(indices)):
            units.append(indices)
            assigned.update(indices)
    raster_groups = {}
    for index, line in enumerate(working[len(native):], len(native)):
        token = getattr(line, 'raster_prose_group', None)
        if token is not None:
            raster_groups.setdefault(token, []).append(index)
    for indices in raster_groups.values():
        if len(indices) > 1 and all(i not in assigned for i in indices):
            units.append(tuple(indices))
            assigned.update(indices)
    units.extend((i,) for i in range(len(working)) if i not in assigned)
    units.sort(key=lambda indices: min(indices))
    ordered = order_elements([Element(i, union_box([working[k].bbox for k in indices]),
                                      ' '.join(working[k].text for k in indices),
                                      'axis_label' if any(getattr(working[k], 'axis_label', False) for k in indices) else 'text')
                              for i, indices in enumerate(units)],
                             width, height, horizontal=horizontal, vertical=vertical,
                             containers=containers, row_containers=memo.get('human_row_containers', ()))
    blocks, zone_paths, sources = [], {}, {}
    ocr_working_ids = {id(line) for line in working[len(native):]}
    group, previous, previous_paragraph = [], None, False
    def append_group(group, path):
        # Re-sorting by line center in paragraph_blocks would undo the verified
        # tick-row order when one OCR box is unusually tall. Keep each plot as
        # one unit with the exact THR line order and original word coordinates.
        if group and path.endswith('.rows'):
            additions = [Paragraph(' '.join(line.text for line in group),
                                   union_box([line.bbox for line in group]), tuple(group))]
        else:
            additions = paragraph_blocks(group, settings)
            if len(additions) > 1 and ocr_working_ids:
                from ._ocr_paragraphs import rejoin_ink_size_boundaries
                additions = rejoin_ink_size_boundaries(additions, settings, ocr_working_ids)
        for block in additions:
            blocks.append(block)
            zone_paths[id(block)] = path
    for key, path in zip(ordered.keys, ordered.paths):
        native_paragraph = len(units[key]) > 1
        if previous is not None and (path != previous or native_paragraph or previous_paragraph):
            append_group(group, previous)
            group = []
        group.extend(working[i] for i in units[key])
        previous = path
        previous_paragraph = native_paragraph
    if group:
        append_group(group, previous)
    if frame:
        mapped, mapped_paths = [], {}
        bounds = memo.setdefault('human_block_boxes', {})
        for block in blocks:
            original_lines = tuple(physical_by_id[id(line)] for line in block.lines)
            physical = Paragraph(block.text, union_box([line.bbox for line in original_lines]), original_lines)
            mapped.append(physical)
            mapped_paths[id(physical)] = zone_paths[id(block)]
            bounds[physical.text, physical.bbox] = block.bbox
        blocks, zone_paths = mapped, mapped_paths
    ocr_line_ids = {id(line) for line in lines}
    for block in blocks:
        flags = [id(line) in ocr_line_ids for line in block.lines]
        sources[id(block)] = "ocr" if all(flags) else "hybrid" if any(flags) else "native"
    memo["human_paths"], memo["human_sources"] = zone_paths, sources
    # Keep line ownership for the public word API. Overlapping paragraph boxes
    # are not sufficient to reassign words after the block order is final.
    memo['human_block_lines'] = {(block.text, block.bbox): block.lines for block in blocks}
    memo['human_reading_lines'] = tuple(line for block in blocks for line in block.lines)
    warnings = [warning for warning in layout.warnings if warning != "no_text_layer"]
    warnings.append("ocr_applied")
    if memo.get("ocr_runtime_fallback"):
        warnings.append("ocr_runtime_fallback")
    warnings.extend(memo.get("ocr_refinement_warnings", ()))
    warnings.extend(memo.get('ocr_geometry_warnings', ()))
    if memo.get('ocr_noise_removed'):
        warnings.append('ocr_noise_words_removed')
    probe_warning = memo.get('ocr_probe_warning')
    if probe_warning and probe_warning not in warnings:
        warnings.append(probe_warning)
    if memo.get('ocr_despeckled'):
        warnings.append('ocr_despeckled')
    if memo.get("ocr_source_dpi", 300) < 120:
        warnings.append("ocr_low_resolution")
    if memo.get("ocr_upscaled"):
        warnings.append("ocr_upscaled")
    if frame:
        if round(frame.angle / 90) % 4:
            warnings.append('ocr_orientation_corrected')
        if abs(frame.angle - round(frame.angle / 90) * 90) >= .5:
            warnings.append('ocr_deskewed')
    warnings.extend(ordered.warnings)
    if confidence < settings.ocr_min_confidence:
        warnings.append("ocr_low_confidence")
    if _non_horizontal(lines):
        warnings.append("ocr_orientation_uncertain")
    result = LayoutResult(layout.number, "ocr" if not native else "hybrid_ocr", None,
                          confidence / 100, "\n\n".join(block.text for block in blocks),
                          (*native, *lines), tuple(warnings), tuple(blocks))
    memo["ocr_layout"] = result
    memo["ocr_native_text"] = layout.markdown
    return result
