# SPDX-License-Identifier: Apache-2.0
"""Bounded raw image-object traversal for OCR admission and resolution hints."""
from __future__ import annotations

import math
from ._engine import pdfium_raw as raw
from .paper_columnfix import multiply

MAX_OBJECTS = 20_000


class ObjectLimit(Exception):
    pass


class ObjectScanFailed(Exception):
    pass


def images(page):
    """Yield image handles and parent transforms, reserving all child counts.

    Text, paths, null handles and empty Forms consume the same shared budget.
    No Python page-object wrappers or image pixels are allocated here.
    """
    remaining = MAX_OBJECTS

    def walk(parent, form=False, depth=0, transform=None):
        nonlocal remaining
        count = raw.FPDFFormObj_CountObjects(parent) if form else raw.FPDFPage_CountObjects(parent)
        if count < 0:
            raise ObjectScanFailed
        if count > remaining:
            raise ObjectLimit
        remaining -= count
        get = raw.FPDFFormObj_GetObject if form else raw.FPDFPage_GetObject
        for index in range(count):
            obj = get(parent, index)
            kind = raw.FPDFPageObj_GetType(obj) if obj else 0
            if kind == raw.FPDF_PAGEOBJ_IMAGE:
                yield obj, transform
            elif kind == raw.FPDF_PAGEOBJ_FORM:
                if depth >= 14:
                    raise ObjectLimit
                matrix = raw.FS_MATRIX()
                if not raw.FPDFPageObj_GetMatrix(obj, matrix):
                    raise ObjectScanFailed
                local = (matrix.a, matrix.b, matrix.c, matrix.d, matrix.e, matrix.f)
                nested = multiply(local, transform) if transform else local
                if not all(math.isfinite(v) for v in nested):
                    raise ObjectScanFailed
                yield from walk(obj, True, depth+1, nested)

    yield from walk(page.raw)
