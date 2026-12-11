# SPDX-License-Identifier: Apache-2.0
"""Bounded raster geometry, with separate reading and original-page coordinates."""
from __future__ import annotations

import math
from contextlib import closing
from dataclasses import dataclass

from .paper_columnfix import Box, TextLine, Word, apply_rect, union_box

MAX_DESPECKLE_STEPS = 1_000_000


def reading_box(element):
    return getattr(element, 'reading_bbox', element.bbox)


@dataclass(frozen=True)
class Frame:
    source_size: tuple[float, float]
    size: tuple[float, float]
    forward: tuple[float, float, float, float, float, float]
    backward: tuple[float, float, float, float, float, float]
    angle: float

    def to_reading(self, box):
        return Box(*apply_rect(self.forward, (box.x0, box.y0, box.x1, box.y1)))

    def to_source(self, box):
        value = Box(*apply_rect(self.backward, (box.x0, box.y0, box.x1, box.y1)))
        width, height = self.source_size
        return Box(max(0., min(width, value.x0)), max(0., min(height, value.y0)),
                   max(0., min(width, value.x1)), max(0., min(height, value.y1)))

    def exterior(self, box, source_body, reading_body):
        if box.y1 + 2 < source_body.y0:
            top = reading_body.y0 - (source_body.y0 - box.y0)
        elif box.y0 - 2 > source_body.y1:
            top = reading_body.y1 + box.y0 - source_body.y1
        else:
            return None
        scale = self.size[0] / self.source_size[0]
        return Box(box.x0 * scale, top, box.x1 * scale, top + box.height)


def _projection_score(ink, angle):
    from PIL import Image
    with ink.rotate(angle, expand=True, fillcolor=0, resample=Image.Resampling.NEAREST) as rotated:
        with rotated.resize((1, rotated.height), Image.Resampling.BOX) as projection:
            rows = projection.tobytes()
        # Means are rescaled to pixel counts so expanded canvas widths do not
        # favor the unrotated image. A single thumbnail bounds all rotation work.
        mass = sum(rows)
        return sum(value * value for value in rows) * rotated.width / max(1, mass)


def skew_angle(image, *, sideways=False):
    """Projection estimate only; 90-degree choices require OCR word evidence."""
    from PIL import Image
    factor = min(1., 600 / max(image.size))
    size = tuple(max(1, round(value * factor)) for value in image.size)
    with image.resize(size, Image.Resampling.BOX) as small:
        with small.point(lambda value: 255 if value < 140 else 0) as ink:
            if ink.getbbox() is None:
                return 0., 1.
            origin = 90 if sideways else 0
            candidates = [(_projection_score(ink, origin + offset), origin + offset)
                          for offset in range(-20, 21, 2)]
            coarse = max(candidates)[1]
            fine = [(_projection_score(ink, coarse + offset / 4), coarse + offset / 4)
                    for offset in range(-8, 9)]
            score, angle = max(fine)
            baseline = _projection_score(ink, origin)
    return angle, score / max(1, baseline)


def rotate(image, dimensions, angle, budget):
    """Return an owned bitmap and its affine frame; never allocate over budget."""
    from PIL import Image
    radians = math.radians(angle)
    cosine, sine = round(math.cos(radians), 15), round(math.sin(radians), 15)
    factor = 1.
    while True:
        width, height = tuple(max(1, math.floor(value * factor)) for value in image.size)
        if abs(angle / 90 - round(angle / 90)) < 1e-8:
            bound_width, bound_height = (height, width) if round(angle / 90) % 2 else (width, height)
        else:
            bound_width = math.ceil(abs(cosine) * width + abs(sine) * height) + 2
            bound_height = math.ceil(abs(sine) * width + abs(cosine) * height) + 2
        if bound_width * bound_height <= budget:
            break
        if width == height == 1:
            raise ValueError('ocr_pixel_limit_exceeded')
        factor *= min(.99, math.sqrt(budget / (bound_width * bound_height)) * .999)
    source = image
    try:
        if (width, height) != image.size:
            source = image.resize((width, height), Image.Resampling.BICUBIC)
        output = source.rotate(angle, expand=True, fillcolor=255, resample=Image.Resampling.BICUBIC)
    finally:
        if source is not image:
            source.close()
    if output.width * output.height > budget:
        output.close()
        raise ValueError('ocr_pixel_limit_exceeded')
    sx, sy = width / dimensions[0], height / dimensions[1]
    scale = (sx + sy) / 2
    a, b, c, d = cosine * sx / scale, -sine * sx / scale, sine * sy / scale, cosine * sy / scale
    tx = (output.width / 2 - cosine * width / 2 - sine * height / 2) / scale
    ty = (output.height / 2 + sine * width / 2 - cosine * height / 2) / scale
    determinant = a * d - b * c
    inverse = (d / determinant, -b / determinant, -c / determinant, a / determinant,
               (c * ty - d * tx) / determinant, (b * tx - a * ty) / determinant)
    frame = Frame(dimensions, (output.width / scale, output.height / scale),
                  (a, b, c, d, tx, ty), inverse, angle % 360)
    return output, frame


def to_source(lines, frame):
    """Keep exact reading boxes alongside axis-aligned original-page boxes."""
    result = []
    for line in lines:
        words = []
        for word in line.words:
            box = frame.to_source(word.bbox)
            if box.width <= 0 or box.height <= 0:
                continue
            physical = Word(word.text, box)
            physical.__dict__.update({key: value for key, value in word.__dict__.items()
                                      if key not in ('text', 'bbox')})
            physical.__dict__['reading_bbox'] = word.bbox
            words.append(physical)
        if words:
            from ._ocr import _word_text
            physical = TextLine(_word_text(words), union_box([word.bbox for word in words]))
            physical.__dict__.update(words=tuple(words), reading_bbox=union_box([reading_box(word) for word in words]))
            if getattr(line, 'axis_label', False):
                physical.__dict__['axis_label'] = True
            result.append(physical)
    return result


def to_reading(line, frame):
    box = getattr(line, 'reading_bbox', None)
    result = TextLine(line.text, box if box is not None else frame.to_reading(line.bbox))
    if getattr(line, 'axis_label', False):
        result.__dict__['axis_label'] = True
    return result


def preserves_ink(payload, original_lines, original_frame, revised_lines, revised_frame):
    """Conserve previously covered ink even when bad OCR inflates character count."""
    import io
    from PIL import Image, ImageChops, ImageDraw
    original = [word for line in original_lines for word in line.words]
    revised = [word for line in revised_lines for word in line.words]
    if max(len(original), len(revised)) > 10000:
        return None
    with Image.open(io.BytesIO(payload)) as source:
        factor = min(1., 512 / max(source.size))
        size = tuple(max(1, round(value * factor)) for value in source.size)
        with source.resize(size, Image.Resampling.BOX) as small:
            low, high = small.getextrema()
            threshold = low + (high - low) * .6
            with small.point(lambda p: 255 if p < threshold else 0) as ink:
                with Image.new('L', size, 0) as before, Image.new('L', size, 0) as after:
                    sx, sy = size[0] / revised_frame.size[0], size[1] / revised_frame.size[1]
                    for words, mask, convert in ((original, before, True), (revised, after, False)):
                        draw = ImageDraw.Draw(mask)
                        for word in words:
                            box = word.bbox
                            if convert:
                                box = original_frame.to_source(box) if original_frame else box
                                box = revised_frame.to_reading(box)
                            draw.rectangle((math.floor(box.x0 * sx) - 1, math.floor(box.y0 * sy) - 1,
                                            math.ceil(box.x1 * sx) + 1, math.ceil(box.y1 * sy) + 1), fill=255)
                    with ImageChops.multiply(ink, before) as covered:
                        total = covered.histogram()[255]
                        if total < 50:
                            return None
                        with ImageChops.subtract(covered, after) as missing:
                            return missing.histogram()[255] <= total * .03


def despeckle(image, protected=()):
    """Remove only tiny disconnected gray components on a noisy white background.

    Black ink, connected faint strokes and trusted word rectangles are preserved.
    A margin probe avoids a page-sized scan for ordinary clean images. Recognition
    must independently improve before the caller adopts this optional bitmap.
    """
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    width, height = image.size
    strip = min(width, max(3, min(96, width // 20)))
    count, samples = 0, 0
    band = min(height, 512)
    starts = sorted({0, (height - band) // 2, height - band})
    margins = [(left, top, right, top + band) for left, right in ((0, strip), (width - strip, width)) for top in starts]
    for bounds in margins:
        with closing(image.crop(bounds)) as margin:
            with closing(margin.filter(ImageFilter.MedianFilter(3))) as smooth:
                with closing(margin.point(lambda p: 255 if 60 < p < 235 else 0)) as gray:
                    with closing(smooth.point(lambda p: 255 if p >= 245 else 0)) as background:
                        with closing(ImageChops.multiply(gray, background)) as isolated:
                            count += isolated.histogram()[255]
            samples += margin.width * margin.height
    if count < max(64, samples * .002):
        return None
    pixels = image.tobytes()
    with closing(image.point(lambda p: 255 if 60 < p < 235 else 0)) as gray:
        candidates = gray.tobytes()
    with closing(Image.new('L', image.size, 0)) as mask:
        draw = ImageDraw.Draw(mask)
        for box in protected:
            draw.rectangle((max(0, math.floor(box.x0) - 1), max(0, math.floor(box.y0) - 1),
                            min(width - 1, math.ceil(box.x1) + 1), min(height - 1, math.ceil(box.y1) + 1)), fill=255)
        protected_pixels = mask.tobytes()
    visited = bytearray(width * height)
    budget = MAX_DESPECKLE_STEPS
    removed, position = [], candidates.find(b'\xff')
    while position >= 0:
        if not visited[position]:
            pending, component, keep = [position], [], False
            visited[position] = 1
            while pending:
                current = pending.pop()
                component.append(current)
                x, y = current % width, current // width
                keep |= bool(protected_pixels[current])
                if len(component) + len(pending) > 4:
                    keep = True
                    component.extend(pending)
                    pending.clear()
                    break
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if not (dx or dy) or not 0 <= x + dx < width or not 0 <= y + dy < height:
                            continue
                        budget -= 1
                        if budget < 0:
                            return None
                        neighbor = current + dy * width + dx
                        value = pixels[neighbor]
                        if value <= 60 or 235 <= value < 245 or visited[neighbor] == 2:
                            keep = True
                        elif 60 < value < 235 and not visited[neighbor]:
                            visited[neighbor] = 1
                            pending.append(neighbor)
            for current in component:
                visited[current] = 2 if keep else 3
            if not keep:
                removed.extend(component)
        position = candidates.find(b'\xff', position + 1)
    if len(removed) < max(128, width * height * .001):
        return None
    cleaned = bytearray(pixels)
    for position in removed:
        cleaned[position] = 255
    return Image.frombytes('L', image.size, bytes(cleaned))
