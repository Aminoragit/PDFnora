# SPDX-License-Identifier: Apache-2.0
"""The bundled sailing engine and the pypdfium2 fallback give identical results.

The sailing engine is PDFium with pdfium/sailing-text-extraction.patch: it can parse
pages for text only (FPDF_SetTextOnlyParsing) and reads content streams and fonts its
own way on every page load. Neither may change a result. One process per engine runs
the same calls on the same files: the text-only paths (``analyze_pdf``, ``extract``
without tables, renders or images), full loads (``extract`` with tables,
``Page.get_text("words")``, ``Page.find_tables()``) and exports with page renders and
images, also after text-only loads of the same document. Only values that name the
engine may differ. Published documents are used when cached (benchmarks/web_corpus.py).
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from sailing_pdf import _engine
from builders import HEIGHT, REPO_ROOT, korean_font, paper, ruled_table, single_column
from cache_files import cache_path

if not (Path(_engine.__file__).with_name("_pdfium") / "_raw" / _engine.BINARY_NAME).is_file():
    pytest.skip("this package carries no bundled engine binary", allow_module_level=True)
if importlib.util.find_spec("pypdfium2") is None:
    pytest.skip("pypdfium2, the fallback engine, is not installed", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[1]
ENGINES = ("bundled", "pypdfium2")
# Whether each call may load pages text-only; the others must load them in full.
APIS = {"document": True, "analyze_pdf": True, "extract_text_only": True, "extract": False,
        "words": False, "find_tables": False, "export": False, "export_after_text_only": True}
MANIFESTS = ("web-real-corpus.json", "web-real-forms-corpus.json", "web-real-xfa-corpus.json",
             "web-real-cjk-corpus.json", "web-real-two-column-corpus.json")
# Published documents (manifest id: zero-based pages copied with pypdf, None for the whole
# file), each for what it exercises: an XFA form's static page; AcroForm fields, ruled
# tables and THR order; Japanese; Korean tables, a page without text and a table-only
# page; slides with occluded text, inline scripts and tables; a two-column paper with
# math and tables; a poster of regions.
PUBLISHED = {"ircc-imm5257e": None, "irs-1040-2025": None, "jp-senate-bill": None,
             "kdi-outlook": (4, 99, 112, 115, 171), "tempo-paired-pdf": (16, 18, 19, 20, 22),
             "dino-iccv2021": (1, 2, 3, 9), "cern-poster": None}

SNAPSHOT = r'''
import hashlib, json, sys, time
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import sailing_pdf
from sailing_pdf import _engine, paper_columnfix

if _engine.BUNDLED:
    from sailing_pdf._pdfium._raw.version import PDFIUM_INFO
else:
    from pypdfium2_raw.version import PDFIUM_INFO

SETTINGS = sailing_pdf.Settings(ocr="off")
DPI = 36  # the lowest export resolution
ENGINE_VERSIONS = set()
TEXT_ONLY_LOADS = [0]  # page loads with FPDF_SetTextOnlyParsing on
switch = paper_columnfix._text_only_switch()
if switch is not None:
    def counted(enable, switch=switch):
        TEXT_ONLY_LOADS[0] += bool(enable)
        switch(enable)
    paper_columnfix._SWITCH[0] = counted


def box(b):
    return [b.x0, b.y0, b.x1, b.y1]


def layout(page):
    return {"number": page.number, "kind": page.kind, "split_x": page.split_x,
            "confidence": page.confidence, "markdown": page.markdown,
            "warnings": list(page.warnings),
            "lines": [[line.text, box(line.bbox), [[w.text, box(w.bbox)] for w in line.words]]
                      for line in page.lines],
            "paragraphs": [[p.text, box(p.bbox), [line.text for line in p.lines]]
                           for p in page.paragraphs]}


def result(extracted):
    data = extracted.to_dict()
    ENGINE_VERSIONS.add(data.pop("engine_version"))  # names the engine
    return data


def pixels(path):
    from PIL import Image
    with Image.open(path) as image:
        return [image.mode, list(image.size), hashlib.sha256(image.tobytes()).hexdigest()]


def exported(directory, extracted):
    record = json.loads((directory / "document.json").read_text(encoding="utf-8"))
    ENGINE_VERSIONS.add(record.pop("engine_version"))
    written = json.dumps(record, sort_keys=True).encode() + (directory / "document.md").read_bytes()
    return {"result": result(extracted),
            # image names hash their pixels or their original JPEG data
            "files": sorted(path.name for path in directory.iterdir()),
            "page_pixels": {path.name: pixels(path) for path in sorted(directory.glob("page-*.png"))},
            "written": hashlib.sha256(written).hexdigest()}  # document.json and document.md


def document(path):
    with sailing_pdf.open(path, settings=SETTINGS) as pdf:
        return {"pages": len(pdf), "metadata": pdf.metadata, "toc": pdf.get_toc(),
                "geometry": [[box(page.rect), page.rotation] for page in pdf]}


def analyze(path):
    return [layout(page) for page in sailing_pdf.analyze_pdf(path, SETTINGS)]


def extract_text_only(path):
    return result(sailing_pdf.extract(path, settings=SETTINGS, tables=False,
                                      render_pages=False, extract_images=False))


def extract(path):
    return result(sailing_pdf.extract(path, settings=SETTINGS))


def words(path):
    with sailing_pdf.open(path, settings=SETTINGS) as pdf:
        return [pdf[index].get_text("words") for index in range(len(pdf))]


def find_tables(path):
    with sailing_pdf.open(path, settings=SETTINGS) as pdf:
        found = [pdf[index].find_tables() for index in range(len(pdf))]
    return [{"tables": [asdict(table) for table in page], "warnings": list(page.warnings)}
            for page in found]


def export(path, directory):
    return exported(directory, sailing_pdf.extract(path, directory, dpi=DPI, settings=SETTINGS))


def export_after_text_only(path, directory):
    # Pages first loaded text-only leave their images unread in the document.
    with sailing_pdf.open(path, settings=SETTINGS) as pdf:
        pdf.extract(tables=False, render_pages=False, extract_images=False)
        return exported(directory, pdf.extract(directory, dpi=DPI))


def run(call, *args):
    before = TEXT_ONLY_LOADS[0]
    try:
        value = call(*args)
    except Exception as error:  # the same failure with both engines is parity too
        value = {"error": f"{type(error).__name__}: {error}"}
    return value, TEXT_ONLY_LOADS[0] - before


started = time.perf_counter()
documents, loads = {}, {}
arguments = sys.argv[3:]
for name, path in zip(arguments[::2], arguments[1::2]):
    output = Path(sys.argv[2]) / name
    calls = {"document": (document, path), "analyze_pdf": (analyze, path),
             "extract_text_only": (extract_text_only, path), "extract": (extract, path),
             "words": (words, path), "find_tables": (find_tables, path),
             "export": (export, path, output / "export"),
             "export_after_text_only": (export_after_text_only, path, output / "reused")}
    documents[name] = {}
    for api, (call, *args) in calls.items():
        documents[name][api], count = run(call, *args)
        loads[api] = loads.get(api, 0) + count
print(json.dumps({"engine_info": sailing_pdf.engine_info(), "pdfium": PDFIUM_INFO.tag,
                  "engine_versions": sorted(ENGINE_VERSIONS), "text_only_loads": loads,
                  "seconds": round(time.perf_counter() - started, 2), "documents": documents},
                 sort_keys=True))
'''


@dataclass(frozen=True)
class Unavailable:
    reason: str
    broken: bool = False  # present but not the pinned document: fail instead of skipping


def raw_pdf(path: Path, objects: list[bytes]) -> Path:
    """A PDF of the given object bodies, numbered from 1, with a cross-reference table."""
    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    path.write_bytes(bytes(out))
    return path


def stream(data: bytes, entries: bytes = b"", compress: bool = False) -> bytes:
    if compress:
        data, entries = zlib.compress(data, 9), entries + b" /Filter /FlateDecode"
    return b"<< /Length %d %s >>\nstream\n%s\nendstream" % (len(data), entries, data)


def content_streams(path: Path) -> Path:
    """Content-stream syntax that text-only parsing skips or reads its own way.

    Page 1 holds enough prose to stay on the text-only path. Page 2 is sparse and
    rotated, so sailing_pdf reloads it in full, and paints over some of its text.
    """
    from PIL import Image

    prose = b"".join(b"BT /F1 9 Tf 50 %d Td (Prose line %02d keeps this page on the text-only "
                     b"path with ordinary words.) Tj ET\n" % (770 - 12 * row, row) for row in range(10))
    long_path = b"50 140 m " + b"".join(b"%d %d l " % (50 + i % 500, 140 + i * 7 % 20)
                                        for i in range(3000)) + b"S\n"
    first = (prose
             + b"q 0.9 0.2 0.1 rg 0.1 0.2 0.9 RG 2 w 1 J 1 j 4 M [3 2] 0 d 1 i /Perceptual ri\n"
             + b"50 560 m 120 620 l 190 560 l 160.5 520 -.5 510 +50 560 c h B\n"
             + b"50 500 m 100 540 150 500 v 200 460 250 500 y h f* 60 470 m 90 470 l s 0 0 1 1 re n Q\n"
             + b"BT /F1 11 Tf 300 600 Td (Text after curves and line parameters) Tj ET\n"
             + b"50 450 m % BT /F1 11 Tf 300 450 Td (a comment, f S, never drawn) Tj ET\n250 450 l S\n"
             + b"BT /F1 11 Tf 300 440 Td <54657874206166746572206120636F6D6D656E74> Tj ET\n"
             + b"/Span << /ActualText (marked) >> BDC 50 410 200 20 re f EMC\n"
             + b"BT /F1 11 Tf 300 415 Td [(Kerned) -250 (T) 120 (J) -80.5 (array)] TJ ET\n"
             + b"0 g 50 380 10 10 re f BI /W 4 /H 4 /CS /G /BPC 8 ID " + bytes(range(0, 256, 16))
             + b" EI\nBT /F1 11 Tf 300 385 Td (Escapes \\( \\) \\\\ \\101\\102C) Tj ET\n"
             + b"q 50 340 120 20 re W n BT /F1 11 Tf 55 345 Td (Clipped text that runs well past its "
             b"clip) Tj ET Q\nq 300 330 200 40 re W n /Sh1 sh Q\n"
             + b"q /G1 gs 0 0 1 rg BT /F1 11 Tf 300 310 Td (Half transparent text) Tj ET Q\n"
             + b"BT 3 Tr /F1 11 Tf 50 310 Td (Invisible text) Tj ET\n"
             + b"BT 0 Tr /T3 12 Tf 50 285 Td (ABCAB) Tj ET\n"
             + b"q 1 0 0 1 300 220 cm /Fm1 Do Q q 60 0 0 60 50 200 cm /Im1 Do Q "
             b"q 40 0 0 40 150 200 cm /Im2 Do Q\n"
             + long_path + b"BT /F1 11 Tf 50 120 Td (Text after a long path) Tj ET\n50 100 m 100 100 l")
    second = b" 150 100 l S BT /F1 11 Tf 50 85 Td (Text after a path split across two streams) Tj ET\n"
    sparse = (b"q 0.2 0.6 0.2 rg 40 700 300 60 re f Q BT /F1 14 Tf 50 720 Td (Sparse rotated page) Tj ET\n"
              b"50 650 m % a comment with BT and f\n300 650 l S BT /T3 12 Tf 50 630 Td (CAB) Tj ET\n"
              b"q 50 560 100 20 re W n BT /F1 11 Tf 55 565 Td (Clipped sparse text) Tj ET Q\n"
              b"BT /F1 11 Tf 50 500 Td (Covered words) Tj ET 1 g 45 495 120 18 re f\n"
              b"0 g BT /F1 11 Tf 50 470 Td (Visible words) Tj ET\n")
    rgb = bytes(value for y in range(64) for x in range(64) for value in (x * 4, y * 4, (x + y) * 2))
    mask = bytes(255 if (x // 8 + y // 8) % 3 else 96 for y in range(64) for x in range(64))
    with io.BytesIO() as buffer:
        Image.frombytes("RGB", (64, 64), rgb[::-1]).save(buffer, "JPEG", quality=90)
        jpeg = buffer.getvalue()
    resources = (b"<< /Font << /F1 5 0 R /T3 9 0 R >> /XObject << /Im1 13 0 R /Im2 15 0 R /Fm1 16 0 R >>"
                 b" /ExtGState << /G1 19 0 R >> /Shading << /Sh1 20 0 R >> >>")
    form = b"/Type /XObject /Subtype /Form /Resources << /Font << /F1 5 0 R >> >>"
    image = b"/Type /XObject /Subtype /Image /Width 64 /Height 64 /BitsPerComponent 8"
    return raw_pdf(path, [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources %s"
        b" /Contents [6 0 R 7 0 R] /Annots [17 0 R] >>" % resources,
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Rotate 90 /Resources %s"
        b" /Contents 8 0 R >>" % resources,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        stream(first),
        stream(second, compress=True),
        stream(sparse, compress=True),
        # Type3 glyph procedures are parsed in full: their paths give the glyph boxes.
        b"<< /Type /Font /Subtype /Type3 /FontBBox [0 0 750 750] /FontMatrix [0.001 0 0 0.001 0 0]"
        b" /CharProcs << /A 10 0 R /B 11 0 R /C 12 0 R >> /Encoding << /Type /Encoding"
        b" /Differences [65 /A /B /C] >> /FirstChar 65 /LastChar 67 /Widths [600 650 700] >>",
        stream(b"600 0 0 0 600 700 d1 0 0 m 300 700 l 600 0 l h f"),
        stream(b"650 0 d0 0.2 0.4 0.8 rg 0 0 m 0 700 l 500 700 l 600 350 l 500 0 l h f"),
        stream(b"700 0 0 0 700 700 d1 100 100 500 400 re f"),
        stream(rgb, image + b" /ColorSpace /DeviceRGB /SMask 14 0 R", compress=True),
        stream(mask, image + b" /ColorSpace /DeviceGray", compress=True),
        stream(jpeg, image + b" /ColorSpace /DeviceRGB /Filter /DCTDecode"),
        stream(b"0.85 g 0 0 200 60 re f 0 g BT /F1 10 Tf 10 25 Td (Text inside a form XObject) Tj ET",
               form + b" /BBox [0 0 200 60]"),
        b"<< /Type /Annot /Subtype /FreeText /Rect [300 40 550 70] /Contents (Annotation note)"
        b" /DA (/Helv 10 Tf 0 g) /F 4 /AP << /N 18 0 R >> >>",
        stream(b"BT /F1 10 Tf 5 10 Td (Annotation appearance text) Tj ET", form + b" /BBox [0 0 250 30]"),
        b"<< /Type /ExtGState /ca 0.5 /CA 0.5 >>",
        b"<< /ShadingType 2 /ColorSpace /DeviceRGB /Coords [300 0 500 0] /Extend [true true]"
        b" /Function << /FunctionType 2 /Domain [0 1] /C0 [1 0 0] /C1 [0 0 1] /N 1 >> >>",
    ])


def cjk_cid(path: Path) -> Path:
    """Korean, Japanese and Chinese in standard CID fonts (two-byte codes); vertical Japanese."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont

    lines = {"HYSMyeongJo-Medium": "{}. 한국어 문장은 두 바이트 코드로 이어집니다.",
             "HeiseiMin-W3": "{}. 日本語の文は二バイトのコードで続きます。",
             "STSong-Light": "{}. 中文句子使用双字节代码继续。"}
    for face in lines:
        pdfmetrics.registerFont(UnicodeCIDFont(face))
    pdfmetrics.registerFont(UnicodeCIDFont("HeiseiKakuGo-W5", isVertical=True))
    document = canvas.Canvas(str(path), pagesize=A4)
    top = HEIGHT - 70
    for face, text in lines.items():
        document.setFont(face, 11)
        for row in range(6):
            document.drawString(60, top, text.format(row))
            top -= 18
    document.showPage()
    document.setFont("HeiseiKakuGo-W5", 12)
    for column in range(4):
        document.drawString(500 - column * 30, HEIGHT - 80, f"縦書きの{column + 1}行目も読みます")
    document.save()
    return path


def korean_ttf(path: Path, font: Path) -> Path:
    """Korean in an embedded TrueType font."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    pdfmetrics.registerFont(TTFont("ParityKorean", str(font)))
    document = canvas.Canvas(str(path), pagesize=A4)
    document.setFont("ParityKorean", 11)
    for row in range(12):
        document.drawString(60, HEIGHT - 80 - row * 18, f"{row}. 한글 문장이 줄마다 이어집니다, 쉼표와 마침표.")
    document.save()
    return path


def published(identifier: str, pages: tuple[int, ...] | None, directory: Path) -> Path | Unavailable:
    """A cached, hash-checked published document, or a copy of only the given pages."""
    for manifest in MANIFESTS:
        listed = ROOT / "docs" / manifest
        sources = json.loads(listed.read_text(encoding="utf-8"))["sources"] if listed.is_file() else []
        source = next((s for s in sources if s["id"] == identifier), None)
        if source is not None:
            break
    else:
        return Unavailable(f"{identifier} is listed in no manifest under docs/")
    path = cache_path("web-real-corpus", source["filename"])
    if not path.is_file():
        return Unavailable(f"{path.name} is not cached: python benchmarks/web_corpus.py --download "
                           f"--manifest docs/{manifest}")
    if hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
        return Unavailable(f"{path} is not the document pinned in docs/{manifest}", broken=True)
    if pages is None:
        return path
    from pypdf import PdfReader, PdfWriter

    reader, writer = PdfReader(path), PdfWriter()
    for index in pages:
        writer.add_page(reader.pages[index])
    with (directory / path.name).open("wb") as target:
        writer.write(target)
    return directory / path.name


@pytest.fixture(scope="module")
def inputs(tmp_path_factory) -> dict[str, Path | Unavailable]:
    directory = tmp_path_factory.mktemp("parity-inputs")
    found: dict[str, Path | Unavailable] = {
        "paper": paper(directory / "paper.pdf", pages=2, form=True, separator=True),
        "single-column": single_column(directory / "single.pdf"),
        "ruled-table": ruled_table(directory / "table.pdf"),
        "content-streams": content_streams(directory / "streams.pdf"),
        "cjk-cid": cjk_cid(directory / "cjk.pdf"),
    }
    font = korean_font()
    found["korean-ttf"] = (korean_ttf(directory / "korean.pdf", font) if font is not None else
                           Unavailable("no Korean TrueType font; set SAILING_PDF_TEST_FONT"))
    for identifier, pages in PUBLISHED.items():
        found[identifier] = published(identifier, pages, directory)
    return found


@pytest.fixture(scope="module")
def snapshots(inputs, tmp_path_factory) -> dict[str, dict]:
    arguments = [value for name, path in inputs.items() if isinstance(path, Path)
                 for value in (name, str(path))]

    def snapshot(engine: str) -> dict:
        env = dict(os.environ, SAILING_PDF_ENGINE=engine)
        env.pop("SAILING_PDF_PURE_PYTHON", None)
        output = tmp_path_factory.mktemp(f"parity-{engine}")
        process = subprocess.run([sys.executable, "-c", SNAPSHOT, str(REPO_ROOT), str(output), *arguments],
                                 capture_output=True, text=True, env=env, timeout=900)
        assert process.returncode == 0, process.stderr[-4000:]
        return json.loads(process.stdout.splitlines()[-1])

    with ThreadPoolExecutor(len(ENGINES)) as pool:  # one process per engine, side by side
        taken = dict(zip(ENGINES, pool.map(snapshot, ENGINES)))
    builds = {engine: taken[engine]["pdfium"] for engine in ENGINES}
    if len(set(builds.values())) > 1:
        pytest.skip(f"parity needs one PDFium build, the engines run {builds}")
    return taken


def difference(bundled, fallback, path: str = "") -> str | None:
    """Where two JSON values first differ, or None."""
    if isinstance(bundled, dict) and isinstance(fallback, dict):
        for key in sorted(bundled.keys() | fallback.keys()):
            if key not in bundled or key not in fallback:
                return f"{path}.{key}: only with {'the bundled engine' if key in bundled else 'pypdfium2'}"
            found = difference(bundled[key], fallback[key], f"{path}.{key}")
            if found:
                return found
        return None
    if isinstance(bundled, list) and isinstance(fallback, list):
        for index, pair in enumerate(zip(bundled, fallback)):
            found = difference(*pair, f"{path}[{index}]")
            if found:
                return found
        if len(bundled) != len(fallback):
            return f"{path}: {len(bundled)} items with the bundled engine, {len(fallback)} with pypdfium2"
        return None
    if type(bundled) is type(fallback) and (bundled == fallback or bundled != bundled and fallback != fallback):
        return None  # equal, or NaN on both sides
    if isinstance(bundled, str) and isinstance(fallback, str):
        at = next((i for i, pair in enumerate(zip(bundled, fallback)) if pair[0] != pair[1]),
                  min(len(bundled), len(fallback)))
        bundled, fallback = bundled[max(0, at - 60):at + 60], fallback[max(0, at - 60):at + 60]
        path = f"{path} (from character {at})"
    return f"{path}: {repr(bundled)[:400]} with the bundled engine, {repr(fallback)[:400]} with pypdfium2"


def test_engines_report_their_differences(snapshots):
    bundled, fallback = (snapshots[engine] for engine in ENGINES)
    assert bundled["engine_info"]["bundled_engine"] is True
    assert bundled["engine_info"]["text_only_parsing"] is True
    assert bundled["engine_info"]["engine"].startswith("sailing-pdfium ")
    assert fallback["engine_info"]["bundled_engine"] is False
    assert fallback["engine_info"]["text_only_parsing"] is False
    assert fallback["engine_info"]["text_editing"] is False
    assert fallback["engine_info"]["engine"].startswith("pypdfium2 ")
    named = ("engine", "bundled_engine", "text_only_parsing", "text_editing")
    assert ({k: v for k, v in bundled["engine_info"].items() if k not in named}
            == {k: v for k, v in fallback["engine_info"].items() if k not in named})
    for taken in (bundled, fallback):
        assert taken["engine_versions"] == [taken["engine_info"]["engine"]]  # results name it too
    # The differing path ran: text-only loads with the bundled engine only, never for
    # tables, renders or images.
    assert bundled["text_only_loads"]["analyze_pdf"] > 0
    assert bundled["text_only_loads"]["extract_text_only"] > 0
    assert {api for api, count in bundled["text_only_loads"].items() if count} <= {
        api for api, text_only in APIS.items() if text_only}
    assert not any(fallback["text_only_loads"].values())


CASES = ("paper", "single-column", "ruled-table", "content-streams", "cjk-cid", "korean-ttf", *PUBLISHED)
# Known engine differences: {(case, api): reason}; each fails the test once fixed.
DIFFERENCES: dict[tuple[str, str], str] = {}


@pytest.mark.parametrize("case, api", [
    pytest.param(case, api, id=f"{case}-{api}", marks=[pytest.mark.xfail(
        strict=True, reason=DIFFERENCES[case, api])] if (case, api) in DIFFERENCES else [])
    for case in CASES for api in APIS])
def test_engines_give_identical_results(inputs, snapshots, case, api):
    source = inputs[case]
    if isinstance(source, Unavailable):
        if source.broken:
            pytest.fail(source.reason)
        pytest.skip(source.reason)
    found = difference(*(snapshots[engine]["documents"][case][api] for engine in ENGINES))
    assert found is None, f"{case} {api}: {found}"
