# SPDX-License-Identifier: Apache-2.0
"""OCR rule probe rewrite must not change results: compared with the code it replaced.

``reference_raster_rules`` is a verbatim copy of ``_ocr_tables.raster_rules`` at git 76f20b2.
"""
from __future__ import annotations

import random

import pytest
from PIL import Image, ImageDraw

from sailing_pdf import _ocr_tables, tables


def reference_raster_rules(image, dimensions, *, faint=False):
    """Long ink runs only, at <=1600 px; no image arrays or layout model.

    Up to two missing pixels bridge scan dashes. At least 60% of a proposed run
    must be ink; ordinary letter strokes are too short to qualify as rules.
    """
    from PIL import Image
    ratio = min(1, 1600 / max(image.size))
    size = tuple(max(1, round(v * ratio)) for v in image.size)
    horizontal, vertical = [], []
    with image.resize(size, Image.Resampling.BOX) as small:
        with small.point(lambda p: 255 if p < (225 if faint else 150) else 0) as ink:
            def probe(bitmap, target, axis):
                width, height = bitmap.size
                minimum = max(28, width * (.06 if axis == 0 else .025))
                with bitmap.resize((1, height), Image.Resampling.BOX) as projection:
                    amounts = list(projection.get_flattened_data()) if hasattr(projection, "get_flattened_data") else list(projection.getdata())
                for y, amount in enumerate(amounts):
                    fraction, bridge = (.45, 4) if faint else (.6, 2)
                    if amount < 255 * minimum / width * fraction:
                        continue
                    with bitmap.crop((0, y, width, y + 1)) as row:
                        values, _ = row.getprojection()
                    start, last, count = None, 0, 0
                    for x, value in enumerate([*values, *([0] * (bridge + 1))]):
                        if value:
                            if start is None:
                                start, count = x, 0
                            last, count = x, count + 1
                        elif start is not None and x - last > bridge:
                            if last - start + 1 >= minimum and count >= (last - start + 1) * fraction:
                                scale_y = dimensions[1 - axis] / height
                                scale_x = dimensions[axis] / width
                                target.append((y * scale_y, start * scale_x, (last + 1) * scale_x))
                                if len(target) > 4096:
                                    raise tables.TooComplex
                            start = None
            probe(ink, horizontal, 0)
            if len(horizontal) >= 3:
                with ink.transpose(Image.Transpose.TRANSPOSE) as turned:
                    probe(turned, vertical, 1)
    if faint:
        # Filled header rectangles are broad bands, not many parallel rules.
        def thin(edges, resolution):
            result = []
            for group in tables._cluster(edges, lambda e: e[0], resolution * 1.1):
                # Short letter stems can touch a long dotted rule's position
                # cluster. Compare like lengths before testing band thickness;
                # otherwise the text wrongly hides the entire thin rule.
                longest = max(e[2] - e[1] for e in group)
                long = [e for e in group if e[2] - e[1] >= longest * .8]
                for band in tables._cluster(long, lambda e: e[0], resolution * 1.1):
                    if max(e[0] for e in band) - min(e[0] for e in band) <= resolution * 3:
                        result.extend(band)
            return result
        horizontal = thin(horizontal, dimensions[1] / size[1])
        vertical = thin(vertical, dimensions[0] / size[0])
    return horizontal, vertical


def scan(seed):
    """A gray page with solid, dashed and broken rules, text-like strokes and noise."""
    rng = random.Random(seed)
    width, height = rng.choice([(1700, 2200), (900, 1300), (2400, 1600)])
    image = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(image)
    for _ in range(rng.randint(0, 14)):
        y, x0 = rng.randrange(height), rng.randrange(width // 2)
        x1 = min(width - 1, x0 + rng.randint(40, width))
        shade = rng.choice([0, 90, 170, 200])
        step = rng.choice([0, 3, 5, 9])
        for x in range(x0, x1, step or (x1 - x0)):
            draw.line((x, y, min(x1, x + (step - 1 if step else x1 - x0)), y), fill=shade, width=rng.randint(1, 3))
    for _ in range(rng.randint(0, 10)):
        x, y0 = rng.randrange(width), rng.randrange(height // 2)
        draw.line((x, y0, x, min(height - 1, y0 + rng.randint(40, height))), fill=rng.choice([0, 120, 210]),
                  width=rng.randint(1, 2))
    for _ in range(rng.randint(0, 400)):
        x, y = rng.randrange(width), rng.randrange(height)
        draw.rectangle((x, y, x + rng.randint(1, 12), y + rng.randint(1, 20)), fill=rng.randint(0, 220))
    return image, (width * 72 / 200, height * 72 / 200)


@pytest.mark.parametrize("faint", [False, True])
def test_raster_rules_match_the_replaced_pixel_walk(faint):
    for seed in range(40):
        image, dimensions = scan(seed)
        try:
            expected = reference_raster_rules(image, dimensions, faint=faint)
        except tables.TooComplex:
            with pytest.raises(tables.TooComplex):
                _ocr_tables.raster_rules(image, dimensions, faint=faint)
            continue
        assert _ocr_tables.raster_rules(image, dimensions, faint=faint) == expected
