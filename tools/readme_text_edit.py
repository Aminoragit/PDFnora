# SPDX-License-Identifier: Apache-2.0
"""Run the README's text-editing example and render its saved page."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

import sailing_pdf


def main():
    root = Path(__file__).resolve().parents[1]
    with TemporaryDirectory() as directory:
        output = Path(directory) / "revised.pdf"
        with sailing_pdf.open(root / "examples" / "report.pdf") as doc:
            assert doc.replace_text("Quarterly Sales Report", "Quarterly Sales Review", pages=[0])
            assert doc[0].delete_text("strong ") == 7
            doc.save(output)

        with sailing_pdf.open(output) as doc:
            text = doc[0].get_text("raw")
            assert "Quarterly Sales Review" in text
            assert "Quarterly Sales Report" not in text and "strong" not in text
            with doc[0].get_pixmap(dpi=144) as image:
                image.save(root / "docs" / "assets" / "readme-text-edit.png")


if __name__ == "__main__":
    main()
