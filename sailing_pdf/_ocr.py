# SPDX-License-Identifier: Apache-2.0
"""Lazy, local Tesseract OCR. No model downloads or extra Python dependencies."""
from __future__ import annotations

import csv
import io
import math
import os
import time
from dataclasses import replace

from ._engine import PdfiumError, pdfium_raw
from ._process import run_bounded
from .paper_columnfix import (Box, LayoutResult, TextLine, Word, page_objects,
                              page_size, union_box, median, paragraph_blocks)


def _segmentation(image):
    """Cheap ink projections avoid Tesseract's poor automatic Korean segmentation.

    A reduced bitmap is inspected in C by Pillow. A persistent internal gutter
    needs automatic column segmentation (PSM 3); a single text region uses PSM 6.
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


def _candidate(page, glyphs, settings):
    if settings.ocr == "off":
        return False
    if settings.ocr == "force":
        return True
    if not hasattr(page, "get_objects"):
        # A lightweight page with no raster objects does not need to be reloaded.
        return False
    width, height = page_size(page)
    # Do not OCR truly blank pages, signatures, small logos or vector-only pages.
    from .paper_columnfix import apply_rect, visible_matrix
    for obj, parent in page_objects(page, (pdfium_raw.FPDF_PAGEOBJ_IMAGE,)):
        bounds = obj.get_bounds()
        if parent:
            bounds = apply_rect(parent, bounds)
        box = Box(*apply_rect(visible_matrix(page), bounds))
        if _uncovered_scan(box, glyphs, width, height):
            return True
    return False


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
    from .paper_columnfix import apply_rect, multiply, visible_matrix
    width, height = page_size(page)
    visible = visible_matrix(page)
    budget = 20_000

    def scan(parent, form=False, depth=0, transform=None):
        nonlocal budget
        count = (pdfium_raw.FPDFFormObj_CountObjects(parent) if form else
                 pdfium_raw.FPDFPage_CountObjects(parent))
        get = pdfium_raw.FPDFFormObj_GetObject if form else pdfium_raw.FPDFPage_GetObject
        for index in range(max(0, count)):
            budget -= 1
            if budget < 0:
                memo["ocr_probe_warning"] = "ocr_object_limit_exceeded"
                return False
            obj = get(parent, index)
            kind = pdfium_raw.FPDFPageObj_GetType(obj) if obj else 0
            if kind == pdfium_raw.FPDF_PAGEOBJ_IMAGE:
                coords = [ctypes.c_float() for _ in range(4)]
                if not pdfium_raw.FPDFPageObj_GetBounds(obj, *coords):
                    memo["ocr_probe_warning"] = "ocr_object_scan_failed"
                    return True
                box = tuple(value.value for value in coords)
                if transform:
                    box = apply_rect(transform, box)
                if _uncovered_scan(Box(*apply_rect(visible, box)), glyphs, width, height):
                    return True
            if kind == pdfium_raw.FPDF_PAGEOBJ_FORM and depth < 14:
                matrix = pdfium_raw.FS_MATRIX()
                if not pdfium_raw.FPDFPageObj_GetMatrix(obj, matrix):
                    return True
                local = (matrix.a, matrix.b, matrix.c, matrix.d, matrix.e, matrix.f)
                nested = multiply(local, transform) if transform else local
                if scan(obj, True, depth + 1, nested):
                    return True
        return False

    memo["ocr_has_images"] = scan(page.raw)
    return memo["ocr_has_images"]


def _scan_scale(page, requested):
    """Do not upsample a dominant scan: it costs memory and can harm recognition."""
    from .paper_columnfix import apply_rect, visible_matrix
    width, height = page_size(page)
    for obj, parent in page_objects(page, (pdfium_raw.FPDF_PAGEOBJ_IMAGE,)):
        bounds = obj.get_bounds()
        if parent:
            bounds = apply_rect(parent, bounds)
        box = Box(*apply_rect(visible_matrix(page), bounds))
        area = box.width * box.height
        if area >= width * height * 0.5:
            px, py = obj.get_px_size()
            if px > 0 and py > 0:
                return min(requested, max(1.0, math.sqrt(px * py / area)))
    return requested


def _layout_hints(image, dimensions):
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
    fragments = []
    for words in groups:
        heights = [word.bbox.height for word in words]
        # Typewritten archival scans have shallow ink boxes and two spaces after
        # punctuation. Height alone mistakes those spaces for column gutters,
        # then THR moves an inline numbered clause ahead of its sentence.
        widths = [word.bbox.width / len(word.text) for word in words if len(word.text) >= 2]
        gap_limit = max(8.0, median(heights) * 1.5,
                        (median(widths) if widths else median(heights) * 0.5) * 5)
        group = [words[0]]
        for previous, word in zip(words, words[1:]):
            if word.bbox.x0 - previous.bbox.x1 >= gap_limit:
                fragments.append((union_box([w.bbox for w in group]), group))
                group = []
            group.append(word)
        fragments.append((union_box([w.bbox for w in group]), group))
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
        lines.append(line)
    return lines


def _word_text(words):
    """Recover separators geometrically; TSV may split a Korean word into syllables."""
    def cjk(char):
        return ("\u2e80" <= char <= "\u9fff" or "\uac00" <= char <= "\ud7af"
                or "\u1100" <= char <= "\u11ff")

    text = words[0].text
    for previous, word in zip(words, words[1:]):
        pixel_space = getattr(word, "space_before", None)
        if pixel_space is not None:
            text += (" " if pixel_space else "") + word.text
            continue
        gap = word.bbox.x0 - previous.bbox.x1
        close = gap <= 0.35 * min(previous.bbox.height, word.bbox.height)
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
        result = replace(layout, warnings=(*layout.warnings, code))
        if memo.get("ocr_source_dpi", 300) < 120:
            result = replace(result, warnings=(*result.warnings, "ocr_low_resolution"))
        memo["ocr_failure"] = code
        memo["ocr_layout"] = result
        memo["ocr_native_text"] = layout.markdown
        return result

    try:
        if not _candidate(page, glyphs, settings):
            warning = memo.get("ocr_probe_warning")
            return replace(layout, warnings=(*layout.warnings, warning)) if warning else layout
    except (PdfiumError, OSError):
        return failed("ocr_failed")

    from . import _ocr_runtime
    prefix = _ocr_runtime.command(settings)
    if prefix is None:
        return failed("ocr_unavailable")
    width, height = page_size(page)
    budget = min(settings.max_ocr_pixels, settings.max_page_pixels)
    try:
        scale = min(_scan_scale(page, settings.ocr_dpi / 72.0), math.sqrt(budget / (width * height)))
    except (PdfiumError, OSError):
        return failed("ocr_failed")
    # ceil() can exceed the pixel budget; decrease until both sides fit.
    while math.ceil(width * scale) * math.ceil(height * scale) > budget:
        scale *= 0.999
    if scale * 72 < 72:
        return failed("ocr_pixel_limit_exceeded")
    memo["ocr_source_dpi"] = scale * 72
    image = refinement_source = None
    try:
        bitmap = page.render(scale=scale, grayscale=True)
        try:
            image = bitmap.to_pil().copy()
        finally:
            bitmap.close()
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
        if (scale * 72 < 120 and scale * 144 <= settings.ocr_dpi
                and image.width * image.height * 4 <= budget and _small_print(image)):
            from PIL import Image
            enlarged = image.resize((image.width * 2, image.height * 2), Image.Resampling.BICUBIC)
            image = enlarged
            scale *= 2
            memo["ocr_upscaled"] = True
        # Tesseract PSM 3 can mistake Korean multi-column lines for vertical
        # fragments. PSM 6 recognizes their words reliably; THR reconstructs the
        # columns from those word boxes, without a second recognition pass.
        psm = settings.ocr_psm or (6 if "kor" in settings.ocr_languages.casefold().split("+")
                                   else _segmentation(image))
        memo["human_hints"] = _layout_hints(image, (width, height))
        from ._ocr_tables import raster_rules
        from .tables import TooComplex
        try:
            memo["ocr_table_rules"] = raster_rules(image, (width, height))
            from ._ocr_tables import _faint_cells, grid_geometry, grid_only, without_rules
            grids = grid_geometry(page, memo)
            if grids:
                memo["ocr_faint_rules"] = raster_rules(image, (width, height), faint=True)
                grids = memo["ocr_table_groups"] = [
                    _faint_cells(cells, memo["ocr_faint_rules"]) for cells in grids]
        except TooComplex:
            memo["ocr_table_rules"] = ((), ())
            grids = []
        with io.BytesIO() as stream:
            if (any(len(cells) >= 4 for cells in grids)
                    and (not glyphs or "kor" not in settings.ocr_languages.casefold().split("+")
                         or grid_only(image, grids, (width, height)))
                    and (not glyphs or settings.ocr == "force")):
                with without_rules(image, grids, (width, height)) as cleaned:
                    cleaned.save(stream, format="PNG", compress_level=1)
                if not settings.ocr_psm:
                    psm = 6
            else:
                image.save(stream, format="PNG", compress_level=1)
            pixels = stream.getvalue()
        command = [*prefix, "stdin", "stdout", "-l", settings.ocr_languages,
                   "--oem", "1", "--psm", str(psm), "--dpi", str(round(scale * 72))]
        command.extend(["--tessdata-dir", settings.tessdata_dir or str(_ocr_runtime.TESSDATA)])
        command.extend(["-c", "tessedit_create_tsv=1"])
        env = dict(os.environ, OMP_THREAD_LIMIT="1", OMP_NUM_THREADS="1",
                   SAILING_PDF_OCR_PIXEL_LIMIT=str(budget))
        deadline = time.monotonic() + settings.ocr_timeout
        code, output = run_bounded(command, pixels, timeout=settings.ocr_timeout,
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
            code, output = run_bounded(command, pixels, timeout=remaining,
                max_bytes=min(settings.max_json_bytes, settings.max_chars_per_page * 256), env=env)
            memo["ocr_runtime_fallback"] = True
        if code:
            return failed("ocr_failed")
        lines, confidence = _parse_tsv(output, image.size, (width, height), settings)
        if settings.ocr_refine:
            from ._ocr_refine import refine_punctuation, refine_spacing, refine_words
            lines, refinement_warnings = refine_words(refinement_source, lines, (width, height), command,
                run=run_bounded, settings=settings, env=env, deadline=deadline,
                low_resolution=memo.get("ocr_source_dpi", 300) < 120)
            from ._ocr_regions import refine_regions
            lines, region_warnings = refine_regions(image, lines, (width, height), grids, command,
                run=run_bounded, settings=settings, env=env, deadline=deadline,
                low_resolution=memo.get("ocr_source_dpi", 300) < 120)
            lines, punctuation_count = refine_punctuation(image, lines, (width, height),
                low_resolution=memo.get("ocr_source_dpi", 300) < 120)
            lines = refine_spacing(image, lines, (width, height))
            memo["ocr_refinement_warnings"] = (*refinement_warnings, *region_warnings,
                *(("ocr_punctuation_refined",) if punctuation_count else ()))
    except TimeoutError:
        return failed("ocr_timeout")
    except (OSError, PdfiumError, UnicodeError, KeyError, csv.Error):
        return failed("ocr_failed")
    except ValueError as error:
        if str(error) in ("char_limit_exceeded", "output_limit_exceeded"):
            raise
        return failed("ocr_failed")
    finally:
        if image is not None:
            image.close()
        if refinement_source is not None and refinement_source is not image:
            refinement_source.close()
    if not lines:
        return failed("ocr_no_text")
    memo["ocr_lines"] = (lines, confidence)
    return _compose(page, layout, settings, memo, lines, confidence)


def _compose(page, layout, settings, memo, lines, confidence):
    from ._human_order import Element, order_elements
    width, height = page_size(page)
    native = [] if settings.ocr == "force" else list(layout.lines)
    combined = [*native, *lines]
    horizontal, vertical, containers = memo["human_hints"]
    ordered = order_elements([Element(i, line.bbox, line.text) for i, line in enumerate(combined)],
                             width, height, horizontal=horizontal, vertical=vertical,
                             containers=containers)
    blocks, zone_paths, sources = [], {}, {}
    group, previous = [], None
    for key, path in zip(ordered.keys, ordered.paths):
        if previous is not None and path != previous:
            for block in paragraph_blocks(group, settings):
                blocks.append(block)
                zone_paths[id(block)] = previous
            group = []
        group.append(combined[key])
        previous = path
    for block in paragraph_blocks(group, settings):
        blocks.append(block)
        zone_paths[id(block)] = previous
    ocr_line_ids = {id(line) for line in lines}
    for block in blocks:
        flags = [id(line) in ocr_line_ids for line in block.lines]
        sources[id(block)] = "ocr" if all(flags) else "hybrid" if any(flags) else "native"
    memo["human_paths"], memo["human_sources"] = zone_paths, sources
    warnings = [warning for warning in layout.warnings if warning != "no_text_layer"]
    warnings.append("ocr_applied")
    if memo.get("ocr_runtime_fallback"):
        warnings.append("ocr_runtime_fallback")
    warnings.extend(memo.get("ocr_refinement_warnings", ()))
    if memo.get("ocr_source_dpi", 300) < 120:
        warnings.append("ocr_low_resolution")
    if memo.get("ocr_upscaled"):
        warnings.append("ocr_upscaled")
    warnings.extend(ordered.warnings)
    if confidence < settings.ocr_min_confidence:
        warnings.append("ocr_low_confidence")
    result = LayoutResult(layout.number, "ocr" if not native else "hybrid_ocr", None,
                          confidence / 100, "\n\n".join(block.text for block in blocks),
                          (*native, *lines), tuple(warnings), tuple(blocks))
    memo["ocr_layout"] = result
    memo["ocr_native_text"] = layout.markdown
    return result
