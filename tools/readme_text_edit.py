# SPDX-License-Identifier: Apache-2.0
"""Run the README's text-editing example and render before/after strips of its saved page.

Needs a bundled engine with text editing (``engine_info()["text_editing"]``).
Writes ``docs/assets/readme-text-edit-before.png`` and ``readme-text-edit-after.png``.
"""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw

import sailing_pdf

DPI = 192
SCALE = DPI / 72
# Strips in page points (x0, y0, x1, y1): title, first body line, table head + North row.
STRIPS = ((50, 46, 292, 84), (50, 114.5, 292, 131), (50, 298, 292, 364))
GAP, PAD = 28, 18
REMOVED, ADDED = (225, 60, 60, 60), (30, 160, 80, 60)


def run_example(output: Path):
    # Same code as the README "기존 텍스트 교체 · 삭제" example.
    with sailing_pdf.open(ROOT / "examples" / "report.pdf") as doc:
        page = doc[0]
        [change] = page.replace_text("Quarterly Sales Report", "Quarterly Sales Review")
        assert len(page.replace_text("120", "125")) == 1
        assert page.delete_text("strong ") == 7
        doc.save(output)
    print(change.font, round(change.scale, 2), change.visible)
    return change


def strips(path: Path, marks) -> Image.Image:
    with sailing_pdf.open(path) as doc:
        page = doc[0]
        boxes = [box for text in marks.get("search", ()) for box in page.search_for(text, match_case=True)]
        boxes += list(marks.get("boxes", ()))
        with page.get_pixmap(dpi=DPI) as pixmap:
            full = pixmap.to_pil().convert("RGBA")
    overlay = Image.new("RGBA", full.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for box in boxes:
        draw.rounded_rectangle(
            [box.x0 * SCALE - 4, box.y0 * SCALE - 4, box.x1 * SCALE + 4, box.y1 * SCALE + 4],
            radius=6, fill=marks["color"])
    full = Image.alpha_composite(full, overlay).convert("RGB")
    crops = [full.crop(tuple(round(v * SCALE) for v in strip)) for strip in STRIPS]
    width = max(crop.width for crop in crops) + 2 * PAD
    height = sum(crop.height for crop in crops) + GAP * (len(crops) - 1) + 2 * PAD
    sheet = Image.new("RGB", (width, height), "white")
    line = ImageDraw.Draw(sheet)
    y = PAD
    for index, crop in enumerate(crops):
        sheet.paste(crop, (PAD, y))
        y += crop.height
        if index < len(crops) - 1:
            middle = y + GAP // 2
            line.line([(PAD, middle), (width - PAD, middle)], fill=(222, 226, 231), width=2)
            y += GAP
    return sheet


def main():
    assets = ROOT / "docs" / "assets"
    with sailing_pdf.open(ROOT / "examples" / "report.pdf") as doc:
        [deleted] = doc[0].search_for("strong ", match_case=True)
    with TemporaryDirectory() as directory:
        output = Path(directory) / "revised.pdf"
        run_example(output)
        with sailing_pdf.open(output) as doc:
            text = doc[0].get_text("raw")
            assert "Quarterly Sales Review" in text and "125" in text
            assert "Quarterly Sales Report" not in text and "strong" not in text
        strips(ROOT / "examples" / "report.pdf",
               {"search": ("Report", "strong ", "120"), "color": REMOVED}
               ).save(assets / "readme-text-edit-before.png", optimize=True)
        strips(output, {"search": ("Review", "125"), "boxes": (deleted,), "color": ADDED}
               ).save(assets / "readme-text-edit-after.png", optimize=True)


ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    main()
