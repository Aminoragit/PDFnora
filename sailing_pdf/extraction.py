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
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass, fields, is_dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Iterable, Iterator, Sequence

from ._engine import ENGINE_VERSION, PdfiumError
from ._engine import pdfium_raw as raw

from ._lock import serialized
from .paper_columnfix import (
    DEFAULT_PAGE_BOX, LAYOUT_VERSION, Box, PdfSource, Settings, _analyze, _characters, _get_lines,
    _reads_left_to_right, _split_upright, _text_rows, apply_rect, page_objects, page_size,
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


def _table_strings(rows: list) -> tuple[tuple[tuple[str, ...], ...], str, str]:
    cells = [[str(cell if cell is not None else "").replace("\n", " ").strip()
              for cell in row] for row in rows]
    width = max((len(row) for row in cells), default=0)
    if not width:
        return (), "", ""
    cells = [row + [""] * (width - len(row)) for row in cells]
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


def _accept(groups: Sequence, borderless: bool, prepared, taken: set[int], budget: list[int],
            size: tuple[float, float], warnings: list[str],
            rejected: Callable[[Box, tuple], bool] | None = None) -> list[Table]:
    """The groups that are tables; their glyphs join ``taken``. Raises TooComplex.

    A group for whose box and rows ``rejected`` returns True is not a table.
    """
    glyphs, raw = prepared
    width, height = size
    result: list[Table] = []
    for cells in groups:
        extracted, used = cell_rows(cells, glyphs, raw, taken, budget)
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
        rows, plain, markdown = _table_strings(extracted)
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
        spans = cell_spans(cells)
        table_cells = tuple(sorted(
            (TableCell(row, column, row_span, column_span, rows[row][column], Box(*cell))
             for cell, (row, column, row_span, column_span) in zip(cells, spans)),
            key=lambda cell: (cell.row, cell.column)))
        result.append(Table(box, rows, plain, markdown, table_cells))
        taken |= used
    return result


def find_tables(page, prepared, lines) -> tuple[list[Table], list[str], set[int]]:
    """Ruled tables from vector rules, and borderless ones from aligned short cells in
    the bands that ruled cells leave free.

    Also returns the char indices of the glyphs placed in table cells. Each glyph
    lands in at most one cell of one accepted table, and exactly those glyphs leave
    the running text, so nothing is lost between a table's frame and its grid.
    Rules over a work limit (see tables.MAX_TABLE_STEPS) give a warning instead of
    ruled tables; cells over it give no tables of that kind, so the text stays running text.
    """
    size = page_size(page)
    horizontal, vertical, too_complex = ruling_edges(page)
    try:
        groups = [] if too_complex else find_cell_groups(horizontal, vertical)
    except TooComplex:
        groups, too_complex = [], True
    warnings = ["vector_graphics_too_complex_for_tables"] if too_complex else []
    taken: set[int] = set()
    budget = [_tables.MAX_TABLE_STEPS]  # glyph assignment steps shared by the page's tables
    try:
        ruled = _accept(groups, False, prepared, taken, budget, size, warnings)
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


def detect_tables(page, prepared, lines) -> tuple[list[Table], list[str], set[int]]:
    """Table detection never fails text extraction; problems become page warnings.

    ``prepared`` is None when the page's text does not read left to right.
    """
    if prepared is None:
        return [], ["rotated_tables_not_extracted" if page.get_rotation()
                    else "text_direction_tables_not_extracted"], set()
    try:
        return find_tables(page, prepared, lines)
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

    def __init__(self, directory: Path, settings: Settings, *, shared: bool = False):
        self.directory = directory
        self.settings = settings
        # Worker processes share one directory; equal content hashes mean equal files.
        self.shared = shared
        self.created: list[Path] = []
        self.saved: set[str] = set()
        self.pixels = 0
        self.images = 0
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="sailing-pdf-assets")
        self._pending: list = []

    def reserve_pixels(self, count: int) -> None:
        if self.pixels + count > self.settings.max_total_pixels:
            raise ValueError("total_pixel_limit_exceeded")
        self.pixels += count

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

    def _submit(self, function, *args) -> None:
        while len(self._pending) >= self.MAX_IN_FLIGHT:
            self._pending.pop(0).result()  # Bound memory held by queued images.
        self._pending.append(self._pool.submit(function, *args))

    def _encode_png(self, image, name: str) -> None:
        try:
            buffer = io.BytesIO()
            image.save(buffer, format="PNG", compress_level=PNG_COMPRESS_LEVEL)
        finally:
            image.close()
        self.write(name, buffer.getvalue())

    def png(self, image, name: str) -> str:
        """Queue ``image`` (ownership passes here) as the PNG ``name``; returns the name."""
        if name in self.saved:
            image.close()
            return name
        self.saved.add(name)
        self._submit(self._encode_png, image, name)
        return name

    def bitmap_png(self, bitmap) -> str:
        """Queue a PDFium bitmap as a PNG named after its pixels; returns the file name.

        The name is hashed from PDFium's buffer, so an image repeated on many pages (a
        logo) is recognised before any copy or conversion is made.
        """
        digest = hashlib.sha256(f"{bitmap.mode}{bitmap.width}x{bitmap.height}".encode())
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
            self._submit(self._encode_png, _detached_image(bitmap), name)
        return name

    def original(self, data: bytes, extension: str) -> str:
        """Queue already-encoded image data (an embedded JPEG) unchanged."""
        name = f"image-{hashlib.sha256(data).hexdigest()}.{extension}"
        if name not in self.saved:
            self.saved.add(name)
            self._submit(self.write, name, data)
        return name

    def finish(self, *, raise_errors: bool = True) -> None:
        """Wait for queued files; the first failure is raised unless cleaning up."""
        try:
            for future in self._pending:
                error = future.exception()
                if error is not None and raise_errors:
                    raise error
        finally:
            self._pending.clear()
            self._pool.shutdown(wait=True)


def _embedded_jpeg(image_object) -> bytes | None:
    """The original JPEG stream of a DCT-encoded image, kept without re-encoding."""
    try:
        if image_object.get_filters(skip_simple=True) != ["DCTDecode"]:
            return None
        data = bytes(image_object.get_data(decode_simple=True))
    except Exception:
        return None
    return data if data.startswith(b"\xff\xd8") else None


def _image_blocks(page, number: int, dpi: int, size: tuple[int, int], assets: _Assets,
                  warnings: list[str]) -> list[Block]:
    """Embedded images as blocks. One unreadable or oversized image is skipped with a
    warning; only the document-wide image count and pixel budgets fail the call."""
    blocks = []
    width, height = page_size(page)
    visible = visible_matrix(page)
    # Logos, headers and imported pages often sit inside Form XObjects, whose
    # bounds PDFium reports in the form's own space.
    for image_object, form in page_objects(page, (raw.FPDF_PAGEOBJ_IMAGE,)):
        bounds = image_object.get_bounds()
        if form is not None:
            bounds = apply_rect(form, bounds)
        box = Box(*apply_rect(visible, bounds))
        if box.width <= 0 or box.height <= 0:
            continue
        if box.x1 <= 0 or box.y1 <= 0 or box.x0 >= width or box.y0 >= height:
            continue
        assets.images += 1
        if assets.images > assets.settings.max_images:
            raise ValueError("image_limit_exceeded")
        try:
            image_width, image_height = image_object.get_px_size()
        except PdfiumError:
            warnings.append("image_extraction_failed")
            continue
        jpeg = _embedded_jpeg(image_object)
        if jpeg is not None:
            # Copied without decoding, so the per-image decode budget does not apply.
            assets.reserve_pixels(image_width * image_height)
            name = assets.original(jpeg, "jpg")
        else:
            if image_width * image_height > assets.settings.max_image_pixels:
                warnings.append("image_skipped_pixel_limit")
                continue
            try:
                bitmap = image_object.get_bitmap(render=True)
            except PdfiumError:
                warnings.append("image_extraction_failed")
                continue
            try:
                if bitmap.width * bitmap.height > assets.settings.max_image_pixels:
                    warnings.append("image_skipped_pixel_limit")
                    continue
                assets.reserve_pixels(bitmap.width * bitmap.height)
                name = assets.bitmap_png(bitmap)
            finally:
                bitmap.warn_on_close = False
                bitmap.close()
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
        prepared = memo["prepared"] = _characters(page, settings)
    return prepared


def upright_lines(prepared, settings: Settings, memo: dict) -> tuple:
    """``(rows, line memo, lines)`` of the page's upright glyphs, built once per ``memo``.

    Layout over the same glyphs starts from these rows and lines instead of
    building them again; with any glyph left out (table text) it builds its own.
    """
    shared = memo.get("lines")
    if shared is None:
        upright = _split_upright(prepared[0])[0]
        rows = _text_rows(upright) if upright else []
        line_memo: dict = {}
        lines = _get_lines(upright, prepared[1], settings, rows=rows, memo=line_memo)
        shared = memo["lines"] = (rows, line_memo, lines)
    return shared


def page_tables(page, settings: Settings, memo: dict) -> tuple[list[Table], list[str], set[int]]:
    """``detect_tables`` on a loaded page, once per ``memo``; do not change the result."""
    detected = memo.get("tables")
    if detected is None:
        prepared = page_glyphs(page, settings, memo)
        if _reads_left_to_right(prepared[0]):
            detected = detect_tables(page, prepared, upright_lines(prepared, settings, memo)[2])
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
        rendering = assets is not None and render_pages
        size = pixel_size((width, height), dpi, settings, enforce_limit=False)
        prepared = page_glyphs(page, settings, memo)
        if text_only and settings.ocr != "off":
            from ._ocr import needs_full_page
            if needs_full_page(page, settings, memo, prepared[0]):
                # Reload only raster-bearing pages; text-only pages stay cheap.
                page.close()
                page = document._load(index, False)
        if tables:
            found, warnings, in_tables = page_tables(page, settings, memo)
            warnings = list(warnings)  # this result's own list: image warnings follow
        else:
            found, warnings, in_tables = [], [], set()
        # Without table text the layout sees the very glyphs the table search lined up.
        layout = _analyze(page, index + 1, settings, prepared=prepared, excluded_glyphs=in_tables,
                          shared=None if in_tables else memo.get("lines"))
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
        if tables:
            memo["extracted_tables"] = found
            memo["extracted_table_warnings"] = tuple(w for w in warnings if w != "ocr_tables_reconstructed")
        order_size = pixel_size((width, height), ORDER_DPI, settings, enforce_limit=False)
        blocks = [Block("text", bbox_pixels(p.bbox, ORDER_DPI, order_size), p.text, p.text,
                        rect=p.bbox, reading_zone_path=memo.get("human_paths", {}).get(id(p)),
                        source=memo.get("human_sources", {}).get(id(p), "native"))
                  for p in layout.paragraphs]
        ocr_ids = {id(t) for t in ocr_tables}
        visuals = [Block("table", bbox_pixels(t.bbox, ORDER_DPI, order_size), t.content,
                         t.markdown, rows=t.rows, rect=t.bbox, cells=t.cells,
                         source="ocr" if id(t) in ocr_ids else "native") for t in found]
        if assets is not None and extract_images:
            visuals.extend(_image_blocks(page, index + 1, ORDER_DPI, order_size, assets, warnings))
        blocks = _insert_visuals(blocks, visuals, layout.split_x is not None)
        human_strategy = layout.kind in ("ocr", "hybrid_ocr", "regional")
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
            ordered = order_elements([Element(i, b.rect, b.content, b.type)
                                      for i, b in enumerate(foreground)], width, height,
                                     horizontal=horizontal, vertical=vertical, containers=containers)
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
                    assets.pixels -= pixels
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
                                                     tuple(dict.fromkeys((*layout.warnings, *warnings))),
                                                     "thr-hierarchical-1" if human_strategy else
                                                     "paper-columnfix"), image_path)
    finally:
        page.close()


# A worker result is plain data plus these classes. It is read with nothing else
# importable, so a worker whose parser was subverted cannot run code in this process.
_RESULT_CLASSES = {(cls.__module__, cls.__qualname__): cls
                   for cls in (PageResult, Block, PixelBox, Diagnostics, Box, TableCell)}
_WORKER_ERRORS = {cls.__name__: cls for cls in (MemoryError, KeyboardInterrupt, ValueError,
                                                 TypeError, OSError, RuntimeError)}


class _ResultUnpickler(pickle.Unpickler):
    def find_class(self, module: str, name: str):
        cls = _RESULT_CLASSES.get((module, name))
        if cls is None:
            raise pickle.UnpicklingError("worker_result_invalid")
        return cls


def _worker_result(output: bytes):
    """``("ok", value)``, or ``("error", exception)`` rebuilt from the worker's plain report."""
    status, value = _ResultUnpickler(io.BytesIO(output)).load()
    if status == "ok":
        pages, created, pixels, images = value
        if not (all(isinstance(page, PageResult) for page in pages)
                and all(isinstance(name, str) and _ASSET_NAME.fullmatch(name) for name in created)
                and type(pixels) is int and type(images) is int):
            raise ValueError("worker_result_invalid")
        return status, value
    kind, message = value
    if not (isinstance(kind, str) and isinstance(message, str)):
        raise ValueError("worker_result_invalid")
    return status, _WORKER_ERRORS.get(kind, RuntimeError)(message)


class _WorkerOutputs:
    """Reads the workers' results side by side against one byte budget for all of them.

    A result travels at about half the size of its JSON, so the budget is the JSON
    limit; past it every worker is stopped instead of buffering without bound.
    """

    def __init__(self, processes: list, limit: int):
        self.processes, self.limit = processes, limit
        self.size = 0
        self.exceeded = False
        self._lock = threading.Lock()

    def exchange(self, process, job: bytes) -> bytes:
        """Send ``job`` to one worker and return all it writes back (empty once stopped)."""
        try:
            with process.stdin:
                process.stdin.write(job)
        except OSError:
            pass  # The worker stopped reading; its output, if any, tells why.
        chunks = []
        while chunk := process.stdout.read1(1 << 20):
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
        return b"".join(chunks)

    def stop(self) -> None:
        for process in self.processes:
            if process.poll() is None:
                if os.name == "nt":
                    process.kill()
                else:
                    import signal
                    try:
                        if os.getpgid(process.pid) == process.pid:
                            os.killpg(process.pid, signal.SIGKILL)
                        else:
                            process.kill()  # Whole tree belongs to the outer isolated group.
                    except ProcessLookupError:
                        pass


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


def _run_workers(document: Document, workers: int, dpi: int, assets: _Assets | None,
                 render_pages: bool, extract_images: bool, tables: bool) -> list[PageResult]:
    """Extract pages in ``workers`` processes, each with its own PDFium instance.

    Pages are dealt round-robin for balance. Workers write assets straight into
    the output directory; the parent adopts their files for cleanup and applies
    the document-wide image and pixel budgets. Workers that time out, are
    interrupted or send more than ``max_json_bytes`` are stopped and their files removed.
    """
    count = len(document)
    # Import this very copy of the package (also when run from a source tree),
    # without moving an installed site-packages ahead of the standard library.
    launcher = ("import sys\nroot = {!r}\nif root not in sys.path:\n    sys.path.insert(0, root)\n"
                "from sailing_pdf._worker import main\nmain()\n"
                ).format(str(Path(__file__).resolve().parent.parent))
    jobs = [pickle.dumps({"source": document._source, "password": document._password,
                          "settings": document.settings, "pages": list(range(k, count, workers)),
                          "dpi": dpi, "render_pages": render_pages,
                          "extract_images": extract_images, "tables": tables,
                          "directory": assets.directory if assets is not None else None})
            for k in range(workers)]
    processes = [subprocess.Popen([sys.executable, "-c", launcher],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL,
                                  start_new_session=os.name != "nt" and
                                  os.environ.get("_SAILING_PDF_GROUP") != str(os.getpgrp()),
                                  creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
                 for _ in jobs]
    reader = _WorkerOutputs(processes, document.settings.max_json_bytes)
    pool = ThreadPoolExecutor(max_workers=workers)
    stopped = True
    try:
        futures = [pool.submit(reader.exchange, process, job)
                   for process, job in zip(processes, jobs)]
        # All workers start together: one deadline.
        if wait(futures, timeout=document.settings.worker_timeout).not_done:
            raise TimeoutError("worker_timeout")
        outputs = [future.result() for future in futures]
        stopped = reader.exceeded
    finally:
        if stopped:  # A timeout, an interrupt or a result over the budget.
            reader.stop()  # Stopped workers end their pipes, so the readers finish.
        pool.shutdown(wait=True)
        for process in processes:
            process.wait()
        if stopped and assets is not None:
            _adopt_unreported(assets)
    if reader.exceeded:
        raise ValueError("output_limit_exceeded")
    pages: list[PageResult] = []
    failure: BaseException | None = None
    crashed = False
    pixels = images = 0
    for process, output in zip(processes, outputs):
        try:
            status, value = _worker_result(output)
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
    return sorted(pages, key=lambda page: page.number)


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
