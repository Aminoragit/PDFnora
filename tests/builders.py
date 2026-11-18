# SPDX-License-Identifier: Apache-2.0
"""Synthetic PDF builders. Tests never use private or downloaded documents."""
from __future__ import annotations

import os
import re
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

import sailing_pdf

WIDTH, HEIGHT = A4
# Child processes run from the directory the package was imported from (the checkout, or
# site-packages for an installed wheel), so they import that same package.
REPO_ROOT = Path(sailing_pdf.__file__).resolve().parents[1]
# Set by the release workflow for wheels tested under qemu-user (Linux aarch64 on x64):
# slower by an order of magnitude, and RLIMIT_AS of the emulated process is ignored.
EMULATED = os.environ.get("SAILING_PDF_TEST_EMULATED") == "1"


def article_ids(text: str) -> list[int]:
    return [int(value) for value in re.findall(r"Article\s+(\d{3})\.", text)]


def paper(path: Path, pages: int = 1, form: bool = False, separator: bool = False) -> Path:
    document = canvas.Canvas(str(path), pagesize=A4)
    for page in range(pages):
        document.setFont("Helvetica-Bold", 15)
        document.drawCentredString(WIDTH / 2, HEIGHT - 36, "Study of Independent PDF Reading Order")
        document.setFont("Helvetica", 9)
        for start, xpos in ((page * 20 + 1, 50), (page * 20 + 11, 325)):
            for row in range(10):
                document.drawString(xpos, HEIGHT - 75 - row * 16,
                                    f"Article {start + row:03d}. Each column must keep its ordering.")
        if separator:
            document.setFont("Helvetica-Bold", 12)
            document.drawCentredString(WIDTH / 2, HEIGHT - 250, "FULL WIDTH SECTION SEPARATOR")
            document.setFont("Helvetica", 9)
            for start, xpos in ((21, 50), (31, 325)):
                for row in range(10):
                    document.drawString(xpos, HEIGHT - 280 - row * 16,
                                        f"Article {start + row:03d}. Each column must keep its ordering.")
        document.showPage()
    if form:
        document.setFont("Helvetica", 10)
        for row in range(10):
            for col, xpos in enumerate((50, 185, 320, 465)):
                document.drawString(xpos, HEIGHT - 90 - row * 18, f"Form {row} item {col}")
        document.showPage()
    document.save()
    return path


def single_column(path: Path, size=A4, rows: int = 22) -> Path:
    document = canvas.Canvas(str(path), pagesize=size)
    document.setFont("Helvetica", 10)
    for row in range(rows):
        document.drawString(55, size[1] - 70 - row * 16,
                            f"Paragraph line {row:02d} in one single reading column document.")
    document.showPage()
    document.save()
    return path


def ruled_table(path: Path) -> Path:
    document = canvas.Canvas(str(path), pagesize=A4)
    document.setFont("Helvetica", 10)
    for x in (50, 200, 350, 500):
        document.line(x, HEIGHT - 180, x, HEIGHT - 60)
    for y in (60, 90, 120, 150, 180):
        document.line(50, HEIGHT - y, 500, HEIGHT - y)
    for row in range(4):
        for column in range(3):
            document.drawString(60 + column * 150, HEIGHT - 80 - row * 30, f"Cell-{row}-{column}")
    document.save()
    return path


def korean_font() -> Path | None:
    candidates = [os.environ.get("SAILING_PDF_TEST_FONT", ""),
                  "C:/Windows/Fonts/malgun.ttf",
                  "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
                  "/Library/Fonts/NanumGothic.ttf"]
    return next((Path(c) for c in candidates if c and Path(c).is_file()), None)


