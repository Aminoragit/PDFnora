# SPDX-License-Identifier: Apache-2.0
"""Measure how PDFium regeneration affects existing page content.

Run with the installed sailing_pdf and pypdf, for example:
    python -m tools.probe_regeneration --pages 3 examples/report.pdf
"""
from __future__ import annotations

import argparse
import ctypes
import io
import json
import re
from collections import Counter
from contextlib import closing
from pathlib import Path

from PIL import ImageChops
from pypdf import PdfReader, PdfWriter
from pypdf._cmap import get_encoding
from pypdf.generic import ContentStream, DecodedStreamObject, DictionaryObject, NameObject

from sailing_pdf._engine import ENGINE_VERSION, pdfium, pdfium_raw as raw


OPERATORS = b"TJ Tj Tc Tw Tz Ts TL BDC BMC sh BI gs Do W".split()


def page_state(page):
    image = page.render(scale=1, grayscale=True)
    try:
        pixels = image.to_pil().copy()
    finally:
        image.close()
    with closing(page.get_textpage()) as text:
        boxes = [
            (raw.FPDFText_GetUnicode(text, index), text.get_charbox(index))
            for index in range(text.count_chars())
        ]
        return pixels, text.get_text_bounded(), boxes


def streams(data, index):
    contents = PdfReader(io.BytesIO(data)).pages[index].get("/Contents")
    if contents is None:
        return [], {}, []
    contents = contents.get_object()
    parts = [item.get_object() for item in contents] if isinstance(contents, list) else [contents]
    parsed = Counter(op for _, op in ContentStream(contents, None).operations)
    parsed[b"BI"] += parsed[b"INLINE IMAGE"]
    return ([part.get_data() for part in parts],
            {op.decode(): parsed[op] for op in OPERATORS},
            [str(part.get("/Filter")) for part in parts])


def mark_text_dirty(page):
    for obj in page.get_objects(max_depth=1):
        if obj.type == raw.FPDF_PAGEOBJ_TEXT:
            rgba = [ctypes.c_uint() for _ in range(4)]
            assert raw.FPDFPageObj_GetFillColor(obj, *(ctypes.byref(v) for v in rgba))
            assert raw.FPDFPageObj_SetFillColor(obj, *(v.value for v in rgba))
            return True
    return False


def insert_text(pdf, page):
    obj = raw.FPDFPageObj_NewTextObj(pdf, b"Helvetica", 1)
    assert obj
    codes = (ctypes.c_uint32 * 1)(ord("x"))
    assert raw.FPDFText_SetCharcodes(obj, codes, len(codes))
    assert raw.FPDFPageObj_SetMatrix(obj, raw.FS_MATRIX(1, 0, 0, 1, -20, -20))
    assert raw.FPDFPage_InsertObject(page, obj)
    return True


def save_pdf(pdf):
    output = io.BytesIO()
    pdf.save(output, flags=raw.FPDF_NO_INCREMENTAL)
    return output.getvalue()


def measure(data, index, mode, before, original):
    with pdfium.PdfDocument(data) as pdf, closing(pdf[index]) as page:
        changed = mark_text_dirty(page) if mode == "dirty" else insert_text(pdf, page)
        if not changed:
            return {"mode": mode, "skipped": "no top-level text"}
        assert raw.FPDFPage_GenerateContent(page)
        output = save_pdf(pdf)
    new_streams, new_ops, filters = streams(output, index)
    with pdfium.PdfDocument(output) as pdf, closing(pdf[index]) as page:
        image, extracted, boxes = page_state(page)
    old_image, old_text, old_boxes = before
    old_streams, old_ops, _ = original
    difference = ImageChops.difference(old_image, image).histogram()
    # The insert probe adds an off-page glyph. Compare the common prefix in that mode.
    compared = list(zip(old_boxes, boxes))
    max_shift = max((abs(a - b) for (_, box), (_, other) in compared
                     for a, b in zip(box, other)), default=0)
    return {
        "mode": mode, "pixels_changed": sum(difference[33:]),
        "page_text_equal": old_text == extracted,
        "original_streams_retained": all(any(part in new for new in new_streams)
                                         for part in old_streams),
        "operators_before": old_ops, "operators_after": new_ops, "filters": filters,
        "characters_before": len(old_boxes), "characters_after": len(boxes),
        "compared_characters_equal": all(a == b for (a, _), (b, _) in compared),
        "max_char_box_delta": max_shift,
    }


def font_fixture(font, codes, *, ctm=b"", double_draw=False):
    writer = PdfWriter()
    page = writer.add_blank_page(280, 150)
    font = (font.clone(writer) if font is not None else DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    }))
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    shown = b"<" + codes.hex().encode() + b"> Tj"
    content = b"q 0.3 w " + ctm + b" BT /F1 24 Tf 2 Tr 30 75 Td " + shown
    if double_draw:
        content += b" 0.5 0 Td " + shown
    stream = DecodedStreamObject()
    stream.set_data(content + b" ET Q")
    page[NameObject("/Contents")] = writer._add_object(stream)
    return writer.write(io.BytesIO())[1].getvalue()


def cid_sample(path):
    for page in PdfReader(path).pages[:3]:
        fonts = page["/Resources"].get("/Font", {}).get_object()
        for entry in fonts.values():
            font = entry.get_object()
            if font.get("/Subtype") != "/Type0" or font.get("/Encoding") != "/Identity-H":
                continue
            _, mapping = get_encoding(font)
            for code, unicode in mapping.items():
                if (isinstance(code, str) and len(code) == len(unicode) == 1
                        and "\uac00" <= unicode <= "\ud7a3"):
                    return entry, ord(code).to_bytes(2, "big")
    raise ValueError("no horizontal Korean CID sample")


def copy_font_and_style(pdf, page, charcodes):
    original = next(obj for obj in page.get_objects(max_depth=1)
                    if obj.type == raw.FPDF_PAGEOBJ_TEXT)
    font = raw.FPDFTextObj_GetFont(original)
    size, width, matrix = ctypes.c_float(), ctypes.c_float(), raw.FS_MATRIX()
    assert raw.FPDFTextObj_GetFontSize(original, size)
    assert raw.FPDFPageObj_GetStrokeWidth(original, width)
    assert raw.FPDFPageObj_GetMatrix(original, matrix)
    mode = raw.FPDFTextObj_GetTextRenderMode(original)
    obj = raw.FPDFPageObj_CreateTextObj(pdf, font, size)
    assert obj
    codes = (ctypes.c_uint32 * len(charcodes))(*charcodes)
    assert raw.FPDFText_SetCharcodes(obj, codes, len(codes))
    assert raw.FPDFPageObj_SetMatrix(obj, matrix)
    assert raw.FPDFPageObj_SetStrokeWidth(obj, width)
    assert raw.FPDFTextObj_SetTextRenderMode(obj, mode)
    for get, set_color in ((raw.FPDFPageObj_GetFillColor, raw.FPDFPageObj_SetFillColor),
                           (raw.FPDFPageObj_GetStrokeColor, raw.FPDFPageObj_SetStrokeColor)):
        rgba = [ctypes.c_uint() for _ in range(4)]
        assert get(original, *rgba)
        assert set_color(obj, *(value.value for value in rgba))
    return obj


def font_probe(label, data, charcodes):
    with pdfium.PdfDocument(data) as pdf, closing(pdf[0]) as page:
        original, text, _ = page_state(page)
        new_obj = copy_font_and_style(pdf, page, charcodes)
        assert raw.FPDFPage_InsertObject(page, new_obj)
        assert raw.FPDFPage_GenerateContent(page)
        output = save_pdf(pdf)
    # Isolate the newly written object, preserving its generated font and graphics resources.
    writer = PdfWriter(clone_from=io.BytesIO(output))
    contents = writer.pages[0]["/Contents"]
    assert len(contents) == 2
    writer.pages[0][NameObject("/Contents")] = contents[-1]
    only_new = writer.write(io.BytesIO())[1].getvalue()
    with pdfium.PdfDocument(only_new) as pdf, closing(pdf[0]) as page:
        copied, new_text, _ = page_state(page)
    print(json.dumps({
        "font_probe": label,
        "expected_characters": len(charcodes),
        "text_equal": text == new_text and bool(text.strip()),
        "nonwhite_pixels": sum(original.histogram()[:255]),
        "different_pixels": sum(ImageChops.difference(original, copied).histogram()[1:]),
        "stroke_width_written": bool(re.search(rb"(?:0?\.3[0-9]*) w\b",
                                               streams(output, 0)[0][-1])),
    }))


def extra_probes(cid_source):
    font_probe("simple", font_fixture(None, b"Bold"), b"Bold")
    font, code = cid_sample(cid_source)
    font_probe("korean_cid", font_fixture(font, code), [int.from_bytes(code, "big")])
    # Nonuniform graphics-state scaling exposes stroke changes that a text
    # matrix alone cannot reproduce.
    font_probe("scaled_stroke", font_fixture(None, b"Bold", ctm=b"1.5 0 0 0.75 0 0 cm"),
               b"Bold")

    source = font_fixture(None, b"Double", double_draw=True)
    with pdfium.PdfDocument(source) as pdf, closing(pdf[0]) as page:
        with closing(page.get_textpage()) as text:
            with closing(text.search("Double")) as search:
                hits = sum(1 for _ in iter(search.get_next, None))
                print(json.dumps({"drawn_copies": 2, "search_hits": hits,
                                  "extracted_characters": text.count_chars()}))

    marker = b"/SailingOrphanProbe BX EX"
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    doomed = writer.add_blank_page(200, 200)
    content = DecodedStreamObject()
    content.set_data(marker)
    ref = writer._add_object(content)
    doomed[NameObject("/Contents")] = ref
    with pdfium.PdfDocument(writer.write(io.BytesIO())[1].getvalue()) as pdf:
        raw.FPDFPage_Delete(pdf, 1)
        output = save_pdf(pdf)
    reader = PdfReader(io.BytesIO(output))
    retained = ref.idnum in reader.xref.get(0, {})
    obj = reader.get_object(ref.idnum) if retained else None
    print(json.dumps({"deleted_page_stream_retained": bool(
        hasattr(obj, "get_data") and marker in obj.get_data())}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", nargs="+", type=Path)
    parser.add_argument("--pages", type=int, default=3)
    parser.add_argument("--cid-source", type=Path,
                        help="PDF with a Korean Identity-H font for additional font probes")
    args = parser.parse_args()
    print(json.dumps({"engine": ENGINE_VERSION}))
    for path in args.pdf:
        data = path.read_bytes()
        with pdfium.PdfDocument(data) as pdf:
            for index in range(min(args.pages, len(pdf))):
                with closing(pdf[index]) as page:
                    before = page_state(page)
                original = streams(data, index)
                for mode in ("dirty", "insert"):
                    print(json.dumps({"document": path.name, "page": index + 1,
                                      **measure(data, index, mode, before, original)}))
    if args.cid_source is not None:
        extra_probes(args.cid_source)


if __name__ == "__main__":
    main()
