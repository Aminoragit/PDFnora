# SPDX-License-Identifier: Apache-2.0
"""Exact pixel permutations for page and parent-Form image directions."""

from __future__ import annotations

import math


def orientation(parent, visible):
    """Return (Pillow transpose, incomplete) for the external raster transform.

    The bitmap already contains the image's own matrix. Its rows run down,
    while the parent uses PDF y-up coordinates. Compose that flip with the
    parent and visible-page matrix, then recognize the eight axis permutations.
    No interpolation or new pixels are needed for these operations.
    """
    from PIL import Image
    from .paper_columnfix import multiply

    combined = multiply(parent, visible) if parent is not None else visible
    a, b, c, d = combined[:4]
    c, d = -c, -d
    first, second = math.hypot(a, b), math.hypot(c, d)
    if not all(math.isfinite(v) for v in (first, second)) or min(first, second) <= 0:
        return None, True
    normalized = (a / first, b / first, c / second, d / second)
    key = tuple(round(v) for v in normalized)
    if max(abs(value - rounded) for value, rounded in zip(normalized, key)) > 1e-7:
        return None, True
    choices = {
        (1, 0, 0, 1): None,
        (0, 1, -1, 0): Image.Transpose.ROTATE_270,
        (-1, 0, 0, -1): Image.Transpose.ROTATE_180,
        (0, -1, 1, 0): Image.Transpose.ROTATE_90,
        (-1, 0, 0, 1): Image.Transpose.FLIP_LEFT_RIGHT,
        (1, 0, 0, -1): Image.Transpose.FLIP_TOP_BOTTOM,
        (0, 1, 1, 0): Image.Transpose.TRANSPOSE,
        (0, -1, -1, 0): Image.Transpose.TRANSVERSE,
    }
    if key not in choices:
        return None, True
    return choices[key], not math.isclose(first, second, rel_tol=2e-7)


def affine_plan(parent, visible, width, height, max_pixels):
    """Bounded output size and inverse pixel map for a general external affine.

    Divide by the smallest singular value: uniform physical scaling cancels,
    while the most compressed direction retains its source pixel resolution.
    Normalize first to avoid overflow in singular-value calculations.
    """
    from .paper_columnfix import multiply

    combined = multiply(parent, visible) if parent is not None else visible
    a, b, c, d = combined[:4]
    c, d = -c, -d
    norm = max(abs(v) for v in (a, b, c, d))
    if not math.isfinite(norm) or norm <= 0:
        raise ValueError("image_external_transform_not_applied")
    a, b, c, d = (v / norm for v in (a, b, c, d))
    determinant = a * d - b * c
    trace = a * a + b * b + c * c + d * d
    largest = math.sqrt(
        (trace + math.sqrt(max(0, trace * trace - 4 * determinant * determinant))) / 2
    )
    smallest = abs(determinant) / largest if largest else 0
    if smallest <= 0 or not math.isfinite(smallest):
        raise ValueError("image_external_transform_not_applied")
    a, b, c, d = (v / smallest for v in (a, b, c, d))
    x0, x1 = min(0, a * width) + min(0, c * height), max(0, a * width) + max(0, c * height)
    y0, y1 = min(0, b * width) + min(0, d * height), max(0, b * width) + max(0, d * height)
    span_x, span_y = x1 - x0, y1 - y0
    if (
        not all(math.isfinite(v) for v in (span_x, span_y))
        or min(span_x, span_y) <= 0
        or max(span_x, span_y) > max_pixels
    ):
        raise ValueError("image_skipped_pixel_limit")

    # Avoid an extra row/column from float32 rounding of an integer extent.
    def extent(value):
        nearest = round(value)
        return max(1, nearest if abs(value - nearest) <= 1e-7 else math.ceil(value))

    size = extent(span_x), extent(span_y)
    if size[0] * size[1] > max_pixels:
        raise ValueError("image_skipped_pixel_limit")
    determinant = a * d - b * c
    inverse = (
        d / determinant,
        -c / determinant,
        (d * x0 - c * y0) / determinant,
        -b / determinant,
        a / determinant,
        (a * y0 - b * x0) / determinant,
    )
    if not all(math.isfinite(v) for v in inverse):
        raise ValueError("image_external_transform_not_applied")
    return size, inverse
