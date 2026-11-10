# SPDX-License-Identifier: Apache-2.0
"""Validate worker JSON types before constructing public result objects."""

import json
import math
import re

_SURROGATE = re.compile("[\ud800-\udfff]")


def _invalid():
    raise ValueError("worker_result_invalid")


def load_message(payload):
    """Do not silently replace duplicate fields or accept non-JSON numbers."""
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                _invalid()
            result[key] = value
        return result

    return json.loads(payload, object_pairs_hook=unique_object,
                      parse_constant=lambda _value: _invalid())


def _mapping(value, required, optional=()):
    if (
        type(value) is not dict
        or not set(required).issubset(value)
        or set(value).difference(required, optional)
    ):
        _invalid()


def _integer(value, minimum=0):
    if type(value) is not int or value < minimum:
        _invalid()


def _number(value, *, positive=False):
    if type(value) not in (int, float):
        _invalid()
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite or positive and value <= 0:
        _invalid()


def _text(value, *, nullable=False):
    if not (nullable and value is None) and type(value) is not str:
        _invalid()
    if type(value) is str and _SURROGATE.search(value):
        _invalid()


def _array(value):
    if type(value) is not list:
        _invalid()


def _asset(value):
    from .extraction import _ASSET_NAME

    _text(value, nullable=True)
    if value is not None and not _ASSET_NAME.fullmatch(value):
        _invalid()


def _box(value, *, nullable=False):
    if value is None and nullable:
        return
    _mapping(value, ("x0", "y0", "x1", "y1"))
    for v in value.values():
        _number(v)
    if value["x1"] < value["x0"] or value["y1"] < value["y0"]:
        _invalid()


def _block(value, width, height):
    _mapping(value, ("type", "bbox", "content", "markdown", "rect", "rows", "cells"),
             ("image_path", "reading_order", "reading_zone_path", "source"))
    if value["type"] not in ("text", "image", "table"):
        _invalid()
    for key in ("content", "markdown"):
        _text(value[key])
    _mapping(value["bbox"], ("x", "y", "w", "h"))
    for v in value["bbox"].values():
        _integer(v)
    pixels = value["bbox"]
    if pixels["x"] + pixels["w"] > width or pixels["y"] + pixels["h"] > height:
        _invalid()
    _box(value["rect"], nullable=True)
    _asset(value.get("image_path"))
    if value.get("reading_order") is not None:
        _integer(value["reading_order"])
    _text(value.get("reading_zone_path"), nullable=True)
    if value.get("source", "native") not in ("native", "ocr", "hybrid"):
        _invalid()
    rows, cells = value["rows"], value["cells"]
    if rows is not None:
        _array(rows)
        columns = None
        for row in rows:
            _array(row)
            if columns is None:
                columns = len(row)
            if len(row) != columns:
                _invalid()
            for text in row:
                _text(text)
    if cells is not None:
        _array(cells)
        if rows is None:
            _invalid()
        for cell in cells:
            _mapping(cell, ("row", "column", "row_span", "column_span", "text", "bbox"))
            for name in ("row", "column"):
                _integer(cell[name])
            for name in ("row_span", "column_span"):
                _integer(cell[name], 1)
            _text(cell["text"])
            _box(cell["bbox"])
            if (cell["row"] + cell["row_span"] > len(rows)
                    or cell["column"] + cell["column_span"] > (len(rows[0]) if rows else 0)):
                _invalid()


def validate_result(data, settings, *, expected_dpi=None, expected_pages=None):
    """JSON payload size is bounded by the parent pipe before this linear pass."""
    _mapping(data, ("dpi", "pages", "engine_version"),
             ("schema_version", "engine", "layout_version"))
    _integer(data["dpi"], 36)
    if expected_dpi is not None and data["dpi"] != expected_dpi:
        _invalid()
    if data["dpi"] > 300 or type(data.get("schema_version", 1)) is not int or data.get("schema_version", 1) != 1:
        _invalid()
    for key in ("engine_version", "engine", "layout_version"):
        if key in data:
            _text(data[key])
    _array(data["pages"])
    if expected_pages is not None and len(data["pages"]) != len(expected_pages):
        _invalid()
    if len(data["pages"]) > settings.max_pages:
        raise ValueError("page_limit_exceeded")
    characters = 0
    for number, page in enumerate(data["pages"], 1):
        _mapping(page, ("number", "width", "height", "width_px", "height_px", "rotation",
                        "title", "blocks", "diagnostics"), ("image_path",))
        _integer(page["number"], 1)
        if page["number"] != (expected_pages[number - 1] if expected_pages is not None else number):
            _invalid()
        for key in ("width", "height"):
            _number(page[key], positive=True)
        for key in ("width_px", "height_px"):
            _integer(page[key], 1)
        try:
            expected_size = tuple(math.ceil(page[key] * data["dpi"] / 72.0)
                                  for key in ("width", "height"))
        except OverflowError:
            _invalid()
        if (page["width_px"], page["height_px"]) != expected_size:
            _invalid()
        _integer(page["rotation"])
        if page["rotation"] not in (0, 90, 180, 270):
            _invalid()
        _text(page["title"])
        _asset(page.get("image_path"))
        diagnostics = page["diagnostics"]
        _mapping(diagnostics, ("kind", "confidence", "split_x", "warnings"),
                 ("reading_order_strategy",))
        _text(diagnostics["kind"])
        if "reading_order_strategy" in diagnostics:
            _text(diagnostics["reading_order_strategy"])
        _number(diagnostics["confidence"])
        if not 0 <= diagnostics["confidence"] <= 1:
            _invalid()
        if diagnostics["split_x"] is not None:
            _number(diagnostics["split_x"])
        _array(diagnostics["warnings"])
        for warning in diagnostics["warnings"]:
            _text(warning)
        _array(page["blocks"])
        for block in page["blocks"]:
            _block(block, page["width_px"], page["height_px"])
            characters += len(block["content"]) + len(block["markdown"])
            if characters > settings.max_output_chars:
                raise ValueError("output_limit_exceeded")
