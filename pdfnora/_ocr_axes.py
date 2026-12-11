# SPDX-License-Identifier: Apache-2.0
"""Read small axis-label strips in verified raster plots, within shared OCR limits."""
from __future__ import annotations

import io
import csv
import math
import time
from contextlib import ExitStack, closing

from .paper_columnfix import Box, TextLine, Word, median, union_box
from ._ocr_frames import release_frames


def _components(image):
    """Eight-connected ink components in a small label, never a full page."""
    if image.width * image.height > 65536:
        return None
    pixels = image.load()
    ink = {(x, y) for y in range(image.height) for x in range(image.width) if pixels[x, y] < 180}
    if len(ink) > 20000:
        return None
    parts = []
    while ink:
        pending, points = [ink.pop()], []
        while pending:
            x, y = pending.pop()
            points.append((x, y))
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1), (1, -1), (-1, -1)):
                point = x + dx, y + dy
                if point in ink:
                    ink.remove(point)
                    pending.append(point)
        if len(points) >= 3:
            parts.append(((min(x for x, _ in points), min(y for _, y in points),
                           max(x for x, _ in points) + 1, max(y for _, y in points) + 1), points))
        if len(parts) > 128:
            return None
    return sorted(parts, key=lambda part: part[0][0])


def _normalize(image):
    """Lift one evidenced small subscript component; retain source ownership.

    The visible component is enlarged and moved, without predicting its value.
    A separate OCR of that same component must confirm it before adoption.
    """
    from PIL import Image, ImageFilter
    parts = _components(image)
    if not parts:
        return None
    mapping = [(box, box) for box, _ in parts]
    body = [box for box, _ in parts if box[2] - box[0] >= (box[3] - box[1]) * .45]
    if len(body) < 3:
        return image.copy(), mapping, None
    typical = median([box[3] - box[1] for box in body])
    baseline = sorted(box[3] for box in body)[len(body) // 3]
    candidates = [(i, box, points) for i, (box, points) in enumerate(parts)
                  if typical * .3 <= box[3] - box[1] <= typical * .75
                  and box[3] > baseline + typical * .2 and box[1] >= baseline - typical * .3
                  and box[2] - box[0] >= typical * .15 and len(points) >= typical]
    if not candidates:
        return image.copy(), mapping, None
    if len(candidates) != 1 or typical < 8:
        return None
    index, box, points = candidates[0]
    before = [other[2] for other, _ in parts if other[0] < box[0] and other[3] <= baseline + typical * .2]
    after = [other[0] for other, _ in parts if other[0] >= box[2]]
    if not before or not after:
        return None
    with ExitStack() as temporary, ExitStack() as returned:
        def hold(bitmap):
            temporary.callback(bitmap.close)
            return bitmap

        mask = hold(Image.new('L', image.size, 0))
        for point in points:
            mask.putpixel(point, 255)
        expanded = hold(mask.filter(ImageFilter.MaxFilter(3)))
        mask.close()
        bounds = expanded.getbbox()
        if any(expanded.getpixel(point) for i, (_box, other) in enumerate(parts) if i != index for point in other):
            return None
        blank = hold(Image.new('L', image.size, 255))
        isolated = hold(Image.composite(image, blank, expanded))
        blank.close()
        clean = hold(image.copy())
        clean.paste(255, mask=expanded)
        expanded.close()
        left = max(before) + 1
        target_h = round(typical) + 2
        target_w = round((bounds[2] - bounds[0]) * target_h / (bounds[3] - bounds[1]))
        cut = min(after)
        shift = max(0, left + target_w + max(2, cut - box[2]) - cut)
        output = returned.enter_context(closing(Image.new('L', (image.width + shift, image.height), 255)))
        with closing(clean.crop((0, 0, cut, image.height))) as section:
            output.paste(section, (0, 0))
        with closing(clean.crop((cut, 0, image.width, image.height))) as section:
            output.paste(section, (cut + shift, 0))
        clean.close()
        top = max(0, round(baseline - typical) - 1)
        with closing(isolated.crop(bounds)) as component:
            glyph = returned.enter_context(closing(component.copy()))
            with closing(component.resize((target_w, target_h), Image.Resampling.BICUBIC)) as large:
                output.paste(large, (left, top))
        isolated.close()
        for i, (source, target) in enumerate(mapping):
            if i == index:
                mapping[i] = source, (left, top, left + target_w, top + target_h)
            elif source[0] >= cut:
                mapping[i] = source, (target[0] + shift, target[1], target[2] + shift, target[3])
        returned.pop_all()  # Only these two images transfer to the caller.
        return output, mapping, (glyph, mapping[index][1])


def _probe(bounds, work, limit):
    area = (bounds[2] - bounds[0]) * (bounds[3] - bounds[1])
    if min(bounds[2] - bounds[0], bounds[3] - bounds[1]) <= 0 or area > 65536:
        return False
    if work['probe_pixels'] + area > min(1_000_000, limit):
        work['limited'] = True
        return False
    work['probe_pixels'] += area
    return True


def _vertical(image, axis, sx, sy, pixel_budget, work):
    """Use the blank column between the vertical label and numerical ticks."""
    left, bottom, _right, step = axis
    bounds = (max(0, math.floor((left - step * .65) * sx)), max(0, math.floor((bottom - step * .8) * sy)),
              min(image.width, math.ceil((left - step * .05) * sx)), min(image.height, math.ceil(bottom * sy)))
    if not _probe(bounds, work, pixel_budget):
        return None
    with closing(image.crop(bounds)) as crop, closing(crop.point(lambda value: 255 if value < 180 else 0)) as ink:
        start = None
        for x, value in enumerate([*ink.getprojection()[0], 0]):
            if value and start is None:
                start = x
            elif not value and start is not None:
                with closing(ink.crop((start, 0, x, ink.height))) as band:
                    box = band.getbbox()
                if (x - start >= step * sx * .035 and box[3] - box[1] >= step * sy * .3
                        and box[3] - box[1] >= (x - start) * 2):
                    return (max(0, bounds[0] + start - 2), max(0, bounds[1] + box[1] - 2),
                            min(image.width, bounds[0] + x + 2), min(image.height, bounds[1] + box[3] + 2))
                start = None
    return None


def _tick_strokes(image, lines, axes, sx, sy, work, limit, deadline):
    """A repeated thin stem joined to a long axis is ink, not a letter.

    Require at least three evenly spaced, pixel-confirmed stems per axis.
    Numbers, genuine crossbars and detached small letters are retained.
    """
    words = [word for line in lines for word in line.words]
    if len(words) > 10000:
        return set()
    removed, probes = set(), 0
    for left, bottom, right, step in axes[:24]:
        peers = []
        for word in words:
            box = word.bbox
            if (not word.text.isalpha() or len(word.text) > 2 or box.height < box.width * 2
                    or box.width * sx > 5 or not left + step * .1 < box.x0 < right - step * .1
                    or not bottom - step * .02 <= box.y0 < box.y1 <= bottom + step * .065):
                continue
            if deadline <= time.monotonic() or probes >= 64:
                work['limited'] = True
                break
            cx = (box.x0 + box.x1) * sx / 2
            radius = max(16, math.ceil(step * sx * .08))
            bounds = (max(0, math.floor(cx) - radius), max(0, math.floor((bottom - step * .02) * sy)),
                      min(image.width, math.ceil(cx) + radius), min(image.height, math.ceil(box.y1 * sy) + 2))
            if not _probe(bounds, work, limit):
                continue
            probes += 1
            with closing(image.crop(bounds)) as crop, closing(crop.point(lambda p: 255 if p < 180 else 0)) as ink:
                pixels = ink.load()
                rows = [[x for x in range(ink.width) if pixels[x, y]] for y in range(ink.height)]
                del pixels
            rules = [i for i, row in enumerate(rows) if len(row) >= (bounds[2] - bounds[0]) * .9]
            if not rules or len(rules) > 3 or rules[-1] - rules[0] >= 3:
                continue
            active = [i for i in range(rules[-1] + 1, len(rows)) if rows[i]]
            stems = [rows[i] for i in active]
            if (len(stems) < 6 or any(row[-1] - row[0] > 4 for row in stems)
                    or active[0] != rules[-1] + 1 or active[-1] - active[0] + 1 > len(active) + 1
                    or max(row[0] for row in stems) - min(row[0] for row in stems) > 1
                    or any(abs((row[0] + row[-1]) / 2 + bounds[0] - cx) > 2 for row in stems)):
                continue
            peers.append(word)
        peers.sort(key=lambda word: word.bbox.x0)
        gaps = [b.bbox.x0 - a.bbox.x0 for a, b in zip(peers, peers[1:])]
        if len(peers) >= 3 and all(abs(gap - median(gaps)) <= median(gaps) * .2 for gap in gaps):
            removed.update(id(word) for word in peers)
    work['tick_probes'] = probes
    return removed


def _mapped_words(words, mapping, bounds, angle, sx, sy):
    output, owned = [], set()
    width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
    for word in words:
        box = Box((word.bbox.x0 - 10) / 2, (word.bbox.y0 - 10) / 2,
                  (word.bbox.x1 - 10) / 2, (word.bbox.y1 - 10) / 2)
        indices = {i for i, (_source, target) in enumerate(mapping)
                   if box.x0 <= (target[0] + target[2]) / 2 <= box.x1
                   and box.y0 <= (target[1] + target[3]) / 2 <= box.y1}
        if not indices or owned.intersection(indices):
            return None
        owned.update(indices)
        members = [mapping[i][0] for i in indices]
        x0, y0 = min(b[0] for b in members), min(b[1] for b in members)
        x1, y1 = max(b[2] for b in members), max(b[3] for b in members)
        physical = (width - y1, x0, width - y0, x1) if angle == 90 else (y0, height - x1, y1, height - x0)
        source = Box((bounds[0] + physical[0]) / sx, (bounds[1] + physical[1]) / sy,
                     (bounds[0] + physical[2]) / sx, (bounds[1] + physical[3]) / sy)
        revised = Word(word.text, source)
        revised.__dict__['confidence'] = getattr(word, 'confidence', 0)
        output.append(revised)
    return output if len(owned) == len(mapping) else None


def refine_axes(image, lines, dimensions, axes, command, *, run, settings, env, deadline,
                frame_budget=64, pixel_budget=8_000_000, memo=None):
    """Two agreeing label readings, plus a separate actual subscript glyph check."""
    from PIL import Image, ImageOps
    from ._ocr_regions import _frame_words, _score
    from ._ocr import _reconstruct_lines
    frames, jobs, owned, pixels = [], [], [], 0
    frame_geometry = ()
    work = dict(probe_pixels=0, limited=False, candidates=0, accepted=0, ticks_removed=0)
    if not axes:
        return lines, ()
    if deadline <= time.monotonic():
        return lines, ('ocr_axis_timeout',)
    if frame_budget < 4 or pixel_budget <= 0:
        return lines, ('ocr_axis_limit_exceeded',)
    sx, sy = image.width / dimensions[0], image.height / dimensions[1]
    try:
        for axis in axes[:24]:
            if deadline <= time.monotonic():
                return lines, ('ocr_axis_timeout',)
            bounds = _vertical(image, axis, sx, sy, pixel_budget, work)
            if bounds is None:
                continue
            with closing(image.crop(bounds)) as crop:
                for angle in (90, 270):
                    if deadline <= time.monotonic():
                        return lines, ('ocr_axis_timeout',)
                    if not _probe((0, 0, crop.width, crop.height), work, pixel_budget):
                        continue
                    with closing(crop.rotate(angle, expand=True, fillcolor=255)) as turned:
                        if deadline <= time.monotonic():
                            return lines, ('ocr_axis_timeout',)
                        normalized = _normalize(turned)
                    if normalized is None:
                        continue
                    label, mapping, subscript = normalized
                    owned.append(label)
                    glyph = subscript[0] if subscript else None
                    if glyph is not None:
                        owned.append(glyph)
                    cost = (label.width * 2 + 20) * (label.height * 2 + 20) * 2
                    count = 2
                    if glyph is not None:
                        cost += (glyph.width * 4 + 20) * (glyph.height * 4 + 20) * 2
                        count += 2
                    if len(frames) + count > frame_budget or pixels + cost > pixel_budget:
                        work['limited'] = True
                        continue
                    if deadline <= time.monotonic():
                        return lines, ('ocr_axis_timeout',)
                    start = len(frames)
                    for mode in (Image.Resampling.BICUBIC, Image.Resampling.BILINEAR):
                        with closing(label.resize((label.width * 2, label.height * 2), mode)) as large:
                            if deadline <= time.monotonic():
                                return lines, ('ocr_axis_timeout',)
                            frames.append(ImageOps.expand(large, border=10, fill=255))
                    glyph_start = len(frames) if glyph is not None else None
                    if glyph is not None:
                        for mode in (Image.Resampling.BICUBIC, Image.Resampling.BILINEAR):
                            with closing(glyph.resize((glyph.width * 4, glyph.height * 4), mode)) as large:
                                if deadline <= time.monotonic():
                                    return lines, ('ocr_axis_timeout',)
                                frames.append(ImageOps.expand(large, border=10, fill=255))
                    pixels += cost
                    jobs.append((bounds, angle, mapping, start, glyph_start, subscript[1] if subscript else None))
        if not frames:
            return lines, ('ocr_axis_limit_exceeded',) if work['limited'] else ()
        if deadline <= time.monotonic():
            return lines, ('ocr_axis_timeout',)
        with io.BytesIO() as stream:
            frames[0].save(stream, format='TIFF', save_all=True, append_images=frames[1:], compression='tiff_lzw')
            payload = stream.getvalue()
        frame_geometry = release_frames(frames)
        while owned:
            owned.pop().close()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return lines, ('ocr_axis_timeout',)
        retry = list(command)
        retry[retry.index('--psm') + 1] = '7'
        code, data = run(retry, payload, timeout=remaining,
                         max_bytes=min(settings.max_json_bytes, settings.max_chars_per_page * 256), env=env)
        if code:
            return lines, ('ocr_axis_failed',)
        parsed = _frame_words(data, frame_geometry, settings)
        accepted = {}
        for bounds, angle, mapping, start, glyph_start, target in jobs:
            variants = [parsed.get(start + i, ()) for i in (0, 1)]
            texts = [' '.join(w.text for w in words) for words in variants]
            if (not texts[0] or texts[0] != texts[1] or sum(c.isalpha() for c in texts[0]) < 2
                    or any(_score(words) < 90 or min((getattr(w, 'confidence', 0) for w in words), default=0) < 85
                           for words in variants)):
                continue
            if glyph_start is not None:
                glyphs = [parsed.get(glyph_start + i, ()) for i in (0, 1)]
                if (any(len(words) != 1 or len(words[0].text) != 1
                        or not words[0].text.isalnum() or _score(words) < 93 for words in glyphs)
                        or glyphs[0][0].text != glyphs[1][0].text):
                    continue
                symbol = glyphs[0][0].text
                if any(not any(symbol in w.text
                               and w.bbox.x0 <= ((target[0] + target[2]) / 2) * 2 + 10 <= w.bbox.x1
                               for w in words) for words in variants):
                    continue
            best = max(variants, key=_score)
            words = _mapped_words(best, mapping, bounds, angle, sx, sy)
            if words is None:
                continue
            line = TextLine(' '.join(word.text for word in words), union_box([w.bbox for w in words]))
            line.__dict__['words'] = tuple(words)
            line.__dict__['axis_label'] = True
            previous = accepted.get(bounds)
            if previous is None or _score(words) > _score(previous.words):
                accepted[bounds] = line
        work.update(candidates=len(jobs), accepted=len(accepted))
        if not accepted:
            return lines, ('ocr_axis_uncertain',)
        removed = {id(word) for line in lines for word in line.words for bounds in accepted
                   if bounds[0] <= (word.bbox.x0 + word.bbox.x1) / 2 * sx <= bounds[2]
                   and bounds[1] <= word.bbox.center_y * sy <= bounds[3]}
        ticks = _tick_strokes(image, lines, axes, sx, sy, work, pixel_budget, deadline)
        removed.update(ticks)
        work['ticks_removed'] = len(ticks)
        remainder = [[word for word in line.words if id(word) not in removed] for line in lines]
        result = _reconstruct_lines([row for row in remainder if row])
        result.extend(accepted.values())
        return result, ('ocr_axis_refined', *(('ocr_axis_limit_exceeded',) if work['limited'] else ()))
    except TimeoutError:
        return lines, ('ocr_axis_timeout',)
    except (OSError, ValueError, KeyError, UnicodeError, csv.Error):
        return lines, ('ocr_axis_failed',)
    finally:
        if memo is not None:
            memo['ocr_axis_work'] = dict(work, frames=len(frame_geometry or frames), pixels=pixels)
        for frame in (*frames, *owned):
            frame.close()
