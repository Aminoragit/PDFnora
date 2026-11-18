# SPDX-License-Identifier: Apache-2.0
"""Table-aware extraction and optional, exclusively created local assets."""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import pickle
import re
import subprocess
import sys
import threading
import time
import tempfile
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass, fields, is_dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Iterable, Iterator, Sequence

from ._engine import ENGINE_VERSION, PdfiumError
from ._engine import pdfium_raw as raw

from ._lock import serialized
from .paper_columnfix import (
    DEFAULT_PAGE_BOX, LAYOUT_VERSION, Box, PdfSource, Settings, _analyze, _characters, _get_lines,
    _ObjectTraversalLimit, _reads_left_to_right, _split_upright, _text_rows, apply_rect, page_objects, page_size,
    visible_matrix,
)
from . import tables as _tables
from .tables import (
    TooComplex, cell_rows, cell_spans, cells_bbox, find_cell_groups, ruling_edges, text_edges,
)

if TYPE_CHECKING:
    from .document import Document

MAX_JSON_BYTES = Settings.max_json_bytes
# zlib level 3 encodes about 3.5x faster than Pillow's default 6 for ~1% larger pages.
PNG_COMPRESS_LEVEL = 3
_ASSET_NAME = re.compile(r"page-\d{4,}\.png|image-[0-9a-f]{64}\.(?:png|jpg)")
# A first short block above this line is the page title (150 px at the default 96 DPI).
TITLE_MAX_TOP_POINTS = 112.5
# Tables and images are placed among the paragraphs by their pixel boxes at this DPI,
# whatever the DPI asked for, so the order of blocks never depends on ``dpi``.
ORDER_DPI = 96


@dataclass(frozen=True)
class PixelBox:
    x: int
    y: int
    w: int
    h: int


@dataclass(frozen=True)
class TableCell:
    """One cell of a table: the grid position it starts at and the rows and columns it spans.

    A grid position inside another cell's span is covered by that merged cell; an
    empty cell is a cell with text ""; a position no cell covers (outside an
    L-shaped table, say) has no TableCell at all.
    """
    row: int
    column: int
    row_span: int
    column_span: int
    text: str
    bbox: Box


@dataclass(frozen=True)
class Table:
    bbox: Box
    rows: tuple[tuple[str, ...], ...]
    content: str
    markdown: str
    # The cells in row-major order; ``rows`` shows a merged cell's text at its first
    # position and "" at the positions it covers.
    cells: tuple[TableCell, ...] = ()


@dataclass(frozen=True)
class Block:
    type: str
    bbox: PixelBox
    content: str
    markdown: str
    image_path: str | None = None
    rows: tuple[tuple[str, ...], ...] | None = None
    # The same area in visible-page top-left points, independent of DPI.
    rect: Box | None = None
    cells: tuple[TableCell, ...] | None = None  # table blocks, as Table.cells
    reading_order: int | None = None
    reading_zone_path: str | None = None
    source: str = "native"


@dataclass(frozen=True)
class Diagnostics:
    kind: str
    confidence: float
    split_x: float | None
    warnings: tuple[str, ...]
    reading_order_strategy: str = "paper-columnfix"


@dataclass(frozen=True)
class PageResult:
    number: int
    width: float
    height: float
    width_px: int
    height_px: int
    rotation: int
    title: str
    blocks: tuple[Block, ...]
    diagnostics: Diagnostics
    image_path: str | None = None

    @property
    def text(self) -> str:
        return "\n\n".join(b.content for b in self.blocks if b.type != "image" and b.content)

    @property
    def markdown(self) -> str:
        return "\n\n".join(b.markdown for b in self.blocks if b.markdown)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class DocumentResult:
    dpi: int
    pages: tuple[PageResult, ...]
    engine_version: str
    schema_version: int = 1
    engine: str = "pdfium"
    layout_version: str = LAYOUT_VERSION

    @property
    def text(self) -> str:
        return "\n\n".join(page.text for page in self.pages if page.text)

    @property
    def markdown(self) -> str:
        return "\n\n".join(page.markdown for page in self.pages if page.markdown)

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self, *, indent: int | None = 2, max_bytes: int = MAX_JSON_BYTES) -> str:
        """The result as JSON; ``output_limit_exceeded`` as soon as it passes ``max_bytes``
        UTF-8 bytes. ``extract(output_dir)`` streams document.json instead of building it."""
        return "".join(_json_pieces(self, indent, max_bytes))


def _json_pieces(value, indent: int | str | None, max_bytes: int) -> Iterator[str]:
    """``json.dumps(asdict(value), ensure_ascii=False, indent=indent)`` one field, and one
    item of a list of results (a page), at a time; raises ``output_limit_exceeded`` as soon
    as the UTF-8 size passes ``max_bytes``, before the rest is built.

    Each piece is encoded by ``json.dumps`` and indented to its depth afterwards: encoded
    JSON holds no raw line breaks inside strings, so adding indentation after each line
    break gives exactly the text the whole document would have.
    """
    unit = " " * indent if isinstance(indent, int) else indent
    newline, separator = ("", ", ") if indent is None else ("\n", ",")
    size = 0

    def piece(text: str) -> str:
        nonlocal size
        size += len(text) if text.isascii() else len(text.encode("utf-8"))
        if size > max_bytes:
            raise ValueError("output_limit_exceeded")
        return text

    def encoded(item, depth: int) -> str:
        text = json.dumps(asdict(item) if is_dataclass(item) else item,
                          ensure_ascii=False, indent=indent)
        return text.replace("\n", "\n" + unit * depth) if unit else text

    pad = unit or ""
    for number, field in enumerate(fields(value)):
        item = getattr(value, field.name)
        head = (separator if number else "{") + newline + pad + json.dumps(field.name) + ": "
        if isinstance(item, (tuple, list)) and item and is_dataclass(item[0]):
            yield piece(head + "[")
            for position, element in enumerate(item):
                yield piece((separator if position else "") + newline + pad * 2
                            + encoded(element, 2))
            yield piece(newline + pad + "]")
        else:
            yield piece(head + encoded(item, 1))
    yield piece(newline + "}")


def pixel_size(page_size: tuple[float, float], dpi: int, settings: Settings,
               *, enforce_limit: bool = True) -> tuple[int, int]:
    """Pixel size at ``dpi``; the render budget applies only when a bitmap is made."""
    if isinstance(dpi, bool) or not isinstance(dpi, int) or not 36 <= dpi <= 300:
        raise ValueError("invalid_dpi")
    if not all(math.isfinite(value) and value > 0 for value in page_size):
        raise ValueError("invalid_page_size")
    width, height = (math.ceil(value * dpi / 72.0) for value in page_size)
    if enforce_limit and width * height > settings.max_page_pixels:
        raise ValueError("page_pixel_limit_exceeded")
    return width, height


def bbox_pixels(box: Box, dpi: int, size: tuple[int, int]) -> PixelBox:
    scale = dpi / 72.0
    left, top, right, bottom = (round(value * scale) for value in
                               (box.x0, box.y0, box.x1, box.y1))
    width, height = size
    left, top = min(width - 1, max(0, left)), min(height - 1, max(0, top))
    right, bottom = min(width, max(left + 1, right)), min(height, max(top + 1, bottom))
    return PixelBox(left, top, right - left, bottom - top)


def _merged_table_strings(rows, spans):
    """Render actual merged cells; keep genuine empty cells and uncovered holes.

    Ambiguous overlapping ownership keeps the rectangular representation.
    Coverage needs one column-sized array, not a second dense grid.
    """
    from html import escape
    height, width = len(rows), len(rows[0])
    if not any(rs > 1 or cs > 1 for _r, _c, rs, cs in spans):
        return None
    anchors = {}
    checks = 0
    for r, c, rs, cs in spans:
        if (rs < 1 or cs < 1 or r < 0 or c < 0 or r + rs > height or c + cs > width
                or (r, c) in anchors):
            return None
        checks += len(anchors)
        if checks > 200000:
            return None
        enclosing = [(rr, cc, rrspan, ccspan) for (rr, cc), (rrspan, ccspan) in anchors.items()
                     if rr <= r and cc <= c and r + rs <= rr + rrspan and c + cs <= cc + ccspan]
        if enclosing:
            if rows[r][c]:
                return None
            continue  # An already covered empty rectangle has no unique slot.
        anchors[r, c] = rs, cs
    covered, seen, plain, markup = [0] * width, 0, [], ['<table>']
    for r, row in enumerate(rows):
        entries, elements, c = [], [], 0
        while c < width:
            if covered[c] > r:
                if (r, c) in anchors or row[c]:
                    return None
                c += 1
                continue
            rs, cs = anchors.get((r, c), (1, 1))
            if any(covered[k] > r or k != c and ((r, k) in anchors or row[k]) for k in range(c, c + cs)):
                return None
            if (r, c) in anchors:
                seen += 1
            for k in range(c, c + cs):
                covered[k] = r + rs
            attributes = (f' rowspan="{rs}"' if rs > 1 else '') + (f' colspan="{cs}"' if cs > 1 else '')
            entries.append(row[c])
            elements.append(f'<td{attributes}>{escape(row[c])}</td>')
            c += cs
        plain.append(' | '.join(entries))
        markup.append('<tr>' + ''.join(elements) + '</tr>')
    if seen != len(anchors):
        return None
    markup.append('</table>')
    return '\n'.join(plain), '\n'.join(markup)


def _table_strings(rows: list, *, spans=()) -> tuple[tuple[tuple[str, ...], ...], str, str]:
    cells = [[str(cell if cell is not None else "").replace("\n", " ").strip()
              for cell in row] for row in rows]
    width = max((len(row) for row in cells), default=0)
    if not width:
        return (), "", ""
    cells = [row + [""] * (width - len(row)) for row in cells]
    merged = _merged_table_strings(cells, spans) if spans else None
    if merged is not None:
        return tuple(tuple(row) for row in cells), *merged
    plain = "\n".join(" | ".join(row) for row in cells)
    escaped = [[cell.replace("\\", "\\\\").replace("|", "\\|") for cell in row] for row in cells]
    lines = ["| " + " | ".join(escaped[0]) + " |", "| " + " | ".join(["---"] * width) + " |"]
    lines.extend("| " + " | ".join(row) + " |" for row in escaped[1:])
    return tuple(tuple(row) for row in cells), plain, "\n".join(lines)


def _short_cell(text: str) -> bool:
    text = text.strip()
    return (len(text) <= 60 and len(text.split()) <= 4
            and not (len(text) >= 14 and text.endswith((".", "!", "?", "。", "！", "？"))))


def _aligned_rows(lines: Sequence, width: float) -> int:
    """Rows of three or more short, narrow lines: the evidence for a borderless table."""
    rows: list[list] = []
    for line in lines:
        if not (_short_cell(line.text) and line.bbox.width <= width * 0.35):
            continue
        if rows and abs(rows[-1][0].y - line.y) <= 4:
            rows[-1].append(line)
        else:
            rows.append([line])
    return sum(len(row) >= 3 for row in rows)


def _borderless_regions(lines: Sequence, ruled: Sequence[tuple[float, float]]) -> list[list]:
    """Where borderless tables may be: the page, or the bands above, between and below
    the ``(top, bottom)`` extents of its ruled cell groups.

    Lines level with ruled cells are left out, so a borderless table never reaches
    into a ruled one, nor into boxes that were not taken as tables: diagrams and
    flow charts, whose aligned labels look like a borderless grid.
    """
    if not ruled:
        return [list(lines)]
    spans: list[list[float]] = []
    for y0, y1 in sorted(ruled):
        if spans and y0 <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], y1)
        else:
            spans.append([y0, y1])
    edges = [-math.inf, *(y for span in spans for y in span), math.inf]
    regions: list[list] = [[] for _ in range(len(spans) + 1)]
    for line in lines:
        for k, region in enumerate(regions):
            if edges[2 * k] <= line.bbox.y0 and line.bbox.y1 <= edges[2 * k + 1]:
                region.append(line)
                break
    return regions


# Share of a borderless grid's cells that must hold text beside ruled cells. On the
# documents measured, borderless tables filled 53% of their grids or more, while words
# that merely line up (prose set in short runs, labels of a figure) filled 21-29%.
MIN_BORDERLESS_FILL = 0.4


def _not_a_grid(vertical: Sequence) -> Callable[[Box, tuple], bool]:
    """Whether a borderless candidate is a drawing or loose words rather than a table:
    a vertical rule runs through it (boxes of a diagram), or most of its grid is empty."""
    inside = _tables.SNAP

    def rejected(box: Box, rows: tuple) -> bool:
        cells = [cell for row in rows for cell in row]
        return (sum(bool(cell) for cell in cells) < MIN_BORDERLESS_FILL * len(cells)
                or any(box.x0 + inside < x < box.x1 - inside
                       and min(bottom, box.y1) - max(top, box.y0) >= _tables.MIN_EDGE
                       for x, top, bottom in vertical))
    return rejected


def _table_body_cells(cells, glyphs, budget):
    """A large decorative title band above a fine grid is page text, not row zero."""
    from .paper_columnfix import median
    if len(cells) < 10:
        return cells
    top = min(cell[1] for cell in cells)
    first = [cell for cell in cells if abs(cell[1] - top) < .01]
    if len(first) != 1:
        return cells
    title = first[0]
    body = [cell for cell in cells if cell is not title]
    heights = [cell[3] - cell[1] for cell in body]
    if (len({cell[1] for cell in body}) < 3 or len({cell[0] for cell in body}) < 2
            or title[3] - title[1] < 2.5 * median(heights)
            or title[0] > min(cell[0] for cell in body) + 1
            or title[2] < max(cell[2] for cell in body) - 1):
        return cells
    budget[0] -= len(glyphs)
    if budget[0] < 0:
        raise TooComplex
    heading_sizes, body_sizes = [], []
    bottom = max(cell[3] for cell in body)
    for glyph in glyphs:
        if not title[0] <= (glyph.x0 + glyph.x1) / 2 <= title[2]:
            continue
        if title[1] <= glyph.cy < title[3]:
            heading_sizes.append(glyph.y1 - glyph.y0)
        elif title[3] <= glyph.cy < bottom:
            body_sizes.append(glyph.y1 - glyph.y0)
    if (len(heading_sizes) >= 5 and len(body_sizes) >= 20
            and median(heading_sizes) >= 1.8 * median(body_sizes)):
        return body
    return cells


def _accept(groups: Sequence, borderless: bool, prepared, taken: set[int], budget: list[int],
            size: tuple[float, float], warnings: list[str],
            rejected: Callable[[Box, tuple], bool] | None = None, *, native_rejected=None) -> list[Table]:
    """The groups that are tables; their glyphs join ``taken``. Raises TooComplex.

    A group for whose box and rows ``rejected`` returns True is not a table.
    """
    glyphs, raw = prepared
    width, height = size
    result: list[Table] = []
    for cells in groups:
        if not borderless:
            cells = _table_body_cells(cells, glyphs, budget)
        owners = {} if native_rejected is not None else None
        extracted, used = cell_rows(cells, glyphs, raw, taken, budget, owners=owners)
        if borderless:
            filled = [row for row in extracted if any((cell or "").strip() for cell in row)]
            # Long or sentence-like cells mean multi-column prose, not a table.
            if not (len(filled) >= 3 and min(len(row) for row in filled) >= 3
                    and all(_short_cell(cell or "") for row in filled for cell in row)):
                continue
        populated = [row for row in extracted if sum(bool((cell or "").strip()) for cell in row) >= 2]
        # A decorative slide frame or one-cell paragraph box is not a table.
        if len(populated) < 2:
            continue
        if native_rejected is not None and native_rejected(owners):
            continue
        spans = cell_spans(cells)
        rows, plain, markdown = _table_strings(extracted, spans=spans)
        if not plain.strip():
            continue
        box = Box(*cells_bbox(cells))
        if box.x1 <= 0 or box.y1 <= 0 or box.x0 >= width or box.y0 >= height:
            continue
        if rejected is not None and rejected(box, rows):
            continue
        # Do not expose cells outside CropBox or remove visible text for a partial table.
        if box.x0 < -1 or box.y0 < -1 or box.x1 > width + 1 or box.y1 > height + 1:
            warnings.append("partially_clipped_table_not_extracted")
            continue
        table_cells = tuple(sorted(
            (TableCell(row, column, row_span, column_span, rows[row][column], Box(*cell))
             for cell, (row, column, row_span, column_span) in zip(cells, spans)),
            key=lambda cell: (cell.row, cell.column)))
        result.append(Table(box, rows, plain, markdown, table_cells))
        taken |= used
    return result


def find_tables(page, prepared, lines, *, size=None, transform=None, rule_memo=None) -> tuple[list[Table], list[str], set[int]]:
    """Ruled tables from vector rules, and borderless ones from aligned short cells in
    the bands that ruled cells leave free.

    Also returns the char indices of the glyphs placed in table cells. Each glyph
    lands in at most one cell of one accepted table, and exactly those glyphs leave
    the running text, so nothing is lost between a table's frame and its grid.
    Rules over a work limit (see tables.MAX_TABLE_STEPS) give a warning instead of
    ruled tables; cells over it give no tables of that kind, so the text stays running text.
    """
    size = page_size(page) if size is None else size
    horizontal, vertical, too_complex = (ruling_edges(page) if transform is None
                                         else ruling_edges(page, transform=transform))
    if rule_memo is not None and transform is None and not too_complex:
        from ._native_math_structure import MAX_RULES
        if len(horizontal) <= MAX_RULES:
            # Keep complete source-coordinate rules before table-only filtering.
            # No page/native handles or vertical path lists enter the math cache.
            rule_memo['native_math_structure_rules'] = tuple(horizontal)
    background_edges_ignored = False
    if not too_complex and prepared is not None:
        from ._table_backgrounds import filter_edges
        from .paper_columnfix import multiply, visible_matrix
        visible = visible_matrix(page)
        if transform is not None:
            visible = multiply(visible, transform)
        original_counts = len(horizontal), len(vertical)
        horizontal, vertical = filter_edges(page, prepared[0], horizontal, vertical, visible, size)
        background_edges_ignored = original_counts != (len(horizontal), len(vertical))
    try:
        from ._native_table_sides import support
        groups = [] if too_complex else find_cell_groups(horizontal, vertical, side_support=support(prepared))
    except TooComplex:
        groups, too_complex = [], True
    warnings = ["vector_graphics_too_complex_for_tables"] if too_complex else []
    if background_edges_ignored:
        warnings.append('table_background_edges_ignored')
    taken: set[int] = set()
    budget = [_tables.MAX_TABLE_STEPS]  # glyph assignment steps shared by the page's tables
    try:
        from ._native_grid_words import rejector
        native_rejected = rejector(prepared, lines, vertical, warnings, horizontal=horizontal) if groups else None
        ruled = _accept(groups, False, prepared, taken, budget, size, warnings, native_rejected=native_rejected)
        if not too_complex:
            from ._horizontal_tables import cell_groups
            inferred = cell_groups(_tables.merge_edges(horizontal), *prepared, taken, size, budget)
            ruled += _accept(inferred, False, prepared, taken, budget, size, warnings, native_rejected=native_rejected)
            groups = [*groups, *inferred]
            from ._vertical_rule_tables import cell_groups as vertical_groups
            paired = vertical_groups(_tables.merge_edges(vertical), *prepared, taken, size, budget)
            paired_rejected = (native_rejected or rejector(prepared, lines, vertical, warnings,
                                                          horizontal=horizontal)) if paired else None
            paired_tables = _accept(paired, False, prepared, taken, budget, size, warnings,
                                    native_rejected=paired_rejected)
            if paired_tables:
                warnings.append('native_vertical_rule_table')
            ruled += paired_tables
            groups = [*groups, *paired]
    except TooComplex:  # Tables are all or nothing, so no glyph is placed twice or lost.
        warnings.append("vector_graphics_too_complex_for_tables")
        return [], list(dict.fromkeys(warnings)), set()
    borderless: list[Table] = []
    in_ruled = set(taken)
    try:
        extents = [cells_bbox(cells)[1::2] for cells in groups]
        for region in _borderless_regions(lines, extents):
            if _aligned_rows(region, size[0]) >= 3:
                words = [word for line in region for word in line.words]
                # Beside ruled cells, a borderless table needs more evidence: pages with
                # rules also hold diagrams and prose whose aligned words look like a grid.
                borderless += _accept(find_cell_groups(*text_edges(words)), True, prepared,
                                      taken, budget, size, warnings,
                                      _not_a_grid(vertical) if groups else None)
    except TooComplex:  # The ruled tables stand; borderless ones are all or nothing.
        warnings.append("text_too_complex_for_tables")
        borderless, taken = [], in_ruled
    result = ruled + borderless
    if ruled and borderless:
        result.sort(key=lambda table: (table.bbox.y0, table.bbox.x0))
    return result, list(dict.fromkeys(warnings)), taken


def detect_tables(page, prepared, lines, *, size=None, transform=None, rule_memo=None) -> tuple[list[Table], list[str], set[int]]:
    """Table detection never fails text extraction; problems become page warnings.

    ``prepared`` is None when the page's text does not read left to right.
    """
    if prepared is None:
        return [], ["rotated_tables_not_extracted" if page.get_rotation()
                    else "text_direction_tables_not_extracted"], set()
    try:
        if transform is None and rule_memo is None:
            return find_tables(page, prepared, lines)
        return find_tables(page, prepared, lines, size=size, transform=transform, rule_memo=rule_memo)
    except MemoryError:
        raise
    except Exception:
        return [], ["table_detection_failed"], set()


def _detached_image(bitmap):
    """A PIL image of ``bitmap`` that owns its pixels, so the bitmap can be closed.

    PIL shares PDFium's buffer only when the pixel layouts match; when it has to reorder
    channels (BGRA to RGBA), ``to_pil()`` already decoded into new memory.
    """
    view = bitmap.to_pil()
    if view.mode != bitmap.mode:
        return view
    try:
        return view.copy()
    finally:
        view.close()


def render_page(page, dpi: int, settings: Settings):
    pixel_size(page.get_size(), dpi, settings)
    bitmap = page.render(scale=dpi / 72.0)
    try:
        if bitmap.width * bitmap.height > settings.max_page_pixels:
            raise ValueError("page_pixel_limit_exceeded")
        return _detached_image(bitmap)
    finally:
        bitmap.warn_on_close = False
        bitmap.close()


class _Assets:
    """Exclusively created output files, encoded and written on background threads.

    PNG encoding and file I/O release the GIL and never touch PDFium, so they
    overlap with PDFium work on the calling thread. Names come from content
    hashes, so they are known before encoding finishes.
    """

    MAX_IN_FLIGHT = 8
    MAX_IN_FLIGHT_BYTES = 64 * 1024 * 1024

    def __init__(self, directory: Path, settings: Settings, *, shared: bool = False,
                 budget=None):
        self.directory = directory
        self.settings = settings
        # Worker processes share one directory; equal content hashes mean equal files.
        self.shared = shared
        self._budget = budget
        self.created: list[Path] = []
        self.saved: set[str] = set()
        self.pixels = 0
        self.images = 0
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="sailing-pdf-assets")
        self._pending: list = []
        self._pending_bytes = 0

    def reserve_pixels(self, count: int) -> None:
        if type(count) is not int or count < 0:
            raise ValueError("invalid_asset_reservation")
        if self.pixels + count > self.settings.max_total_pixels:
            raise ValueError("total_pixel_limit_exceeded")
        if self._budget is not None:
            self._budget.reserve("pixels", count)
        self.pixels += count

    def release_pixels(self, count: int) -> None:
        if type(count) is not int or not 0 <= count <= self.pixels:
            raise ValueError("invalid_asset_reservation")
        if self._budget is not None:
            self._budget.reserve("pixels", -count)
        self.pixels -= count

    def reserve_image(self) -> None:
        if self.images + 1 > self.settings.max_images:
            raise ValueError("image_limit_exceeded")
        if self._budget is not None:
            self._budget.reserve("images", 1)
        self.images += 1

    def write(self, name: str, data: bytes) -> None:
        target = self.directory / name
        try:
            stream = target.open("xb")
        except FileExistsError:
            if self.shared and name.startswith("image-"):
                return  # Another worker of this call wrote the same content.
            raise
        with stream:
            # Recorded only once created, so cleanup never removes someone else's file.
            with self._lock:
                self.created.append(target)
            stream.write(data)

    def write_text(self, name: str, pieces: Iterable[str]) -> None:
        """Write text pieces as UTF-8 to the new file ``name`` as they come.

        A failure part-way (an output limit, say) leaves a recorded file that
        cleanup removes.
        """
        target = self.directory / name
        with target.open("xb") as stream:
            with self._lock:
                self.created.append(target)
            for piece in pieces:
                stream.write(piece.encode("utf-8"))

    def _wait_for_slot(self, weight: int) -> None:
        while self._pending and (len(self._pending) >= self.MAX_IN_FLIGHT
                                or self._pending_bytes + weight > self.MAX_IN_FLIGHT_BYTES):
            future, held = self._pending.pop(0)
            self._pending_bytes -= held
            future.result()

    def _submit(self, function, *args, weight: int = 0) -> None:
        self._wait_for_slot(weight)
        self._pending.append((self._pool.submit(function, *args), weight))
        self._pending_bytes += weight

    def _encode_png(self, image, name: str) -> None:
        try:
            with io.BytesIO() as buffer:
                image.save(buffer, format="PNG", compress_level=PNG_COMPRESS_LEVEL)
                data = buffer.getvalue()
        finally:
            image.close()
        self.write(name, data)

    def png(self, image, name: str) -> str:
        """Queue ``image`` (ownership passes here) as the PNG ``name``; returns the name."""
        if name in self.saved:
            image.close()
            return name
        self.saved.add(name)
        try:
            self._submit(self._encode_png, image, name,
                         weight=image.width * image.height * max(4, len(image.getbands())))
        except BaseException:
            image.close()
            raise
        return name

    def bitmap_png(self, bitmap, *, transpose=None, affine=None) -> str:
        """Queue a PDFium bitmap as a PNG named after its pixels; returns the file name.

        The name is hashed from PDFium's buffer, so an image repeated on many pages (a
        logo) is recognised before any copy or conversion is made.
        """
        digest = hashlib.sha256(f"{bitmap.mode}{bitmap.width}x{bitmap.height}".encode())
        if transpose is not None:
            digest.update(f":transpose={int(transpose)}:".encode())
        if affine is not None:
            digest.update(f":affine={affine!r}:".encode())
        pixels = memoryview(bitmap.buffer)
        row = bitmap.width * bitmap.n_channels
        if bitmap.stride == row:
            digest.update(pixels)
        else:  # Padding at the end of each line is not image data.
            for start in range(0, bitmap.stride * bitmap.height, bitmap.stride):
                digest.update(pixels[start:start + row])
        name = f"image-{digest.hexdigest()}.png"
        if name not in self.saved:
            self.saved.add(name)
            target_pixels = math.prod(affine[0]) if affine is not None else bitmap.width * bitmap.height
            weight = target_pixels * max(4, bitmap.n_channels)
            self._wait_for_slot(weight)  # Drain before copying a large native bitmap.
            if affine is not None:
                from PIL import Image
                view = bitmap.to_pil()
                try:
                    if view.mode != "RGBA":
                        converted = view.convert("RGBA")
                        view.close()
                        view = converted
                    image = view.transform(affine[0], Image.Transform.AFFINE, affine[1],
                                           Image.Resampling.BICUBIC, fillcolor=(0, 0, 0, 0))
                finally:
                    view.close()
            elif transpose is None:
                image = _detached_image(bitmap)
            else:
                view = bitmap.to_pil()
                try:
                    image = view.transpose(transpose)
                finally:
                    view.close()
            try:
                self._submit(self._encode_png, image, name, weight=weight)
            except BaseException:
                image.close()
                raise
        return name

    def original(self, data: bytes, extension: str) -> str:
        """Queue already-encoded image data (an embedded JPEG) unchanged."""
        name = f"image-{hashlib.sha256(data).hexdigest()}.{extension}"
        if name not in self.saved:
            self.saved.add(name)
            self._submit(self.write, name, data, weight=len(data))
        return name

    def finish(self, *, raise_errors: bool = True) -> None:
        """Wait for queued files; the first failure is raised unless cleaning up."""
        try:
            for future, _weight in self._pending:
                error = future.exception()
                if error is not None and raise_errors:
                    raise error
        finally:
            self._pending.clear()
            self._pending_bytes = 0
            self._pool.shutdown(wait=True)
            if self._budget is not None:
                self._budget.close()


def _embedded_jpeg(image_object, rendered=None) -> bytes | None:
    """The original JPEG stream of a DCT-encoded image, kept without re-encoding."""
    try:
        if image_object.get_filters(skip_simple=True) != ["DCTDecode"]:
            return None
        if rendered is not None:
            # A standalone CMYK/ICC/Lab JPEG can be interpreted differently
            # from its PDF color space. Keep PDFium's already-rendered colors.
            if image_object.get_metadata().colorspace not in (
                    raw.FPDF_COLORSPACE_DEVICERGB, raw.FPDF_COLORSPACE_DEVICEGRAY):
                return None
            a, b, c, d, e, f = image_object.get_matrix().get()
            if (not all(math.isfinite(v) for v in (a, b, c, d, e, f))
                    or a <= 0 or d <= 0 or b != 0 or c != 0
                    or not _bitmap_is_opaque(rendered)):
                return None
        data = bytes(image_object.get_data(decode_simple=True))
    except Exception:
        return None
    return data if data.startswith(b"\xff\xd8") else None


def _original_size_matrix(image_object, width: int, height: int):
    """Exact pixel extent for an upright image whose aspect ratio is unchanged.

    Subtracting float page bounds can turn 298 pixels into 298.0001; PDFium
    rounds that up and resamples the image. Its renderer cancels translation
    and maps clipping from the original image matrix, so use integer extents
    at the origin. Keep stretched, mirrored, rotated and skewed images on the
    existing rendering path. The tolerance covers float32 matrix rounding.
    """
    # Every integer up to 2**24 is exact in PDFium's float32 matrix. Larger
    # extents stay on the existing path rather than promising exact pixels.
    if not (0 < width <= 2**24 and 0 < height <= 2**24):
        return None
    original = image_object.get_matrix()
    a, b, c, d, e, f = original.get()
    if (not all(math.isfinite(v) for v in (a, b, c, d, e, f))
            or a <= 0 or d <= 0 or b != 0 or c != 0
            or not math.isclose(a * height, d * width, rel_tol=2e-7, abs_tol=0)):
        return None
    return original, type(original)(width, 0, 0, height, 0, 0)


def _image_bitmap(image_object, original_size):
    if original_size is None:
        return image_object.get_bitmap(render=True)
    original, target = original_size
    bitmap = None
    try:
        try:
            image_object.set_matrix(target)
            bitmap = image_object.get_bitmap(render=True, scale_to_original=False)
        finally:
            try:
                image_object.set_matrix(original)
            except PdfiumError as error:
                # Continuing would render the rest of the page with a changed
                # object matrix. Abort, and release any bitmap already made.
                raise RuntimeError("image_matrix_restore_failed") from error
    except BaseException:
        if bitmap is not None:
            bitmap.warn_on_close = False
            bitmap.close()
        raise
    return bitmap


def _bitmap_is_opaque(bitmap):
    """Inspect rendered alpha, including image SMask ignored by HasTransparency.

    Pillow's extrema loop runs in C. BGRA can be viewed as RGBA without copying:
    the red/blue interpretation does not matter when reading alpha only.
    Close the temporary alpha plane before queuing a PNG or retaining a JPEG.
    """
    if bitmap.mode in ("BGRA", "RGBA"):
        from PIL import Image
        view = Image.frombuffer("RGBA", (bitmap.width, bitmap.height), bitmap.buffer,
                                "raw", "RGBA", bitmap.stride, 1)
    else:
        view = bitmap.to_pil()
    try:
        if "A" not in view.getbands():
            return True
        with view.getchannel("A") as alpha:
            return alpha.getextrema() == (255, 255)
    finally:
        view.close()


def _image_blocks(page, number: int, dpi: int, size: tuple[int, int], assets: _Assets,
                  warnings: list[str]) -> list[Block]:
    """Embedded images as blocks. Unreadable or oversized images get a warning.

    Document-wide image/pixel budgets and a failed native matrix restoration
    abort the call rather than continuing with incomplete or changed state.
    """
    blocks = []
    width, height = page_size(page)
    visible = visible_matrix(page)
    # Logos, headers and imported pages often sit inside Form XObjects, whose
    # bounds PDFium reports in the form's own space.
    objects = iter(page_objects(page, (raw.FPDF_PAGEOBJ_IMAGE,)))
    while True:
        try:
            image_object, form = next(objects)
        except StopIteration:
            break
        except _ObjectTraversalLimit:
            warnings.append("image_object_limit_exceeded")
            break
        except PdfiumError:
            warnings.append("image_extraction_failed")
            break
        bounds = local_bounds = image_object.get_bounds()
        if form is not None:
            bounds = apply_rect(form, bounds)
        box = Box(*apply_rect(visible, bounds))
        if not all(math.isfinite(v) for v in (box.x0, box.y0, box.x1, box.y1)):
            warnings.append("image_extraction_failed")
            continue
        if box.width <= 0 or box.height <= 0:
            continue
        if box.x1 <= 0 or box.y1 <= 0 or box.x0 >= width or box.y0 >= height:
            continue
        from ._image_orientation import affine_plan, orientation
        transpose, incomplete_transform = orientation(form, visible)
        assets.reserve_image()
        try:
            image_width, image_height = image_object.get_px_size()
        except PdfiumError:
            warnings.append("image_extraction_failed")
            continue
        if image_width * image_height > assets.settings.max_image_pixels:
            warnings.append("image_skipped_pixel_limit")
            continue
        # Every format must be rendered before retaining an encoded JPEG:
        # FPDFPageObj_HasTransparency does not inspect image dictionary SMask.
        # Rendering also applies clipping and the object's alpha state.
        left, bottom, right, top = local_bounds
        content_width, content_height = abs(right - left), abs(top - bottom)
        if not all(math.isfinite(v) and v > 0 for v in
                   (content_width, content_height, image_width, image_height)):
            warnings.append("image_extraction_failed")
            continue
        try:
            original_size = _original_size_matrix(image_object, image_width, image_height)
        except PdfiumError:
            warnings.append("image_extraction_failed")
            continue
        if original_size is not None:
            rendered_width, rendered_height = image_width, image_height
        else:
            # pypdfium2 preserves the displayed aspect ratio using one uniform
            # scale. A small but stretched source can produce a huge bitmap.
            px, py = image_width, image_height
            if (px < py) != (content_width < content_height):
                px, py = py, px
            factor = max(px / content_width, py / content_height)
            rendered_width = math.ceil(content_width * factor)
            rendered_height = math.ceil(content_height * factor)
        rendered_pixels = rendered_width * rendered_height
        if rendered_pixels > assets.settings.max_image_pixels:
            warnings.append("image_skipped_pixel_limit")
            continue
        affine = None
        if incomplete_transform:
            try:
                affine = affine_plan(form, visible, rendered_width, rendered_height,
                                     assets.settings.max_image_pixels)
            except ValueError as error:
                warnings.append(str(error))
                continue
        target_pixels = math.prod(affine[0]) if affine is not None else rendered_pixels
        # Reserve from the whole worker group before decoding, not just from
        # this worker's local total after a bitmap has already been allocated.
        assets.reserve_pixels(target_pixels)
        reserved = target_pixels
        try:
            bitmap = _image_bitmap(image_object, original_size)
        except PdfiumError:
            assets.release_pixels(reserved)
            warnings.append("image_extraction_failed")
            continue
        completed_image = False
        try:
            if bitmap.width * bitmap.height > assets.settings.max_image_pixels:
                warnings.append("image_skipped_pixel_limit")
                continue
            if affine is not None:
                try:
                    affine = affine_plan(form, visible, bitmap.width, bitmap.height,
                                         assets.settings.max_image_pixels)
                except ValueError as error:
                    warnings.append(str(error))
                    continue
            actual_pixels = math.prod(affine[0]) if affine is not None else bitmap.width * bitmap.height
            if actual_pixels > reserved:
                assets.reserve_pixels(actual_pixels - reserved)
            elif actual_pixels < reserved:
                assets.release_pixels(reserved - actual_pixels)
            reserved = actual_pixels
            # Keep JPEG bytes only after proving that transparency is absent.
            jpeg = _embedded_jpeg(image_object, bitmap) if transpose is None and affine is None else None
            if jpeg is not None:
                name = assets.original(jpeg, "jpg")
            else:
                name = assets.bitmap_png(bitmap, transpose=transpose, affine=affine)
            completed_image = True
        finally:
            bitmap.warn_on_close = False
            bitmap.close()
            if not completed_image:
                assets.release_pixels(reserved)
        content = f"page-{number}-image"
        blocks.append(Block("image", bbox_pixels(box, dpi, size), content,
                            f"![{content}]({name})", name, rect=box))
    return blocks


def _insert_visuals(blocks: list[Block], visuals: list[Block], columns: bool = True) -> list[Block]:
    # Preserve ColumnFix's left-before-right text order; do not globally y-sort.
    for block in sorted(visuals, key=lambda b: (b.bbox.y, b.bbox.x)):
        def beside(text: Block) -> bool:
            return (text.bbox.x > block.bbox.x + block.bbox.w
                    or text.bbox.x + text.bbox.w < block.bbox.x)
        same_column = [i for i, text in enumerate(blocks) if not beside(text)]
        position = next((i for i in same_column if blocks[i].bbox.y > block.bbox.y),
                        same_column[-1] + 1 if same_column else len(blocks))
        if not columns:
            # On a page read as one column, a block that starts below the visual follows
            # it even when it does not overlap it: a short heading after a centred table.
            # Blocks beside the visual (instructions next to a tall table) keep their place.
            while (position > 0 and beside(blocks[position - 1])
                   and blocks[position - 1].bbox.y >= block.bbox.y + block.bbox.h):
                position -= 1
        blocks.insert(position, block)
    return blocks


def _parallel_table_blocks(blocks: list[Block], width: float) -> list[Block]:
    """Complete each run of tables before entering a neighboring table run."""
    tables = [block for block in blocks if block.type == 'table' and block.rect.width >= width * .24]
    if not 2 <= len(tables) <= 32:
        return blocks
    tables.sort(key=lambda b: b.rect.x0)
    reach = tables[0].rect.x1
    cuts = []
    for table in tables[1:]:
        if table.rect.x0 - reach >= width * .015:
            cuts.append((reach + table.rect.x0) / 2)
        reach = max(reach, table.rect.x1)
    if len(cuts) != 1:
        return blocks
    cut = cuts[0]
    left = [b for b in tables if b.rect.x1 <= cut]
    right = [b for b in tables if b.rect.x0 >= cut]
    if not left or not right:
        return blocks
    top = min(b.rect.y0 for b in tables)
    # The two independent runs must begin side by side.
    if abs(min(b.rect.y0 for b in left) - min(b.rect.y0 for b in right)) > 6:
        return blocks
    positions = [i for i, block in enumerate(blocks) if block in tables]
    first, last = positions[0], positions[-1] + 1
    table_bottom = max(b.rect.y1 for b in tables)
    # Keep a nearby trailing table note in the same run. A spanning footer or
    # section break ends the scope of this local reorder.
    while last < len(blocks):
        box = blocks[last].rect
        if blocks[last].type != 'text' or box.x0 < cut < box.x1 or box.y0 - table_bottom > 12:
            break
        last += 1
    band = blocks[first:last]
    if any(b.rect.x0 < cut < b.rect.x1 or b.rect.y0 < top - 6 or b.type == 'image' for b in band):
        return blocks
    return blocks[:first] + sorted(band, key=lambda b: (b.rect.x0 >= cut, b.rect.y0, b.rect.x0)) + blocks[last:]


def _unreadable_page(document: Document, index: int, dpi: int) -> PageResult:
    """Placeholder for a page PDFium cannot load (a broken page tree, for example)."""
    try:
        width, height = document._pdf.get_page_size(index)
    except PdfiumError:
        width, height = 0.0, 0.0
    if not (math.isfinite(width) and math.isfinite(height) and width > 0 and height > 0):
        width, height = DEFAULT_PAGE_BOX[2], DEFAULT_PAGE_BOX[3]
    width_px, height_px = pixel_size((width, height), dpi, document.settings, enforce_limit=False)
    return PageResult(index + 1, width, height, width_px, height_px, 0, "", (),
                      Diagnostics("unreadable", 0.0, None, ("page_load_failed",)))


def page_glyphs(page, settings: Settings, memo: dict):
    """The page's glyphs and characters, read once per ``memo`` (one per page)."""
    prepared = memo.get("prepared")
    if prepared is None:
        prepared = _characters(page, settings)
        font_info = getattr(prepared, 'font_mapping_info', None)
        if font_info:
            memo['native_font_mapping_work'] = {k: v for k, v in font_info.items() if k != 'warnings'}
            memo['native_font_mapping_warnings'] = font_info['warnings']
        if settings.ocr == 'auto' and settings.ocr_refine:
            from ._native_mapping import repair
            prepared = repair(page, prepared, settings, memo)
        memo["prepared"] = prepared
    if hasattr(page, 'render') and not memo.get('native_visibility_checked'):
        from ._native_visibility import filter_glyphs
        memo['native_visibility_checked'] = True
        visible = filter_glyphs(page, prepared, settings, memo)
        if visible is not prepared:
            memo['prepared'] = prepared = visible
            for key in ('lines', 'lines_prepared', 'native_geometry', 'tables', 'extracted_tables', 'words'):
                memo.pop(key, None)
    return prepared


def upright_lines(prepared, settings: Settings, memo: dict) -> tuple:
    """``(rows, line memo, lines)`` of the page's upright glyphs, built once per ``memo``.

    Layout over the same glyphs starts from these rows and lines instead of
    building them again; with any glyph left out (table text) it builds its own.
    """
    shared = memo.get("lines") if memo.get("lines_prepared") is prepared else None
    if shared is None:
        upright = _split_upright(prepared[0])[0]
        rows = _text_rows(upright) if upright else []
        line_memo: dict = {}
        lines = _get_lines(upright, prepared[1], settings, rows=rows, memo=line_memo)
        shared = memo["lines"] = (rows, line_memo, lines)
        memo["lines_prepared"] = prepared
    return shared


def page_tables(page, settings: Settings, memo: dict) -> tuple[list[Table], list[str], set[int]]:
    """``detect_tables`` on a loaded page, once per ``memo``; do not change the result."""
    detected = memo.get("tables")
    if detected is None:
        from ._form_diagnostics import page_full_xfa, WARNING
        if page_full_xfa(page):
            detected = memo['tables'] = ([], [WARNING], set())
            return detected
        prepared = page_glyphs(page, settings, memo)
        from ._native_geometry import coordinate_scale, geometry_candidate, native_frame, normalized_glyphs
        scale = coordinate_scale(prepared[0])
        upright = _reads_left_to_right(prepared[0])
        frame = native_frame(page, prepared[0], scale=scale) if geometry_candidate(page, prepared[0], scale, upright) else None
        if frame is not None:
            normalized = normalized_glyphs(prepared[0], frame)
            if _reads_left_to_right(normalized):
                memo['native_geometry'] = frame
                lines = _get_lines(normalized, prepared[1], settings)
                found, warnings, used = detect_tables(page, (normalized, prepared[1]), lines,
                                                     size=frame.size, transform=frame.forward)
                found = [replace(table, bbox=frame.to_source(table.bbox), cells=tuple(
                    replace(cell, bbox=frame.to_source(cell.bbox)) for cell in table.cells)) for table in found]
                detected = found, warnings, used
            else:
                detected = detect_tables(page, None, [])
        elif upright:
            detected = detect_tables(page, prepared, upright_lines(prepared, settings, memo)[2], rule_memo=memo)
        else:
            detected = detect_tables(page, None, [])
        memo["tables"] = detected
    return detected


def extract_page(document: Document, index: int, dpi: int = 96,
                 assets: _Assets | None = None, *, render_pages: bool = False,
                 extract_images: bool = False, tables: bool = True,
                 memo: dict | None = None) -> PageResult:
    """One page's result. ``memo`` keeps glyphs, lines and tables for later calls on the
    same page (``Page`` holds one); results do not depend on it."""
    memo = {} if memo is None else memo
    settings = document.settings
    # Without tables, renders or images, PDFium may skip vector paths (patched builds).
    text_only = not tables and (assets is None or not (render_pages or extract_images))
    try:
        page = document._load(index, text_only)
    except ValueError as error:
        if str(error) != "page_load_failed":
            raise
        return _unreadable_page(document, index, dpi)
    try:
        width, height = page_size(page)
        from ._form_diagnostics import full_xfa, layout_result
        dynamic_xfa = full_xfa(document._pdf)
        if dynamic_xfa:
            # OCR can only re-read the same static fallback page. It cannot
            # materialize XFA's template/data/script layout, even in force mode.
            settings = replace(settings, ocr='off')
        rendering = assets is not None and render_pages
        size = pixel_size((width, height), dpi, settings, enforce_limit=False)
        prepared = page_glyphs(page, settings, memo)
        if text_only:
            from ._native_visibility import needs_geometry
            if needs_geometry(page, prepared[0], prepared=prepared):
                page.close()
                page = document._load(index, False)
                prepared = page_glyphs(page, settings, memo)
                text_only = False
        if text_only and settings.ocr != "off":
            from ._ocr import needs_full_page
            if needs_full_page(page, settings, memo, prepared[0]):
                # Reload only raster-bearing pages; text-only pages stay cheap.
                page.close()
                page = document._load(index, False)
                prepared = page_glyphs(page, settings, memo)
                text_only = False
        if tables:
            found, warnings, in_tables = page_tables(page, settings, memo)
            warnings = list(warnings)  # this result's own list: image warnings follow
        else:
            found, warnings, in_tables = [], [], set()
        # Without table text the layout sees the very glyphs the table search lined up.
        layout = _analyze(page, index + 1, settings, prepared=prepared, excluded_glyphs=in_tables,
                          shared=None if in_tables else memo.get("lines"), geometry=memo.get('native_geometry'))
        if text_only:
            from ._native_visibility import needs_geometry
            if needs_geometry(page, prepared[0], layout, prepared=prepared):
                page.close()
                page = document._load(index, False)
                prepared = page_glyphs(page, settings, memo)
                layout = _analyze(page, index + 1, settings, prepared=prepared,
                                  shared=memo.get('lines'), geometry=memo.get('native_geometry'))
                text_only = False
        from ._native_inline_scripts import repair as repair_scripts
        layout = repair_scripts(layout, memo, chars=prepared[1])
        from ._native_math_overlays import repair as repair_overlays
        layout = repair_overlays(layout, memo.get('native_font_mapping_work', {}).get('overlays', ()), memo)
        from ._native_math_structure import repair as repair_math
        layout = repair_math(page, layout, chars=prepared[1], overlays=memo.get('native_font_mapping_work', {}).get('overlays', ()), memo=memo)
        if text_only and 'native_math_geometry_needed' in layout.warnings:
            page.close()
            page = document._load(index, False)
            prepared = page_glyphs(page, settings, memo)
            layout = _analyze(page, index + 1, settings, prepared=prepared,
                              shared=memo.get('lines'), geometry=memo.get('native_geometry'))
            layout = repair_scripts(layout, memo, chars=prepared[1])
            layout = repair_overlays(layout, memo.get('native_font_mapping_work', {}).get('overlays', ()), memo)
            layout = repair_math(page, layout, chars=prepared[1], overlays=memo.get('native_font_mapping_work', {}).get('overlays', ()), memo=memo)
            text_only = False
        if layout.kind == 'native_panels':
            memo['native_panel_lines'] = layout.lines
        native_layout = layout
        if settings.ocr != "off":
            from ._ocr import recover
            layout = recover(page, layout, prepared[0], settings, memo)
        ocr_tables = []
        if tables and "ocr_lines" in memo:
            from ._ocr_tables import extract_tables
            from ._ocr import _compose
            ocr_lines, confidence = memo["ocr_lines"]
            ocr_tables, remainder, table_warnings = extract_tables(
                page, ocr_lines, memo, found, force=settings.ocr == "force")
            found = ocr_tables if settings.ocr == "force" else [*found, *ocr_tables]
            if ocr_tables:
                layout = _compose(page, native_layout, settings, memo, remainder, confidence)
            warnings.extend(table_warnings)
        layout = layout_result(page, layout)
        from ._native_code import preserve, paragraph_markdown
        layout = preserve(layout, memo)
        from ._native_paragraphs import repair as repair_paragraphs
        layout = repair_paragraphs(layout, (width, height), chars=prepared[1], memo=memo)
        form_dividers = ()
        form_notes = form_flows = frozenset()
        if (tables and layout.kind == 'two_column'
                and sum(p.bbox.width > width * .58 for p in layout.paragraphs) >= 3):
            horizontal, _vertical, too_complex = ruling_edges(page)
            dividers = [y for y, left, right in _tables.merge_edges(horizontal)
                        if right - left >= width * .75]
            if not too_complex and len(dividers) >= 3:
                from ._native_forms import has_widgets, paragraphs as form_paragraphs
                revised = (form_paragraphs(layout, prepared[1], settings, width, dividers)
                           if has_widgets(document._pdf, index) else None)
                if revised is not None:
                    revised, form_notes, form_flows = revised
                    form_dividers = tuple(dividers)
                    layout = replace(layout, paragraphs=tuple(revised),
                                     lines=tuple(l for p in revised for l in p.lines))
        if tables:
            memo["extracted_tables"] = found
            memo["extracted_table_warnings"] = tuple(w for w in warnings if w != "ocr_tables_reconstructed")
        memo['text_block_lines'] = {(paragraph.text, paragraph.bbox): paragraph.lines
                                    for paragraph in layout.paragraphs}
        memo['word_source_lines'] = (tuple((layout if form_dividers else native_layout).lines if settings.ocr != 'force' else ())
                                     + tuple(memo.get('ocr_lines', ((), 0))[0]))
        order_size = pixel_size((width, height), ORDER_DPI, settings, enforce_limit=False)
        corrected = memo.get('native_mapping_indices', ())
        def prose_source(paragraph):
            source = memo.get('human_sources', {}).get(id(paragraph), 'native')
            if source == 'native' and corrected and any(
                    glyph.index in corrected for line in paragraph.lines for group in line._groups for glyph in group):
                return 'hybrid'
            return source
        blocks = [Block("text", bbox_pixels(p.bbox, ORDER_DPI, order_size), p.text, paragraph_markdown(p),
                        rect=p.bbox, reading_zone_path=memo.get("human_paths", {}).get(id(p)),
                        source=prose_source(p))
                  for p in layout.paragraphs]
        ocr_ids = {id(t) for t in ocr_tables}
        def table_source(table):
            if id(table) in ocr_ids:
                return 'ocr'
            if any(table.bbox.x0 <= (box.x0 + box.x1) / 2 <= table.bbox.x1
                   and table.bbox.y0 <= box.center_y <= table.bbox.y1
                   for box in memo.get('native_mapping_boxes', ())):
                return 'hybrid'
            return 'native'
        visuals = [Block("table", bbox_pixels(t.bbox, ORDER_DPI, order_size), t.content,
                         t.markdown, rows=t.rows, rect=t.bbox, cells=t.cells,
                         source=table_source(t)) for t in found]
        if assets is not None and extract_images:
            visuals.extend(_image_blocks(page, index + 1, ORDER_DPI, order_size, assets, warnings))
        blocks = _insert_visuals(blocks, visuals, layout.split_x is not None)
        if layout.kind == 'single_column' and len(found) >= 2:
            blocks = _parallel_table_blocks(blocks, width)
        native_frame = memo.get('native_geometry') if 'ocr_lines' not in memo else None
        human_strategy = layout.kind in ("ocr", "hybrid_ocr", "regional") or bool(native_frame and found)
        if form_dividers:
            human_strategy = True
        if (not human_strategy and tables and layout.kind == "two_column"
                and sum(b.type == "text" and b.rect.width > width * .58 for b in blocks) >= 3):
            horizontal, _vertical, too_complex = ruling_edges(page)
            dividers = [y for y, left, right in _tables.merge_edges(horizontal)
                        if right - left >= width * .75]
            if not too_complex and len(dividers) >= 3:
                # Native forms switch between full-width instructions and side
                # input fields. Their visible section rules define the zones.
                memo["human_hints"] = (dividers, (), ())
                human_strategy = True
        if human_strategy:
            from ._human_order import Element, order_elements
            # A full-page scan image is background, not a second body column.
            background = [b for b in blocks if b.type == "image"
                          and b.rect.width * b.rect.height >= width * height * 0.80]
            foreground = [b for b in blocks if b not in background]
            horizontal, vertical, containers = memo.get("human_hints", ((), (), ()))
            frame = memo.get('ocr_frame') or native_frame
            bounds = memo.get('human_block_boxes', {})
            def reading_bounds(block):
                if frame is None:
                    return block.rect
                known = bounds.get((block.content, block.rect))
                if known is not None:
                    return known
                if 'ocr_source_body' in memo:
                    exterior = frame.exterior(block.rect, memo['ocr_source_body'], memo['ocr_reading_body'])
                    if exterior is not None:
                        return exterior
                return frame.to_reading(block.rect)
            reading_size = frame.size if frame else (width, height)
            elements = [Element(i, reading_bounds(b), b.content, b.type)
                        for i, b in enumerate(foreground)]
            if form_dividers:
                from ._native_forms import order as order_form
                ordered = order_form(elements, form_dividers, *reading_size,
                                     margin_boxes=form_notes, flow_boxes=form_flows)
            else:
                ordered = order_elements(elements, *reading_size,
                                         horizontal=horizontal, vertical=vertical, containers=containers,
                                         row_containers=memo.get('human_row_containers', ()))
            blocks = [replace(foreground[key], reading_zone_path=path)
                      for key, path in zip(ordered.keys, ordered.paths)]
            blocks.extend(replace(b, reading_zone_path="root.background") for b in background)
            blocks = [replace(b, reading_order=i + 1) for i, b in enumerate(blocks)]
            warnings.extend(ordered.warnings)
        if dpi != ORDER_DPI:
            blocks = [replace(b, bbox=bbox_pixels(b.rect, dpi, size)) for b in blocks]
        if sum(len(b.content) + len(b.markdown) for b in blocks) > document.settings.max_output_chars:
            raise ValueError("output_limit_exceeded")
        image_path = None
        if rendering:
            # A page too large to render, or with no renderable area, keeps its text.
            try:
                pixels = math.prod(pixel_size(page.get_size(), dpi, document.settings))
                assets.reserve_pixels(pixels)
                try:
                    image = render_page(page, dpi, document.settings)
                except PdfiumError:
                    assets.release_pixels(pixels)
                    raise ValueError("page_render_failed") from None
            except ValueError as error:
                if str(error) not in ("page_pixel_limit_exceeded", "invalid_page_size",
                                      "page_render_failed"):
                    raise
                warnings.append("page_not_rendered")
            else:
                size = image.size
                image_path = assets.png(image, f"page-{index + 1:04d}.png")
        text_blocks = [b for b in blocks if b.type == "text"]
        title = ""
        if (text_blocks and text_blocks[0].rect.y0 < TITLE_MAX_TOP_POINTS
                and len(text_blocks[0].content) < 80):
            title = text_blocks[0].content.split("\n")[0].strip()
        return PageResult(index + 1, width, height, *size, page.get_rotation(), title,
                          tuple(blocks), Diagnostics(layout.kind, layout.confidence, layout.split_x,
                                                     tuple(dict.fromkeys((*layout.warnings, *warnings,
                                                                          *memo.get('native_mapping_warnings', ()),
                                                     *(['ocr_runtime_fallback'] if memo.get('ocr_runtime_fallback') else ()),
                                                     *memo.get('native_visibility_warnings', ()),
                                                     *memo.get('native_font_mapping_warnings', ())))),
                                                     "thr-hierarchical-1" if human_strategy else
                                                     "paper-columnfix"), image_path)
    finally:
        page.close()


_WORKER_ERRORS = {cls.__name__: cls for cls in (MemoryError, KeyboardInterrupt, ValueError,
                                                 TypeError, OSError, RuntimeError)}


def _worker_result(output: bytes, settings=None, *, dpi=96, expected_pages=None):
    """``("ok", value)``, or ``("error", exception)`` rebuilt from the worker's plain report."""
    from ._isolated import _CODE, _decode_result
    from ._result_validation import load_message

    settings = settings or Settings()
    try:
        message = load_message(output)
        if type(message) is not dict:
            raise ValueError("worker_result_invalid")
        status = message["status"]
        if status == "ok":
            if set(message) != {"status", "result", "created", "pixels", "images"}:
                raise ValueError("worker_result_invalid")
            created, pixels, images = (message[k] for k in ("created", "pixels", "images"))
            if (type(created) is not list or any(type(name) is not str or not _ASSET_NAME.fullmatch(name) for name in created)
                    or len(set(created)) != len(created)
                    or type(pixels) is not int or pixels < 0
                    or type(images) is not int or images < 0):
                raise ValueError("worker_result_invalid")
            if pixels > settings.max_total_pixels:
                raise ValueError("total_pixel_limit_exceeded")
            if images > settings.max_images:
                raise ValueError("image_limit_exceeded")
            result = _decode_result(message["result"], settings, expected_dpi=dpi, expected_pages=expected_pages)
            for _piece in _json_pieces(result, None, settings.max_json_bytes):
                pass
            return status, (list(result.pages), created, pixels, images)
        if status != "error" or set(message) != {"status", "kind", "code"}:
            raise ValueError("worker_result_invalid")
        kind, code = message["kind"], message["code"]
        if type(kind) is not str or type(code) is not str or not _CODE.fullmatch(code):
            raise ValueError("worker_result_invalid")
        return status, _WORKER_ERRORS.get(kind, RuntimeError)(code)
    except (KeyError, TypeError, UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("worker_result_invalid")


# How _worker.main's compact JSON starts on success. JSON whitespace is allowed, so an
# equivalent report is never taken for a failure; anything else is checked in full later.
_REPORTED_OK = re.compile(rb'\s*\{\s*"status"\s*:\s*"ok"\s*,')


class _WorkerOutputs:
    """Reads the workers' results side by side against one byte budget for all of them.

    The shared budget bounds JSON result bytes and small per-worker envelopes;
    past it every worker is stopped instead of buffering without bound. The first
    complete output that is not a success report (``failed``) stops them as well:
    its error decides the call, so the other workers' pages are no longer needed.
    """

    def __init__(self, processes: list, limit: int):
        self.processes, self.limit = processes, limit
        self.size = 0
        self.exceeded = False
        self.stopped = False
        self.failed = None
        self._lock = threading.Lock()
        self._stop_lock = threading.Lock()
        self.jobs = []
        self.own_groups = set()

    def exchange(self, process, job) -> bytes:
        """Send ``job`` (bytes, or buffers sent one after another) to one worker and
        return all it writes back (nothing once the shared limit is passed)."""
        def send():
            try:
                with process.stdin:
                    for piece in (job,) if isinstance(job, (bytes, bytearray, memoryview)) else job:
                        view = memoryview(piece)  # Slices of shared input are not copies.
                        for start in range(0, len(view), 1 << 20):
                            process.stdin.write(view[start:start + (1 << 20)])
            except OSError:
                pass  # A closed input pipe is reported by the worker's output.

        with ThreadPoolExecutor(max_workers=1) as writer:
            sent = writer.submit(send)
            try:
                chunks = []
                while chunk := process.stdout.read1(min(1 << 20, self.limit + 1)):
                    with self._lock:
                        first = not self.exceeded and self.size + len(chunk) > self.limit
                        self.size += len(chunk)
                        self.exceeded = self.exceeded or first
                        exceeded = self.exceeded
                    if first:
                        self.stop()
                    if exceeded:
                        return b""
                    chunks.append(chunk)
                output = b"".join(chunks)
                with self._lock:
                    # Output cut off by a stop, or past the shared limit, is not a failure
                    # of this worker's own.
                    first = (self.failed is None and not (self.stopped or self.exceeded)
                             and not _REPORTED_OK.match(output))
                    if first:
                        self.failed = process
                if first:
                    self.stop()
                sent.result()
                return output
            except BaseException:
                self.stop()  # Unblock a writer before joining its executor.
                raise

    def stop(self) -> None:
        self.stopped = True  # Set before any kill: output cut off from here on is no failure.
        with self._stop_lock:
            for job in self.jobs:
                job.close()  # Descendants may outlive an already-exited worker.
            for process in self.processes:
                if process.pid in self.own_groups:
                    import signal
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        pass  # macOS answers EPERM when only zombies are left in the group.
                elif process.poll() is None:
                    process.kill()  # Nested POSIX trees belong to the outer isolated group.


def _adopt_unreported(assets: _Assets) -> None:
    """Record for cleanup the files of workers that could not report them.

    The directory was empty when this call started, so files named like this call's
    assets are its own, complete or not.
    """
    known = set(assets.created)
    try:
        found = [path for path in assets.directory.iterdir()
                 if path not in known and _ASSET_NAME.fullmatch(path.name)]
    except OSError:
        return
    assets.created.extend(found)


def _time_left(deadline: float | None) -> float | None:
    """Seconds left of the shared worker deadline; ``worker_timeout`` once it has passed."""
    if deadline is None:
        return None
    value = deadline - time.monotonic()
    if value <= 0:
        raise TimeoutError("worker_timeout")
    return value


def _spill(data, target: Path, check: Callable[[], object]) -> Path:
    """Write in-memory PDF bytes once to the new file ``target`` in 1 MiB slices of one
    view, calling ``check`` (a deadline) before each; a failed copy is removed again."""
    view = memoryview(data).cast("B")
    stream = target.open("xb")  # A file already there is neither written nor removed.
    try:
        with stream:
            for start in range(0, len(view), 1 << 20):
                check()
                stream.write(view[start:start + (1 << 20)])
    except BaseException:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass  # Its private directory is removed later; report the original error.
        raise
    return target


def _run_workers(document: Document, workers: int, dpi: int, assets: _Assets | None,
                 render_pages: bool, extract_images: bool, tables: bool) -> list[PageResult]:
    """Share one deadline, one copy of in-memory input and cumulative export reservations
    for the whole worker lifetime, in a private directory removed again on every exit."""
    deadline = (time.monotonic() + document.settings.worker_timeout
                if document.settings.worker_timeout is not None else None)
    with tempfile.TemporaryDirectory(prefix="sailing-pdf-workers-",
                                     ignore_cleanup_errors=True) as directory:
        source = document._source
        if not isinstance(source, Path):
            # One file the workers read lazily, not a pickled copy per worker (held by the
            # parent and each worker at once). Writing it counts against worker_timeout.
            try:
                source = _spill(source, Path(directory) / "input.pdf", lambda: _time_left(deadline))
            except TimeoutError:
                raise
            except OSError:
                pass  # A full temporary disk: the bytes follow each worker's job instead.
        budget_path = None
        if assets is not None:
            from ._asset_budget import SharedAssetBudget

            budget_path = Path(directory) / "assets.sqlite"
            SharedAssetBudget.create(budget_path, pixels=assets.settings.max_total_pixels - assets.pixels,
                                     images=assets.settings.max_images - assets.images)
        return _run_worker_group(document, workers, dpi, assets, render_pages, extract_images,
                                 tables, deadline=deadline, budget_path=budget_path, source=source)


def _run_worker_group(document: Document, workers: int, dpi: int, assets: _Assets | None,
                      render_pages: bool, extract_images: bool, tables: bool, *,
                      deadline=None, budget_path=None, source=None) -> list[PageResult]:
    """Extract pages in ``workers`` processes, each with its own PDFium instance.

    Pages are dealt round-robin for balance. ``source`` (by default the document's) is
    a path the workers open, or bytes that follow each worker's job on its input pipe.
    Workers write assets straight into the output directory; the parent adopts their
    files for cleanup and applies the document-wide image and pixel budgets. Workers
    that time out, are interrupted or send more than ``max_json_bytes`` are stopped and
    their files removed; so are all of them once one fails, and its error is raised.
    """
    count = len(document)

    def remaining():
        return _time_left(deadline)
    # Import this very copy of the package (also when run from a source tree),
    # without moving an installed site-packages ahead of the standard library.
    launcher = ("import sys\nroot = {!r}\nif root not in sys.path:\n    sys.path.insert(0, root)\n"
                "from sailing_pdf._worker import main\nmain()\n"
                ).format(str(Path(__file__).resolve().parent.parent))
    source = document._source if source is None else source
    if isinstance(source, Path):
        view, handoff = None, {"source": source}
    else:  # One view written to each worker in turn: no copy of the PDF per worker.
        view = memoryview(source).cast("B")
        handoff = {"source": None, "source_size": len(view)}
    jobs = [pickle.dumps({**handoff, "password": document._password,
                          "settings": document.settings, "pages": list(range(k, count, workers)),
                          "dpi": dpi, "render_pages": render_pages,
                          "extract_images": extract_images, "tables": tables,
                          "asset_budget": budget_path, "deadline": deadline,
                          "directory": assets.directory if assets is not None else None})
            for k in range(workers)]
    if view is not None:
        jobs = [(job, view) for job in jobs]
    processes = []
    reader = _WorkerOutputs(processes, document.settings.max_json_bytes + 4096 * workers)
    pool = None
    completed = False
    report = None  # the output of the worker whose failure stopped the others
    try:
        own_group = os.name != "nt" and os.environ.get("_SAILING_PDF_GROUP") != str(os.getpgrp())
        for _ in jobs:
            remaining()
            process = subprocess.Popen([sys.executable, "-c", launcher],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, start_new_session=own_group,
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            processes.append(process)
            if own_group:
                reader.own_groups.add(process.pid)
            if os.name == "nt":
                from ._process import _WindowsJob
                reader.jobs.append(_WindowsJob(process, None))
        pool = ThreadPoolExecutor(max_workers=workers)
        futures = [pool.submit(reader.exchange, process, job)
                   for process, job in zip(processes, jobs)]
        # All workers start together: one deadline.
        if wait(futures, timeout=remaining()).not_done:
            raise TimeoutError("worker_timeout")
        if reader.failed is not None:
            # The others were stopped, mid-page: only the failed worker's report counts.
            report = futures[processes.index(reader.failed)].result()
        else:
            outputs = [future.result() for future in futures]
            for process in processes:
                try:
                    process.wait(timeout=remaining())
                except subprocess.TimeoutExpired:
                    raise TimeoutError("worker_timeout") from None
            completed = not reader.exceeded
    finally:
        # Also close descendant lifetime boundaries on normal worker exit.
        reader.stop()
        if pool is not None:
            pool.shutdown(wait=True)
        for process in processes:
            process.wait()
            process.stdin.close()
            process.stdout.close()
        if not completed and assets is not None:
            _adopt_unreported(assets)
    if report is not None:
        # A complete error report counts even if the stop then cut that worker's exit short.
        try:
            status, value = _worker_result(report, document.settings, dpi=dpi)
        except Exception:
            status, value = "error", RuntimeError("worker_process_failed")
        raise value if status == "error" else RuntimeError("worker_process_failed")
    if reader.exceeded:
        raise ValueError("output_limit_exceeded")
    pages: list[PageResult] = []
    failure: BaseException | None = None
    crashed = False
    pixels = images = 0
    for worker_number, (process, output) in enumerate(zip(processes, outputs)):
        try:
            if process.returncode:
                raise ValueError("worker_process_failed")
            status, value = _worker_result(output, document.settings, dpi=dpi,
                                          expected_pages=list(range(worker_number + 1, count + 1, workers)))
        except Exception:
            status, value = "error", RuntimeError("worker_process_failed")
            crashed = True
        if status != "ok":
            failure = failure or value
            continue
        worker_pages, created, worker_pixels, worker_images = value
        pages.extend(worker_pages)
        pixels += worker_pixels
        images += worker_images
        if assets is not None:
            assets.created.extend(assets.directory / name for name in created)
    if crashed and assets is not None:
        _adopt_unreported(assets)  # A worker that died could not report its files.
    if failure is not None:
        raise failure
    if assets is not None:
        if images > assets.settings.max_images:
            raise ValueError("image_limit_exceeded")
        assets.reserve_pixels(pixels)
    pages.sort(key=lambda page: page.number)
    for _piece in _json_pieces(DocumentResult(dpi, tuple(pages), ENGINE_VERSION), None,
                               document.settings.max_json_bytes):
        pass
    return pages


def _check_render_pixels(document: Document, dpi: int) -> None:
    """``total_pixel_limit_exceeded`` before any output exists when the page renders
    alone pass the budget. Sizes come from the page tree, without parsing any content;
    pages extract_page leaves unrendered (unloadable, without area, over
    ``max_page_pixels``) are not counted."""
    settings, total = document.settings, 0
    for index in range(len(document)):
        try:
            width, height = pixel_size(document._pdf.get_page_size(index), dpi, settings,
                                       enforce_limit=False)
        except (PdfiumError, ValueError):  # page_load_failed, invalid_page_size
            continue
        if width * height <= settings.max_page_pixels:
            total += width * height
            if total > settings.max_total_pixels:
                raise ValueError("total_pixel_limit_exceeded")


@serialized
def extract_document(document: Document, output_dir: str | Path | None = None, *, dpi: int = 96,
                     render_pages: bool = True, extract_images: bool = True,
                     workers: int = 1, tables: bool = True,
                     document_files: bool = True) -> DocumentResult:
    document._ensure_open()
    if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
        raise ValueError("invalid_workers")
    # Validate before creating any output, including for an empty document.
    pixel_size((1.0, 1.0), dpi, document.settings)
    if output_dir is not None and render_pages:
        _check_render_pixels(document, dpi)
    directory = None
    assets = None
    created_directories: list[Path] = []  # deepest first
    if output_dir is not None:
        directory = Path(output_dir).absolute()
        if directory.is_symlink():
            raise ValueError("invalid_output_directory")
        if directory.exists():
            if not directory.is_dir():
                raise ValueError("invalid_output_directory")
            if any(directory.iterdir()):
                raise ValueError("output_directory_not_empty")
        else:
            # Missing parents are created as well, and removed again if the export fails.
            missing = directory
            while not missing.exists() and missing != missing.parent:
                created_directories.append(missing)
                missing = missing.parent
            try:
                directory.mkdir(parents=True)
            except OSError:
                raise ValueError("invalid_output_directory") from None
        assets = _Assets(directory, document.settings)
    try:
        # A worker costs about half a second to start: give each enough pages to pay off.
        rendering = assets is not None and (render_pages or extract_images)
        workers = min(workers, len(document) // (4 if rendering else 16 if tables else 48))
        if workers > 1:
            extracted = iter(_run_workers(document, workers, dpi, assets,
                                          render_pages, extract_images, tables))
        else:
            extracted = (extract_page(document, index, dpi, assets, render_pages=render_pages,
                                      extract_images=extract_images, tables=tables)
                         for index in range(len(document)))
        pages = []
        characters = 0
        for page in extracted:
            characters += sum(len(b.content) + len(b.markdown) for b in page.blocks)
            if characters > document.settings.max_output_chars:
                raise ValueError("output_limit_exceeded")
            pages.append(page)
        result = DocumentResult(dpi, tuple(pages), ENGINE_VERSION)
        if assets is not None:
            assets.finish()
            if document_files:
                assets.write_text("document.json",
                                  _json_pieces(result, 2, document.settings.max_json_bytes))
                assets.write("document.md", (result.markdown + "\n").encode("utf-8"))
        return result
    except BaseException:
        # Remove only files created by this operation, never pre-existing files.
        if assets is not None:
            assets.finish(raise_errors=False)
            for target in reversed(assets.created):
                target.unlink(missing_ok=True)
        for created in created_directories:
            try:
                created.rmdir()
            except OSError:
                break  # Something else was put there; keep it and report the original error.
        raise


@serialized
def extract(source: PdfSource, output_dir: str | Path | None = None, *, dpi: int = 96,
            password: str = "", settings: Settings | None = None,
            render_pages: bool = True, extract_images: bool = True,
            workers: int = 1, tables: bool = True,
            document_files: bool = True, isolated: bool = False) -> DocumentResult:
    """Extract text and tables; with a directory, also export page PNGs, images, JSON, Markdown.

    ``source`` is a local path, PDF bytes or a readable binary stream.
    ``workers`` > 1 spreads pages over that many processes. ``tables=False`` skips
    table detection, the fastest way to plain text. ``document_files=False`` leaves
    ``document.json`` and ``document.md`` out of the directory, for callers that keep
    the returned result and need only the image files.
    ``isolated=True`` also moves PDF opening into a disposable process tree with
    ``Settings.isolation_timeout`` and ``Settings.isolation_memory_mb`` limits.
    OCR is lazy and controlled by ``Settings.ocr`` (auto/off/force).
    """
    if not isinstance(isolated, bool):
        raise ValueError("invalid_isolation")
    if isolated:
        from ._isolated import extract_isolated
        return extract_isolated(source, output_dir, dpi=dpi, password=password, settings=settings,
                                render_pages=render_pages, extract_images=extract_images,
                                workers=workers, tables=tables, document_files=document_files)
    from .document import Document

    with Document(source, password=password, settings=settings) as document:
        return extract_document(document, output_dir, dpi=dpi, render_pages=render_pages,
                                extract_images=extract_images, workers=workers, tables=tables,
                                document_files=document_files)
