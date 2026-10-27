# SPDX-License-Identifier: Apache-2.0
"""Regenerate README crops and actual extraction results from synthetic PDFs.

python tools/readme_examples.py --tessdata-dir /path/to/tessdata

Requires the test dependencies. Images are cropped directly from the same PDF
that sailing_pdf extracts. Outputs contain original results, not retyped text.
The generated source PDFs are temporary; no private documents are used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def build(directory, font):
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    sources = []
    path = directory / "korean-ocr.pdf"
    with Image.new("L", (1800, 2400), 255) as image:
        draw = ImageDraw.Draw(image)
        for row, text in enumerate(("CPU 사용량과 API 응답을 확인합니다.",
                                    "첫째, 원문을 보존하고 순서를 점검합니다.",
                                    "한글과 English 문장을 함께 읽습니다.")):
            draw.text((120, 180 + row * 120), text, font=ImageFont.truetype(str(font), 38), fill=0)
        doc = canvas.Canvas(str(path), pagesize=(600, 800), invariant=1)
        doc.drawImage(ImageReader(image), 0, 0, width=600, height=800)
        doc.save()
    sources.append(("korean-ocr", path, (28, 50, 355, 164), "ocr"))
    path = directory / "reading-order.pdf"
    doc = canvas.Canvas(str(path), pagesize=(600, 800), invariant=1)
    doc.setFont("Helvetica-Bold", 12)
    doc.drawString(40, 750, "Two columns, one reading order")
    doc.setFont("Helvetica", 10)
    # Emit right column before left, so content stream order is not the answer.
    for x, first in ((330, 7), (40, 1)):
        for row in range(6):
            doc.drawString(x, 710 - row * 24, f"Step {first + row:02d}. Read this column first." if x == 40
                           else f"Step {first + row:02d}. Then read this column.")
    doc.save()
    sources.append(("reading-order", path, (28, 72, 575, 220), "native"))
    path = directory / "thr-panels.pdf"
    with Image.new("L", (1800, 1440), 255) as image:
        draw = ImageDraw.Draw(image)
        draw.line((50, 690, 1750, 690), fill=0, width=5)
        for panel, (x, y) in enumerate(((70, 100), (950, 100), (70, 800), (950, 800))):
            draw.rectangle((x, y, x + 760, y + 470), outline=0, width=5)
            for row in range(3):
                draw.text((x + 70, y + 80 + row * 110),
                          f"Item {101 + panel * 3 + row}. Read this panel.",
                          font=ImageFont.truetype(str(font), 38), fill=0)
        doc = canvas.Canvas(str(path), pagesize=(600, 480), invariant=1)
        doc.drawImage(ImageReader(image), 0, 0, width=600, height=480)
        doc.save()
    sources.append(("thr-panels", path, (5, 15, 595, 445), "ocr"))
    path = directory / "table.pdf"
    doc = canvas.Canvas(str(path), pagesize=(600, 800), invariant=1)
    doc.setFont("Helvetica", 11)
    for x in (40, 220, 350, 490):
        doc.line(x, 550, x, 710)
    for y in (550, 590, 630, 670, 710):
        doc.line(40, y, 490, y)
    data = (("Item", "Quantity", "Amount"), ("Notebook", "12", "36.00"),
            ("Pen", "20", "10.00"), ("Total", "32", "46.00"))
    for row, values in enumerate(data):
        for x, value in zip((50, 230, 360), values):
            doc.drawString(x, 685 - row * 40, value)
    doc.save()
    sources.append(("table", path, (30, 80, 500, 260), "native"))
    return sources


def eye_path(snippet, blocks, crop, font):
    """Draw the extracted permutation, with connectors routed through whitespace.

    Dots are block-entry anchors, not measured human gaze/fixation locations.
    No expected item IDs participate in ordering or placement.
    """
    from PIL import Image, ImageDraw, ImageFont
    header, footer, scale = 68, 70, 2
    canvas = Image.new("RGB", (snippet.width, snippet.height + header + footer), "#f5f7fc")
    with snippet.convert("RGB") as rgb:
        canvas.paste(rgb, (0, header))
    draw = ImageDraw.Draw(canvas)
    label_font = ImageFont.truetype(str(font), 24)
    number_font = ImageFont.truetype(str(font), 21)
    draw.text((20, 14), "THR reading order / numbered block entries", font=label_font, fill="#16213b")
    colors = ("#1d4ed8", "#047857", "#b45309", "#7e22ce")
    zones, nodes = {}, []
    for block in blocks:
        zone = block.reading_zone_path.split(".band:", 1)[0]
        color = colors[zones.setdefault(zone, len(zones)) % len(colors)]
        rect = tuple(round((value - crop[i % 2]) * scale) for i, value in
                     enumerate((block.rect.x0, block.rect.y0, block.rect.x1, block.rect.y1)))
        left, top, right, bottom = rect
        draw.rounded_rectangle((left - 3, top + header - 5, right + 3, bottom + header + 5),
                               radius=5, outline=color, width=2)
        nodes.append({"number": len(nodes) + 1, "reading_order": block.reading_order,
            "reading_zone_path": block.reading_zone_path, "panel_path": zone,
            "source": block.source, "text": block.content,
            "rect_points": [block.rect.x0, block.rect.y0, block.rect.x1, block.rect.y1],
            "anchor_pixels": [max(18, left - 28), header + (top + bottom) // 2], "color": color})

    def arrow(points, color):
        draw.line(points, fill="white", width=9, joint="curve")
        draw.line(points, fill=color, width=5, joint="curve")
        (ax, ay), (bx, by) = points[-2:]
        angle = math.atan2(by - ay, bx - ax)
        draw.polygon([(bx, by), (bx - 13 * math.cos(angle - .45), by - 13 * math.sin(angle - .45)),
                      (bx - 13 * math.cos(angle + .45), by - 13 * math.sin(angle + .45))], fill=color)

    for previous, current in zip(nodes, nodes[1:]):
        start, end = previous["anchor_pixels"], current["anchor_pixels"]
        if abs(start[0] - end[0]) < 24:
            route = [(start[0], start[1] + 17), (end[0], end[1] - 19)]
        elif end[1] < start[1]:
            # Finish a panel, then return up the clear central gutter.
            gutter = round(snippet.width / 2)
            route = [(start[0], start[1] + 17), (start[0], start[1] + 42),
                     (gutter, start[1] + 42), (gutter, end[1] - 36),
                     (end[0], end[1] - 36), (end[0], end[1] - 19)]
        else:
            gap = round((start[1] + end[1]) / 2 + 12)
            route = [(start[0], start[1] + 17), (start[0], gap), (end[0], gap),
                     (end[0], end[1] - 19)]
        arrow(route, current["color"])
    for node in nodes:
        x, y = node["anchor_pixels"]
        draw.ellipse((x - 17, y - 17, x + 17, y + 17), fill=node["color"], outline="white", width=2)
        draw.text((x, y - 1), str(node["number"]), font=number_font, fill="white", anchor="mm")
    runs = []
    for node in nodes:
        if runs and runs[-1][0] == node["panel_path"]:
            runs[-1][2] = node["number"]
        else:
            runs.append([node["panel_path"], node["number"], node["number"]])
    route_label = "  >  ".join(f"{first}-{last}" if first != last else str(first) for _, first, last in runs)
    draw.text((20, canvas.height - 57), route_label, font=label_font, fill="#16213b")
    draw.text((20, canvas.height - 30), "Actual OCR blocks and zone paths; no measured eye tracking", font=number_font,
              fill="#45516a")
    return canvas, nodes


def main():
    import sailing_pdf
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, default=Path("C:/Windows/Fonts/malgun.ttf")
                        if sys.platform == "win32" else Path("/usr/share/fonts/truetype/nanum/NanumGothic.ttf"))
    parser.add_argument("--tessdata-dir", type=Path)
    parser.add_argument("--tesseract", default="tesseract")
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "assets" / "examples")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    settings = sailing_pdf.Settings(ocr_languages="kor+eng", tesseract_command=args.tesseract,
        tessdata_dir=str(args.tessdata_dir) if args.tessdata_dir else None)
    cases = []
    with tempfile.TemporaryDirectory(prefix="sailing-readme-") as temporary:
        for name, path, crop, source in build(Path(temporary), args.font):
            result = sailing_pdf.extract(path, settings=settings)
            page = result.pages[0]
            # Preserve extraction order; expected labels never sort the blocks.
            blocks = [block for block in page.blocks if block.rect is not None and
                crop[0] <= block.rect.x0 and block.rect.x1 <= crop[2] and
                crop[1] <= block.rect.y0 and block.rect.y1 <= crop[3]]
            if not blocks:
                raise RuntimeError(f"no extracted blocks inside {name} crop")
            nodes = []
            with sailing_pdf.open(path, settings=settings) as document:
                with document[0].get_pixmap(dpi=144) as pix:
                    image = pix.to_pil()
                    try:
                        with image.crop(tuple(round(v * 2) for v in crop)) as snippet:
                            snippet.save(args.output / (name + ".png"))
                            if name == "thr-panels":
                                if page.diagnostics.reading_order_strategy != "thr-hierarchical-1":
                                    raise RuntimeError("THR did not run on the gaze-path example")
                                if len(blocks) != 12 or len({b.reading_zone_path.split(".band:", 1)[0]
                                                           for b in blocks}) != 4:
                                    raise RuntimeError("THR example must have 12 blocks in four panel zones")
                                overlay, nodes = eye_path(snippet, blocks, crop, args.font)
                                with overlay:
                                    overlay.save(args.output / "thr-eye-path.png")
                    finally:
                        image.close()
            cases.append({"name": name, "input_kind": "synthetic_pdf", "source": source,
                "pdf_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "page": 1, "crop_points": crop, "image_dpi": 144,
                "text": "\n\n".join(block.content for block in blocks),
                "markdown": "\n\n".join(block.markdown for block in blocks),
                "rows": [block.rows for block in blocks if block.type == "table"],
                "warnings": page.diagnostics.warnings,
                "reading_order_strategy": page.diagnostics.reading_order_strategy,
                "ordered_blocks": nodes or [{"reading_order": b.reading_order,
                    "reading_zone_path": b.reading_zone_path, "source": b.source,
                    "rect_points": [b.rect.x0, b.rect.y0, b.rect.x1, b.rect.y1], "text": b.content}
                    for b in blocks]})
    data = {"version": sailing_pdf.__version__, "engine": sailing_pdf.engine_info(),
        "method": "Synthetic PDF rendered at 144 DPI and cropped, paired with actual extraction "
                  "blocks inside crop; no retyping or manual correction of results.", "cases": cases}
    (args.output / "results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for case in cases:
        print(case["name"] + "\n" + case["markdown"] + "\n")


if __name__ == "__main__":
    main()
