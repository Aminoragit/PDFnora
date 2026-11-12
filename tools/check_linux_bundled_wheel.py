# SPDX-License-Identifier: Apache-2.0
"""Verify an installed Linux bundled wheel outside the source tree.

Install the wheel in a clean venv with its declared dependencies, then run this
script from a separate directory. The optional corpus is read-only test input.
No engine, model or runtime is downloaded by this probe.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
from importlib.metadata import version
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sample_pdf():
    """One page of prose and a colored vector shape, using a standard PDF font."""
    lines = [f'BT /F1 11 Tf 40 {760 - 18 * i} Td (Line {i:02d} preserves independent PDF text.) Tj ET'
             for i in range(10)]
    stream = ('\n'.join(lines) + '\n0 0 1 rg 40 400 120 80 re f').encode('ascii')
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] '
               b'/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
               b'<< /Length %d >>\nstream\n%s\nendstream' % (len(stream), stream)]
    output, offsets = bytearray(b'%PDF-1.4\n'), []
    for i, body in enumerate(objects, 1):
        offsets.append(len(output))
        output += b'%d 0 obj\n%s\nendobj\n' % (i, body)
    start = len(output)
    output += b'xref\n0 6\n0000000000 65535 f \n'
    output += b''.join(b'%010d 00000 n \n' % offset for offset in offsets)
    output += b'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % start
    return bytes(output)


def native_cases(sp, corpus):
    settings = sp.Settings(ocr='off')
    cases = [('samsung-korean.pdf', 56,
              '488884ff61339ada35db6dd3c70316ee106d0d315aeac99bdf132474a88baca0'),
             ('irs-1040-2025.pdf', 1,
              '3d31c226df0d189ced80e039d01cf0f8820c1019681a0f0ca6264de277b7e982')]
    records = {}
    for filename, number, expected_hash in cases:
        path = corpus / 'web-real-corpus' / filename
        assert digest(path.read_bytes()) == expected_hash, filename
        with sp.open(path, settings=settings) as document:
            page = document[number - 1]
            result = page.extract()
            words = page.get_text('words')
            tables = page.find_tables()
            if filename.startswith('samsung'):
                assert len(tables) == 4
                blocks = [block for block in result.blocks if block.type == 'table']
                assert '지역별 매출' in blocks[2].content and '경제 가치 분배' in blocks[3].content
                assert all(table.cells for table in tables)
            else:
                text = result.text
                assert text.index('Tax-exempt interest') < text.index('Taxable interest') < text.index('Qualified dividends')
                assert 'Attach Form(s) W-2 here.' in text
            payload = {'result': result.to_dict(), 'words': words, 'tables': [table.rows for table in tables]}
            records[filename] = digest(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode())
    return records


def ocr_cases(sp, corpus):
    from sailing_pdf import _ocr, _ocr_runtime
    assert shutil.which('tesseract') is None, 'unexpected system OCR executable'
    cases = [('web-real-corpus/nist-handbook.pdf', 41, 'eng', 'journals',
              '2274bff0b4707f762948f5277eeb2bc2c008f60d66421dd38209bdd1e72fbf41'),
             ('real-docs/krihs-202505.pdf', 7, 'kor+eng', '조사방법',
              'a38cec21fe94208e6653ae6d97b08582e51461432015a73fa3551107b7021eef')]
    result = {}
    for filename, number, language, phrase, source_hash in cases:
        assert digest((corpus/filename).read_bytes()) == source_hash
        calls = []
        original = _ocr.run_bounded

        def checked(command, payload, **kwargs):
            assert command[:2] == [sys.executable, str(Path(_ocr.__file__).with_name('_tesseract.py'))]
            code, output = original(command, payload, **kwargs)
            calls.append({'code': code, 'input_sha256': digest(payload), 'tsv_sha256': digest(output)})
            return code, output

        _ocr.run_bounded = checked
        try:
            with sp.open(corpus / filename, settings=sp.Settings(
                    ocr='force', ocr_languages=language, ocr_refine=False, ocr_timeout=120)) as doc:
                page = doc[number - 1].extract()
            assert phrase in ''.join(page.text.split()).casefold(), page.diagnostics
            assert calls and all(call['code'] == 0 for call in calls)
            assert 'ocr_runtime_fallback' not in page.diagnostics.warnings
            assert not _ocr_runtime._native_unavailable
            result[language] = {'calls': calls, 'text_sha256': digest(page.text.encode()),
                                'warnings': page.diagnostics.warnings}
        finally:
            _ocr.run_bounded = original
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--corpus', type=Path)
    parser.add_argument('--ocr', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    assert sys.platform == 'linux'
    assert importlib.util.find_spec('pypdfium2') is None, 'fallback must be absent'
    import sailing_pdf as sp
    from sailing_pdf import _engine, paper_columnfix as core
    package = Path(sp.__file__).resolve()
    assert package.is_relative_to(Path(sys.prefix).resolve()), package
    info = sp.engine_info()
    assert info['bundled_engine'] and info['native_core'] and info['text_only_parsing'], info
    binary = package.parent / '_pdfium/_raw/libsailing_pdfium.so'
    assert binary.is_file() and Path(core._native.__file__).suffix == '.so'
    assert getattr(_engine.LIBRARY, 'FPDF_SetTextOnlyParsing')
    maps = Path('/proc/self/maps').read_text()
    assert str(binary) in maps, 'loaded engine is not the installed wheel binary'
    report = {'python': platform.python_version(), 'architecture': platform.machine(),
              'engine': info, 'package': str(package), 'engine_sha256': digest(binary.read_bytes()),
              'native_core_sha256': digest(Path(core._native.__file__).read_bytes()),
              'dependencies': {name: version(name) for name in ('Pillow', 'tesserocr')},
              'models_sha256': {language: digest((package.parent/'tessdata'/f'{language}.traineddata').read_bytes())
                                for language in ('eng', 'kor')}, 'checks': {}}
    sample = sample_pdf()
    with tempfile.TemporaryDirectory(prefix='bundled-probe-') as folder:
        source = Path(folder) / 'sample.pdf'
        source.write_bytes(sample)
        switch = core._text_only_switch()
        calls = []

        def counted(enabled):
            calls.append(bool(enabled))
            switch(enabled)

        core._SWITCH[0] = counted
        try:
            analysis = sp.analyze_pdf(sample, sp.Settings(ocr='off'))
        finally:
            core._SWITCH[0] = switch
        assert any(calls) and 'Line 00' in analysis[0].markdown
        with sp.open(sample, settings=sp.Settings(ocr='off')) as doc:
            # Exercise a text-only page load before the full rendering path.
            assert doc[0].rect.width == 600
            extracted = doc.extract(tables=False, render_pages=False, extract_images=False)
            assert 'Line 09' in extracted.text
            with doc[0].get_pixmap(dpi=72) as pixmap:
                with pixmap.to_pil() as image:
                    assert image.size == (600, 800) and image.getpixel((80, 350))[:3] == (0, 0, 255)
                    report['checks']['render_sha256'] = digest(image.tobytes())
        isolated = sp.extract(source, settings=sp.Settings(ocr='off'), isolated=True)
        assert isolated.pages[0].text == extracted.pages[0].text
        command = [sys.executable, '-m', 'sailing_pdf', str(source), '--ocr', 'off',
                   '--isolated', '--format', 'json']
        process = subprocess.run(command, capture_output=True, check=True, timeout=120)
        cli = json.loads(process.stdout)
        assert cli['engine_version'] == info['engine'] and 'Line 09' in cli['pages'][0]['blocks'][-1]['content']
        report['checks'].update(text_only_enabled=sum(calls), isolation=True, cli=True)
    if args.corpus:
        report['native_cases'] = native_cases(sp, args.corpus)
    if args.ocr:
        assert args.corpus
        report['ocr'] = ocr_cases(sp, args.corpus)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True))


if __name__ == '__main__':
    main()
