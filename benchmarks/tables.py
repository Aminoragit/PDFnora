# SPDX-License-Identifier: Apache-2.0
"""Table accuracy against known answers, scored feature by feature.

Answers come from two places:

- a built-in synthetic set: pages with known tables (a ruled grid, merged cells and
  empty cells, a two-level header, a borderless table, ruled and borderless tables
  on one page) and pages with none (two-column prose, a diagram or staggered labels
  beside a ruled table, where only the ruled table counts);
- labelled real documents (``--labels DIR``): every ``name.pdf`` there with an answer
  file ``name.tables.json``. Answers name the document's family and split, and
  scores are reported per family and split, never pooled across them, so a
  template seen while tuning cannot lift a test score.

Each score stands on its own:

    detection  precision and recall of tables; a found table matches an answer
               table when their boxes overlap with IoU >= 0.9
    structure  share of answer tables found with exactly their grid: the same
               cells at the same rows and columns with the same spans
    cells      share of answer cells found at the same row, column and span with
               the same text (white space ignored)

A missed table counts against recall, structure and cells alike: it is never left
out to lift an average.

Answer file (coordinates are visible-page top-left points, as sailing_pdf reports):

    {"family": "invoice", "split": "test", "source": "where it came from, its rights",
     "pages": {"1": [{"bbox": [x0, y0, x1, y1],
                      "cells": [{"row": 0, "column": 0, "row_span": 1,
                                 "column_span": 2, "text": "Name"}, ...]}]}}

A page listed with no tables (``"3": []``) is an answer too: any table found there
is a false positive. Pages not listed are not scored.

    python benchmarks/tables.py                        # synthetic set (needs reportlab)
    python benchmarks/tables.py --labels labelled/     # your labelled documents
    python benchmarks/tables.py --write-answers DIR    # the synthetic set as labelled files
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sailing_pdf  # noqa: E402

MATCH_IOU = 0.9


def _iou(a, b) -> float:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    inter = width * height
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / area if area > 0 else 0.0


def _text(value: str) -> str:
    return re.sub(r"\s+", "", value or "")


def _grid(table: dict) -> set:
    return {(c["row"], c["column"], c["row_span"], c["column_span"]) for c in table["cells"]}


def answer(table) -> dict:
    """A sailing_pdf Table in the answer format."""
    return {"bbox": [table.bbox.x0, table.bbox.y0, table.bbox.x1, table.bbox.y1],
            "cells": [{"row": c.row, "column": c.column, "row_span": c.row_span,
                       "column_span": c.column_span, "text": c.text} for c in table.cells]}


def score_page(truth: list[dict], found: list[dict]) -> Counter:
    """Counts for one page: tables matched, missed and extra; exact grids; cells right."""
    counts = Counter(truth_tables=len(truth), found_tables=len(found),
                     truth_cells=sum(len(t["cells"]) for t in truth))
    pairs = sorted(((_iou(t["bbox"], f["bbox"]), i, k) for i, t in enumerate(truth)
                    for k, f in enumerate(found)), reverse=True)
    used_truth, used_found = set(), set()
    for iou, i, k in pairs:
        if iou < MATCH_IOU or i in used_truth or k in used_found:
            continue
        used_truth.add(i)
        used_found.add(k)
        expected, got = truth[i], found[k]
        counts["matched"] += 1
        counts["exact_structure"] += _grid(expected) == _grid(got)
        cells = {(c["row"], c["column"], c["row_span"], c["column_span"]): _text(c["text"])
                 for c in got["cells"]}
        counts["cells_right"] += sum(
            cells.get((c["row"], c["column"], c["row_span"], c["column_span"])) == _text(c["text"])
            for c in expected["cells"])
    return counts


def summary(counts: Counter) -> dict:
    def share(part, whole):
        return round(counts[part] / counts[whole], 4) if counts[whole] else None
    return {"tables": counts["truth_tables"], "found": counts["found_tables"],
            "precision": share("matched", "found_tables"),
            "recall": share("matched", "truth_tables"),
            "structure": share("exact_structure", "truth_tables"),
            "cells": share("cells_right", "truth_cells")}


def found_tables(source, page: int) -> list[dict]:
    with sailing_pdf.open(source) as document:
        return [answer(table) for table in document[page - 1].find_tables()]


# ---------------------------------------------------------------- synthetic set

def _cells(rows: list[list[str]], spans: dict | None = None) -> list[dict]:
    """Answer cells of a grid; ``spans`` maps (row, column) to (row_span, column_span) and
    the positions a span covers are left out."""
    spans = spans or {}
    covered = {(r + dr, c + dc) for (r, c), (rs, cs) in spans.items()
               for dr in range(rs) for dc in range(cs) if dr or dc}
    return [{"row": r, "column": c, "row_span": spans.get((r, c), (1, 1))[0],
             "column_span": spans.get((r, c), (1, 1))[1], "text": text}
            for r, row in enumerate(rows) for c, text in enumerate(row) if (r, c) not in covered]


def _ruled(document, x0: float, top: float, widths, rows, height: float = 24, page_height=842,
           spans: dict | None = None, size: float = 9) -> dict:
    """Draw a ruled grid (spans leave out the inner rules) and return its answer."""
    spans = spans or {}
    xs = [x0]
    for width in widths:
        xs.append(xs[-1] + width)
    ys = [top + k * height for k in range(len(rows) + 1)]  # visible, top-down
    covered_v = {(r + dr, c + dc) for (r, c), (rs, cs) in spans.items()
                 for dr in range(rs) for dc in range(1, cs)}   # no rule left of these
    covered_h = {(r + dr, c + dc) for (r, c), (rs, cs) in spans.items()
                 for dr in range(1, rs) for dc in range(cs)}   # no rule above these
    for r in range(len(rows)):
        for c in range(len(widths) + 1):
            if (r, c) not in covered_v:
                document.line(xs[c], page_height - ys[r], xs[c], page_height - ys[r + 1])
    for r in range(len(rows) + 1):
        for c in range(len(widths)):
            if (r, c) not in covered_h:
                document.line(xs[c], page_height - ys[r], xs[c + 1], page_height - ys[r])
    document.setFont("Helvetica", size)
    for (r, c) in ((r, c) for r in range(len(rows)) for c in range(len(widths))):
        if rows[r][c]:
            rs, cs = spans.get((r, c), (1, 1))
            document.drawString(xs[c] + 6, page_height - (ys[r] + ys[r + rs]) / 2 - size / 3,
                                rows[r][c])
    return {"bbox": [xs[0], ys[0], xs[-1], ys[-1]], "cells": _cells(rows, spans)}


def _borderless(document, x_positions, top: float, rows, leading: float = 22,
                page_height=842, size: float = 9) -> dict:
    """Draw words aligned in columns, without rules, and return the answer's cells; its
    box, the extent of the words' glyphs, is read back from the page (``_with_box``)."""
    document.setFont("Helvetica", size)
    for r, row in enumerate(rows):
        for x, text in zip(x_positions, row):
            document.drawString(x, page_height - top - r * leading, text)
    return {"cells": _cells(rows)}


def synthetic() -> list[tuple[str, bytes, list[dict]]]:
    """``(case, pdf bytes, answer tables of its page)``; one page per case."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    width, height = A4
    cases = []

    def page(name, draw):
        buffer = io.BytesIO()
        document = canvas.Canvas(buffer, pagesize=A4, pageCompression=0)
        truth = draw(document)
        document.save()
        cases.append((name, buffer.getvalue(), truth))

    def ruled_grid(document):
        rows = [["Region", "Units", "Revenue"], ["North", "120", "4,310"],
                ["South", "95", "3,870"], ["East", "143", "5,020"], ["West", "77", "2,990"]]
        return [_ruled(document, 60, 80, (150, 120, 120), rows)]

    def merged(document):
        rows = [["Name", "Scores", ""], ["Kim", "90", ""], ["", "85", "77"],
                ["Lee", "70", "88"]]
        return [_ruled(document, 60, 80, (120, 120, 120), rows,
                       spans={(0, 1): (1, 2), (1, 0): (2, 1)})]

    def two_level_header(document):
        rows = [["Item", "2023", "", "2024", ""], ["", "Q1", "Q2", "Q1", "Q2"],
                ["Sales", "10", "12", "14", "15"], ["Costs", "7", "8", "9", "9"]]
        return [_ruled(document, 50, 80, (110, 90, 90, 90, 90), rows,
                       spans={(0, 0): (2, 1), (0, 1): (1, 2), (0, 3): (1, 2)})]

    def borderless_only(document):
        rows = [["Model", "Params", "Score"], ["Small", "12M", "71.2"],
                ["Base", "110M", "78.4"], ["Large", "340M", "80.5"]]
        return [_borderless(document, (80, 260, 420), 100, rows)]

    def ruled_and_borderless(document):
        first = _ruled(document, 60, 80, (150, 120, 120),
                       [["Code", "Name", "Status"], ["A1", "Alpha", "open"],
                        ["B2", "Beta", "closed"]])
        rows = [["Week", "Visits", "Orders"], ["W1", "310", "21"], ["W2", "287", "19"],
                ["W3", "342", "25"]]
        return [first, _borderless(document, (80, 260, 420), 260, rows)]

    def prose(document):
        document.setFont("Helvetica", 9)
        words = ("data model signal layer method result sample error value system order "
                 "paper column reading figure measure network table study analysis").split()
        for column, x in enumerate((50, 310)):
            for line in range(40):
                text = " ".join(words[(line * 3 + column + k) % len(words)] for k in range(7))
                document.drawString(x, height - 80 - line * 14, text)
        return []

    def diagram_beside_ruled(document):
        first = _ruled(document, 60, 80, (150, 120, 120),
                       [["Step", "Owner", "Due"], ["Draft", "Kim", "Mon"],
                        ["Review", "Lee", "Wed"]])
        document.setFont("Helvetica", 9)
        for r in range(4):
            for x in (80, 260, 420):
                y = height - 260 - r * 40
                document.rect(x - 10, y - 8, 90, 24)
                document.drawString(x, y, f"Node {r}{x // 100}")
        return [first]

    def staggered_beside_ruled(document):
        first = _ruled(document, 60, 80, (150, 120, 120),
                       [["Key", "Value", "Unit"], ["width", "210", "mm"],
                        ["height", "297", "mm"]])
        document.setFont("Helvetica", 9)
        for r in range(9):
            for x in (80, 260, 420):
                document.drawString(x + 50 * (r % 3), height - 260 - r * 22, f"L{r}{x // 100}")
        return [first]

    for name, draw in (("ruled grid", ruled_grid), ("merged cells", merged),
                       ("two-level header", two_level_header), ("borderless", borderless_only),
                       ("ruled + borderless", ruled_and_borderless), ("two-column prose", prose),
                       ("diagram beside ruled", diagram_beside_ruled),
                       ("staggered labels beside ruled", staggered_beside_ruled)):
        page(name, draw)
    return [(name, data, [_with_box(data, table) for table in truth])
            for name, data, truth in cases]


def _with_box(data: bytes, table: dict) -> dict:
    """Borderless answers get their box from the words' glyph boxes on the page."""
    if "bbox" in table:
        return table
    texts = {cell["text"] for cell in table["cells"] if cell["text"]}
    with sailing_pdf.open(data) as document:
        boxes = [w[:4] for w in document[0].get_text("words") if w[4] in texts]
    return {"bbox": [min(b[0] for b in boxes), min(b[1] for b in boxes),
                     max(b[2] for b in boxes), max(b[3] for b in boxes)],
            "cells": table["cells"]}


# ---------------------------------------------------------------- labelled documents

def labelled(folder: Path):
    """``(family, split, document, page, answer tables)`` for every labelled page."""
    for answers in sorted(folder.glob("*.tables.json")):
        pdf = answers.with_name(answers.name[:-len(".tables.json")] + ".pdf")
        data = json.loads(answers.read_text(encoding="utf-8"))
        for page, tables in sorted(data["pages"].items(), key=lambda item: int(item[0])):
            yield data.get("family", "unlabelled"), data.get("split", "unsplit"), pdf, int(page), tables


def write_answers(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, data, truth in synthetic():
        stem = re.sub(r"\W+", "_", name).strip("_")
        (folder / f"{stem}.pdf").write_bytes(data)
        (folder / f"{stem}.tables.json").write_text(json.dumps(
            {"family": "synthetic", "split": "test", "source": "benchmarks/tables.py",
             "pages": {"1": truth}}, indent=1), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--labels", type=Path, help="folder of name.pdf + name.tables.json")
    parser.add_argument("--write-answers", type=Path, help="save the synthetic set there")
    args = parser.parse_args()
    if args.write_answers:
        write_answers(args.write_answers)
        return
    groups: dict[tuple, Counter] = defaultdict(Counter)
    if args.labels:
        for family, split, pdf, page, truth in labelled(args.labels):
            groups[(family, split)] += score_page(truth, found_tables(pdf, page))
    else:
        for name, data, truth in synthetic():
            groups[(name, "synthetic")] += score_page(truth, found_tables(data, 1))
        groups[("all", "synthetic")] = sum(groups.values(), Counter())
    columns = ("tables", "found", "precision", "recall", "structure", "cells")
    print(f"{'set':32}{'split':>10}" + "".join(f"{name:>11}" for name in columns))
    for (family, split), counts in groups.items():
        row = summary(counts)
        print(f"{family:32}{split:>10}"
              + "".join(f"{'-' if row[name] is None else row[name]:>11}" for name in columns))


if __name__ == "__main__":
    main()
