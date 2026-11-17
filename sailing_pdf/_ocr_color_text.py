# SPDX-License-Identifier: Apache-2.0
"""Bounded detection of aligned colored text; no document-specific coordinates."""

from contextlib import ExitStack, closing
import csv
import ctypes
import io
import math
import time
import weakref

from .paper_columnfix import (
    Box,
    TextLine,
    Word,
    apply_rect,
    median,
    multiply,
    union_box,
    visible_matrix,
)
from ._engine import PdfiumError, pdfium, pdfium_raw as raw
from ._ocr_frames import release_frames

MAX_DETECT_PIXELS = 1_000_000
MAX_RUNS = 50000
MAX_LINES = 128
MAX_REGIONS = 8
MAX_REGION_PIXELS = 65536
MAX_IMAGES = 4
MAX_WORDS = 10000
MAX_COMPARE_WORK = 250000


class ColorLimit(Exception):
    pass


def _check(deadline):
    if time.monotonic() >= deadline:
        raise TimeoutError


def saturation(image):
    """Color contrast retains colored strokes while excluding neutral stars."""
    from PIL import ImageChops

    channels = image.split()
    try:
        with (
            closing(ImageChops.lighter(channels[0], channels[1])) as rg_high,
            closing(ImageChops.darker(channels[0], channels[1])) as rg_low,
        ):
            with (
                closing(ImageChops.lighter(rg_high, channels[2])) as high,
                closing(ImageChops.darker(rg_low, channels[2])) as low,
            ):
                return ImageChops.subtract(high, low)
    finally:
        for channel in channels:
            channel.close()


def _connected_mask(mask):
    from PIL import ImageChops

    grown = mask.copy()
    try:
        for dx, dy in ((1, 0), (2, 0), (4, 0), (0, 1)):
            with closing(ImageChops.offset(grown, dx, dy)) as shifted:
                if dx:
                    shifted.paste(0, (0, 0, dx, shifted.height))
                if dy:
                    shifted.paste(0, (0, 0, shifted.width, dy))
                merged = ImageChops.lighter(grown, shifted)
            grown.close()
            grown = merged
        return grown
    except BaseException:
        grown.close()
        raise


def _components(mask, deadline, work):
    """Row runs use native byte searches instead of a Python pixel set."""
    data, width, height = mask.tobytes(), mask.width, mask.height
    parents, bounds, previous = [], [], []

    def root(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    for y in range(height):
        if y % 16 == 0:
            _check(deadline)
        start, end, current, cursor = y * width, (y + 1) * width, [], 0
        x = data.find(b"\xff", start, end)
        while x >= 0:
            stop = data.find(b"\x00", x, end)
            if stop < 0:
                stop = end
            if len(parents) >= MAX_RUNS:
                raise ColorLimit
            left, right, index = x - start, stop - start, len(parents)
            parents.append(index)
            bounds.append([left, y, right, y + 1])
            while cursor < len(previous) and previous[cursor][1] < left:
                cursor += 1
            pos = cursor
            while pos < len(previous) and previous[pos][0] <= right:
                a, b = root(index), root(previous[pos][2])
                if a != b:
                    parents[a] = b
                    aa, bb = bounds[a], bounds[b]
                    bounds[b] = [
                        min(aa[0], bb[0]),
                        min(aa[1], bb[1]),
                        max(aa[2], bb[2]),
                        max(aa[3], bb[3]),
                    ]
                pos += 1
            current.append((left, right, index))
            x = data.find(b"\xff", stop, end)
        previous = current
    work["runs"] = work.get("runs", 0) + len(parents)
    return [box for i, box in enumerate(bounds) if parents[i] == i]


def find_regions(image, *, deadline, work=None):
    """At least two similarly sized, aligned horizontal color-stroke rows."""
    work = {} if work is None else work
    _check(deadline)
    if image.mode != "RGB" or image.width * image.height > MAX_DETECT_PIXELS:
        raise ColorLimit
    lines = []
    with closing(saturation(image)) as contrast:
        if contrast.getextrema()[1] < 48:
            return []
        with (
            closing(contrast.point(lambda p: 255 if p >= 48 else 0)) as mask,
            closing(_connected_mask(mask)) as connected,
        ):
            for box in _components(connected, deadline, work):
                x0, y0, x1, y1 = box
                if not (4 <= y1 - y0 <= 25 and x1 - x0 >= max(24, (y1 - y0) * 3)):
                    continue
                with closing(mask.crop(box)) as crop:
                    ink = crop.getbbox()
                    if ink is None:
                        continue
                    left, top, right, bottom = ink
                    box = (x0 + left, y0 + top, x0 + right, y0 + bottom)
                    density = crop.histogram()[255] / (crop.width * crop.height)
                if not 0.08 <= density <= 0.65:
                    continue
                lines.append(box)
                if len(lines) > MAX_LINES:
                    raise ColorLimit
    _check(deadline)
    groups = []
    for box in sorted(lines, key=lambda b: (b[1], b[0])):
        height = box[3] - box[1]
        for group in reversed(groups):
            last = group[-1]
            prior = last[3] - last[1]
            if (
                0 <= box[1] - last[3] <= max(6, prior * 2)
                and abs(box[0] - last[0]) <= max(3, min(height, prior) * 0.6)
                and 0.6 <= height / prior <= 1.6
            ):
                group.append(box)
                break
        else:
            groups.append([box])
    regions = []
    region_heights = []
    region_rows = []
    for group in groups:
        if len(group) < 2:
            continue
        box = (
            max(0, min(b[0] for b in group) - 3),
            max(0, min(b[1] for b in group) - 3),
            min(image.width, max(b[2] for b in group) + 3),
            min(image.height, max(b[3] for b in group) + 3),
        )
        if (box[2] - box[0]) * (box[3] - box[1]) > MAX_REGION_PIXELS:
            continue
        regions.append(box)
        region_heights.append(median([b[3] - b[1] for b in group]))
        region_rows.append(group)
        if len(regions) >= MAX_REGIONS:
            break
    work.update(
        lines=len(lines),
        regions=len(regions),
        region_heights=region_heights,
        region_rows=region_rows,
    )
    return regions


# Image metadata by object handle, per loaded page. PDFium may decode a scanned
# image to report it (tens of milliseconds), and each OCR page asks for the color
# and the light text refinement.
_METADATA = weakref.WeakKeyDictionary()


def _metadata(page, obj):
    """``(found, metadata)`` of an image object, asked of PDFium once per page."""
    cache = _METADATA.get(page)
    if cache is None:
        cache = _METADATA[page] = {}
    key = ctypes.cast(obj, ctypes.c_void_p).value
    entry = cache.get(key)
    if entry is None:
        meta = raw.FPDF_IMAGEOBJ_METADATA()
        entry = cache[key] = (bool(raw.FPDFImageObj_GetImageMetadata(obj, page.raw, ctypes.byref(meta))), meta)
    return entry


def _image_boxes(page, dimensions, glyphs, deadline, *, include_gray=False, native_sizes=None):
    from ._ocr_objects import images

    width, height = dimensions
    visible = visible_matrix(page)
    found = {}
    glyph_budget = 4_000_000
    for obj, parent in images(page):
        _check(deadline)
        values = [ctypes.c_float() for _ in range(4)]
        if not raw.FPDFPageObj_GetBounds(obj, *(ctypes.byref(v) for v in values)):
            continue
        box = tuple(v.value for v in values)
        if parent:
            box = apply_rect(parent, box)
        box = Box(*apply_rect(visible, box))
        original_box = box
        if not all(math.isfinite(v) for v in (box.x0, box.y0, box.x1, box.y1)):
            continue
        box = Box(
            max(0, box.x0), max(0, box.y0), min(width, box.x1), min(height, box.y1)
        )
        area = box.width * box.height
        if (
            not all(math.isfinite(v) for v in (box.x0, box.y0, box.x1, box.y1))
            or area < width * height * 0.05
        ):
            continue
        # Gray images are passed over, unless included; the metadata is asked only
        # for an image that the tests above keep (all of them are independent).
        if not include_gray:
            known, meta = _metadata(page, obj)
            if known and meta.colorspace == raw.FPDF_COLORSPACE_DEVICEGRAY:
                continue
        glyph_budget -= len(glyphs)
        if glyph_budget < 0:
            raise ColorLimit
        inside = [
            g
            for g in glyphs
            if box.x0 <= (g.x0 + g.x1) / 2 <= box.x1 and box.y0 <= g.cy <= box.y1
        ]
        if (
            len(inside) >= 64
            and (covered := union_box([g.bbox for g in inside])).width * covered.height
            >= area * 0.35
        ):
            continue
        found[box] = area
        meta = _metadata(page, obj)[1] if native_sizes is not None and box == original_box else None
        if meta is not None and meta.width > 0 and meta.height > 0:
            matrix = raw.FS_MATRIX()
            if raw.FPDFPageObj_GetMatrix(obj, ctypes.byref(matrix)):
                local = (matrix.a, matrix.b, matrix.c, matrix.d, matrix.e, matrix.f)
                transformed = multiply(multiply(local, parent), visible) if parent else multiply(local, visible)
                a, b, c, d, _e, _f = transformed
                if a > 0 and d < 0 and abs(b) + abs(c) <= max(a, -d) * 1e-6:
                    native_sizes[box] = (meta.width, meta.height)
    selected = []
    for box in sorted(found, key=found.get, reverse=True):
        for index, old in enumerate(selected):
            if (
                _overlap(box, old) > 0.98
                and min(found[box], old.width * old.height)
                / max(found[box], old.width * old.height)
                > 0.98
            ):
                selected[index] = union_box([box, old])
                break  # One painted crop includes both overlapping image objects.
        else:
            selected.append(box)
            if len(selected) >= MAX_IMAGES:
                break
    return selected


def _overlap(a, b):
    area = max(0, min(a.x1, b.x1) - max(a.x0, b.x0)) * max(
        0, min(a.y1, b.y1) - max(a.y0, b.y0)
    )
    return area / max(1e-9, min(a.width * a.height, b.width * b.height))


def refine_color_text(
    page,
    lines,
    dimensions,
    glyphs,
    scale,
    command,
    *,
    run,
    settings,
    env,
    deadline,
    frame_budget,
    pixel_budget,
    usage=None,
    memo=None,
    light=False,
):
    """Add only two agreeing high-confidence rows from evidenced color strokes."""
    from PIL import Image, ImageDraw, ImageOps
    from ._ocr_objects import ObjectLimit, ObjectScanFailed
    from ._ocr_regions import _frame_words
    from ._ocr_tables import _word_rows

    prefix = "ocr_light_text" if light else "ocr_color_text"
    variants = 4 if light else 2
    detector_function = find_regions
    if light:
        from ._ocr_light_text import find_regions as detector_function

    if not isinstance(page, pdfium.PdfPage):
        return lines, ()
    frames, jobs, geometry = [], [], ()
    work = dict(
        render_pixels=0, frame_pixels=0, frames=0, images=0, accepted=0, limited=False
    )
    if light:
        work.update(graphic_probe_pixels=0, graphic_probes=0, removed_graphic_words=0)
    if memo is not None:
        memo[prefix + "_work"] = work
    compare_work = 0
    try:
        _check(deadline)
        if frame_budget < variants or pixel_budget <= 0 or len(glyphs) > 20000:
            raise ColorLimit
        if len(lines) > MAX_WORDS:
            raise ColorLimit
        existing_words = []
        for line in lines:
            existing_words.extend(line.words)
            if len(existing_words) > MAX_WORDS:
                raise ColorLimit

        def charge(count):
            nonlocal compare_work
            compare_work += count
            if compare_work > MAX_COMPARE_WORK:
                raise ColorLimit

        width, height = dimensions
        if (
            not math.isfinite(scale)
            or scale <= 0
            or not all(math.isfinite(v) and v > 0 for v in dimensions)
        ):
            raise ColorLimit
        native_sizes = {} if light else None
        for box in _image_boxes(page, dimensions, glyphs, deadline, include_gray=light,
                                native_sizes=native_sizes):
            _check(deadline)
            # PDFium rounds crop margins upward; keep integer-pixel origins.
            margins = tuple(
                math.ceil(v * scale)
                for v in (box.x0, height - box.y1, width - box.x1, box.y0)
            )
            w, h = (
                math.ceil(width * scale) - margins[0] - margins[2],
                math.ceil(height * scale) - margins[1] - margins[3],
            )
            sx = sy = scale
            left, top = margins[0], margins[3]
            aligned = native_sizes.get(box) if light else None
            if aligned:
                w, h = aligned
                sx, sy = w / box.width, h / box.height
                left, top = box.x0 * sx, box.y0 * sy
            cost = w * h
            if (
                min(w, h) < 8
                or cost <= 0
                or work["render_pixels"] + cost > MAX_DETECT_PIXELS
                or work["render_pixels"] + work["frame_pixels"] + work.get("graphic_probe_pixels", 0) + cost > pixel_budget
            ):
                work["limited"] = True
                continue
            crop = tuple(
                math.nextafter(v / scale, -math.inf) if v else 0 for v in margins
            )
            work["render_pixels"] += cost
            if aligned:
                from ._ocr_light_text import render_aligned
                bitmap = render_aligned(page, box, aligned)
            else:
                bitmap = page.render(scale=scale, crop=crop, grayscale=False)
            try:
                _check(deadline)
                if bitmap.width != w or bitmap.height != h:
                    continue
                with (
                    closing(bitmap.to_pil()) as view,
                    closing(view.convert("RGB")) as rgb,
                ):
                    draw = ImageDraw.Draw(rgb)
                    for g in glyphs:
                        if (
                            g.x1 >= box.x0
                            and g.x0 <= box.x1
                            and g.y1 >= box.y0
                            and g.y0 <= box.y1
                        ):
                            draw.rectangle(
                                (
                                    g.x0 * sx - left - 1,
                                    g.y0 * sy - top - 1,
                                    g.x1 * sx - left + 1,
                                    g.y1 * sy - top + 1,
                                ),
                                fill="black" if light else "white",
                            )
                    del draw
                    detector = {}
                    regions = detector_function(rgb, deadline=deadline, work=detector)
                    work["images"] += 1
                    graphic_ids = ()
                    if light and regions:
                        from ._ocr_light_text import graphic_candidates
                        graphic_ids = tuple(graphic_candidates(
                            rgb, lines, left=left, top=top, sx=sx, sy=sy, deadline=deadline,
                            work=work, pixel_budget=pixel_budget - work["render_pixels"]
                            - work["frame_pixels"] - work["graphic_probe_pixels"]))
                    for index, bounds in enumerate(regions):
                        _check(deadline)
                        covered = []
                        for row in detector["region_rows"][index]:
                            charge(len(existing_words))
                            row_box = Box(
                                (left + row[0]) / sx,
                                (top + row[1]) / sy,
                                (left + row[2]) / sx,
                                (top + row[3]) / sy,
                            )
                            known = [
                                word
                                for word in existing_words
                                if getattr(word, "confidence", 0) >= 90
                                and row_box.x0 - 1
                                <= (word.bbox.x0 + word.bbox.x1) / 2
                                <= row_box.x1 + 1
                                and row_box.y0 - 1
                                <= word.bbox.center_y
                                <= row_box.y1 + 1
                            ]
                            covered.append(
                                bool(known)
                                and union_box([w.bbox for w in known]).width
                                >= row_box.width * 0.65
                            )
                        if covered and all(covered):
                            continue
                        factor = min(
                            4, max(1, math.ceil(24 / detector["region_heights"][index]))
                        )
                        size = (
                            (bounds[2] - bounds[0]) * factor,
                            (bounds[3] - bounds[1]) * factor,
                        )
                        cost = (size[0] + 20) * (size[1] + 20) * variants
                        if (
                            len(frames) + variants > frame_budget
                            or work["render_pixels"] + work["frame_pixels"] + work.get("graphic_probe_pixels", 0) + cost
                            > pixel_budget
                        ):
                            work["limited"] = True
                            continue
                        work["frame_pixels"] += (
                            cost  # Reserve both frames before allocation.
                        )
                        with ExitStack() as stack:
                            source = stack.enter_context(closing(rgb.crop(bounds)))
                            if light:
                                from ._ocr_light_text import minimum_signal, white_signal
                                signals = [stack.enter_context(closing(function(source)))
                                           for function in (white_signal, minimum_signal)]
                            else:
                                color = stack.enter_context(closing(saturation(source)))
                                signals = [stack.enter_context(closing(ImageOps.autocontrast(color)))]
                            for signal in signals:
                                with closing(ImageOps.invert(signal)) as ink:
                                    for mode in (Image.Resampling.BICUBIC, Image.Resampling.BILINEAR):
                                        _check(deadline)
                                        with closing(ink.resize(size, mode)) as enlarged:
                                            _check(deadline)
                                            frames.append(ImageOps.expand(enlarged, border=10, fill=255))
                        jobs.append((bounds, factor, left, top, sx, sy, graphic_ids))
            finally:
                bitmap.close()
        if not frames:
            return lines, (prefix + "_limit_exceeded",) if work["limited"] else ()
        _check(deadline)
        with io.BytesIO() as stream:
            frames[0].save(
                stream,
                format="TIFF",
                save_all=True,
                append_images=frames[1:],
                compression="tiff_lzw",
            )
            payload = stream.getvalue()
        geometry = release_frames(frames)
        work["frames"] = len(geometry)
        _check(deadline)
        retry = list(command)
        retry[retry.index("--psm") + 1] = "6"
        code, data = run(
            retry,
            payload,
            timeout=deadline - time.monotonic(),
            max_bytes=min(
                settings.max_json_bytes, settings.max_chars_per_page * 256, 4_000_000
            ),
            env=env,
        )
        if code:
            return lines, (prefix + "_failed",)
        parsed = _frame_words(data, geometry, settings)
        if sum(len(words) for words in parsed.values()) > MAX_WORDS:
            raise ColorLimit
        additions = []
        removed_graphics = set()
        characters = sum(len(word.text) for line in lines for word in line.words)
        for index, (bounds, factor, left, top, sx, sy, graphic_ids) in enumerate(jobs):
            _check(deadline)
            a, b = parsed.get(index * variants, ()), parsed.get(index * variants + 1, ())
            if light:
                from ._ocr_light_text import agreed_words
                a = agreed_words(a, b, parsed.get(index * variants + 2, ()),
                                 parsed.get(index * variants + 3, ()))
                if a is None:
                    continue
            elif (
                not a
                or [w.text for w in a] != [w.text for w in b]
                or min(getattr(w, "confidence", 0) for w in (*a, *b)) < 90
            ):
                continue
            if any(
                abs(x.bbox.center_y - y.bbox.center_y) > max(3, x.bbox.height * 0.3)
                or abs((x.bbox.x0 + x.bbox.x1 - y.bbox.x0 - y.bbox.x1) / 2)
                > max(3, x.bbox.height * 0.3)
                for x, y in zip(a, b)
            ):
                continue
            rows = _word_rows(a)
            row_text = lambda row: " ".join(w.text for w in row)
            key = lambda text: text.casefold() if light else text
            if len(rows) < (3 if light else 2) or [key(row_text(row)) for row in rows] != [
                key(row_text(row)) for row in _word_rows(b)]:
                continue
            first_addition = len(additions)
            for row in rows:
                if sum(c.isalnum() for w in row for c in w.text) < 4:
                    continue
                words = []
                for word in row:
                    box = word.bbox
                    mapped = Box(
                        (left + bounds[0] + (box.x0 - 10) / factor) / sx,
                        (top + bounds[1] + (box.y0 - 10) / factor) / sy,
                        (left + bounds[0] + (box.x1 - 10) / factor) / sx,
                        (top + bounds[1] + (box.y1 - 10) / factor) / sy,
                    )
                    if not (
                        0 <= mapped.x0 < mapped.x1 <= width
                        and 0 <= mapped.y0 < mapped.y1 <= height
                    ):
                        words = []
                        break
                    revised = Word(word.text, mapped)
                    revised.__dict__["confidence"] = word.confidence
                    words.append(revised)
                if not words:
                    continue
                box = union_box([w.bbox for w in words])
                charge(
                    len(glyphs)
                    + len(existing_words)
                    + sum(len(line.words) for line in additions)
                )
                if any(_overlap(box, g.bbox) > 0.15 for g in glyphs):
                    continue
                if any(
                    _overlap(box, w.bbox) > 0.15
                    for w in (
                        *existing_words,
                        *(word for line in additions for word in line.words),
                    )
                ):
                    continue
                added = sum(len(word.text) for word in words)
                if characters + added > settings.max_chars_per_page:
                    return lines, (prefix + "_limit_exceeded",)
                characters += added
                line = TextLine(" ".join(w.text for w in words), box)
                line.__dict__["words"] = tuple(words)
                additions.append(line)
            if light and len(additions) - first_addition == len(rows):
                group = object()
                for line in additions[first_addition:]:
                    line.__dict__["raster_prose_group"] = group
                removed_graphics.update(graphic_ids)
        work["accepted"] = len(additions)
        extra = (prefix + "_limit_exceeded",) if work["limited"] else ()
        if light and any(w.confidence < 90 for line in additions for w in line.words):
            extra = (*extra, prefix + "_low_confidence")
        output_lines = lines
        if removed_graphics:
            from ._ocr_light_text import remove_graphic_words
            output_lines = remove_graphic_words(lines, removed_graphics)
            work["removed_graphic_words"] = len(removed_graphics)
            extra = (*extra, "ocr_graphic_fragment_removed")
        return (
            ([*output_lines, *additions], (prefix + "_restored", *extra))
            if additions
            else (lines, (prefix + "_uncertain", *extra))
        )
    except TimeoutError:
        return lines, (prefix + "_timeout",)
    except (ColorLimit, ObjectLimit):
        work["limited"] = True
        return lines, (prefix + "_limit_exceeded",)
    except ValueError as error:
        return lines, (
            prefix + "_limit_exceeded"
            if str(error) in ("char_limit_exceeded", "output_limit_exceeded")
            else prefix + "_failed",
        )
    except (
        ObjectScanFailed,
        PdfiumError,
        OSError,
        AttributeError,
        KeyError,
        TypeError,
        csv.Error,
    ):
        return lines, (prefix + "_failed",)
    finally:
        work["frames"] = len(geometry or frames)
        work["compare_work"] = compare_work
        if usage is not None:
            usage.update(
                frames=len(geometry or frames),
                pixels=work["render_pixels"] + work["frame_pixels"] + work.get("graphic_probe_pixels", 0),
            )
        for frame in frames:
            frame.close()
