# SPDX-License-Identifier: Apache-2.0
"""Run the README's text-editing example and render before/after strips of its saved page.

Needs a bundled engine with text editing (``engine_info()["text_editing"]``).
Writes the sample, annotation, and text-editing images in ``docs/assets``.
"""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont

import pdfnora

DPI = 192
SCALE = DPI / 72
# Strips in page points (x0, y0, x1, y1): title, first body line, table head + North row.
STRIPS = ((50, 46, 292, 84), (50, 114.5, 292, 131), (50, 298, 292, 364))
GAP, PAD = 28, 18
REMOVED, ADDED = (225, 85, 64, 58), (18, 156, 122, 64)
INK, FRAME = "#111d2c", "#e6efec"


def run_example(output: Path):
    # Keep this in sync with the README text replacement example.
    with pdfnora.open(ROOT / "examples" / "report.pdf") as doc:
        page = doc[0]
        [change] = page.replace_text("Quarterly Sales Report", "Quarterly Sales Review")
        assert len(page.replace_text("120", "125")) == 1
        assert page.delete_text("strong ") == 7
        doc.save(output)
    print(change.font, round(change.scale, 2), change.visible)
    return change


def strips(path: Path, marks) -> Image.Image:
    with pdfnora.open(path) as doc:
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


def framed(image: Image.Image, label: str) -> Image.Image:
    header, margin = 54, 18
    card = Image.new("RGB", (image.width + 2 * margin, image.height + header + margin), FRAME)
    draw = ImageDraw.Draw(card)
    draw.rectangle((0, 0, card.width, header), fill=INK)
    font = ImageFont.load_default(size=21)
    draw.text((margin, header // 2), "pdfnora", font=font, fill="#65e0bd", anchor="lm")
    draw.text((card.width - margin, header // 2), label, font=font,
              fill="#f7f1e5", anchor="rm")
    card.paste(image, (margin, header))
    return card


def render_sample(path: Path, label: str, output: Path) -> None:
    with pdfnora.open(path) as doc, doc[0].get_pixmap(dpi=120) as pixmap:
        with pixmap.to_pil() as image:
            scale = 120 / 72
            area = tuple(round(bound * scale) for bound in (42, 38, 550, 478))
            framed(image.crop(area), label).save(output, optimize=True)


def main():
    assets = ROOT / "docs" / "assets"
    sample = ROOT / "examples" / "report.pdf"
    render_sample(sample, "Input PDF", assets / "readme-demo-page.png")
    with TemporaryDirectory() as directory:
        directory = Path(directory)
        annotated = directory / "annotated.pdf"
        with pdfnora.open(sample) as doc:
            page = doc[0]
            [deleted] = page.search_for("strong ", match_case=True)
            page.add_highlight_annot(page.search_for("Quarterly Sales Report"))
            page.add_rect_annot(page.find_tables()[0].bbox, color=(0.12, 0.44, 0.4))
            page.insert_text((60, 450), "Reviewed with pdfnora", fontsize=11)
            doc.save(annotated)
        render_sample(annotated, "Annotated PDF", assets / "readme-edit.png")

        revised = directory / "revised.pdf"
        run_example(revised)
        with pdfnora.open(revised) as doc:
            text = doc[0].get_text("raw")
            assert "Quarterly Sales Review" in text and "125" in text
            assert "Quarterly Sales Report" not in text and "strong" not in text

        before = framed(strips(sample, {"search": ("Report", "strong ", "120"),
                                       "color": REMOVED}), "Before")
        after = framed(strips(revised, {"search": ("Review", "125"), "boxes": (deleted,),
                                        "color": ADDED}), "After")
        before.save(assets / "readme-text-edit-before.png", optimize=True)
        after.save(assets / "readme-text-edit-after.png", optimize=True)
        comparison = Image.new("RGB", (before.width + after.width + PAD, before.height), "white")
        comparison.paste(before, (0, 0))
        comparison.paste(after, (before.width + PAD, 0))
        comparison.save(assets / "readme-text-edit.png", optimize=True)


ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    main()
