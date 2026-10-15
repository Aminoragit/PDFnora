# SPDX-License-Identifier: Apache-2.0
"""Check that extraction neither loses nor repeats text, on your own PDFs.

For every page that goes through layout analysis, the visible glyphs PDFium
reports must equal the characters of the text blocks plus the table cells.
Only counts are printed, never document content.

    python benchmarks/conservation.py a.pdf b.pdf
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sailing_pdf  # noqa: E402
from sailing_pdf.paper_columnfix import _characters  # noqa: E402

CONTENT_ORDER = {"unsupported_rotation", "unsupported_text_direction", "unreadable"}


def check(path: Path) -> tuple[int, int, int, int]:
    pages = lost = extra = skipped = 0
    with sailing_pdf.open(path) as document:
        for page in document:
            result = page.extract()
            if result.diagnostics.kind in CONTENT_ORDER:
                skipped += 1
                continue
            native = document._pdf[page.number]
            try:
                glyphs, _raw = _characters(native, document.settings)
            finally:
                native.close()
            expected = Counter(glyph.char for glyph in glyphs)
            found = Counter()
            for block in result.blocks:
                if block.type == "table":
                    found.update(c for row in block.rows for cell in row for c in cell
                                 if not c.isspace())
                elif block.type == "text":
                    found.update(c for c in block.content if not c.isspace())
            lost += sum((expected - found).values())
            extra += sum((found - expected).values())
            pages += 1
    return pages, lost, extra, skipped


def main() -> int:
    failed = False
    for name in sys.argv[1:]:
        pages, lost, extra, skipped = check(Path(name))
        failed |= bool(lost or extra)
        print(f"{Path(name).name[:40]:40} pages {pages:5}  lost {lost:6}  repeated {extra:6}"
              f"  content-order pages {skipped}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
