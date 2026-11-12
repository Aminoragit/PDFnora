# SPDX-License-Identifier: Apache-2.0
"""Regressions on hash-pinned, unmodified web documents; no synthetic PDFs."""
from __future__ import annotations

import hashlib
import csv
import io
import json
from pathlib import Path

import pytest

import sailing_pdf
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


def real_pdf(identifier):
    sources = [item for manifest in ('web-real-corpus.json', 'web-real-forms-corpus.json', 'web-real-xfa-corpus.json')
               for item in json.loads((ROOT / 'docs' / manifest).read_text(encoding='utf-8'))['sources']]
    source = next(item for item in sources if item['id'] == identifier)
    path = cached('web-real-corpus', source['filename'])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source['sha256']
    return path


@pytest.fixture
def published_vertical_unit_source():
    with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document[37]
        page.extract()
        glyphs, chars = page._memo['prepared']
        axis = [g for g in glyphs if not g.upright and 65 < g.x0 < 85 and 150 < g.cy < 330]
    assert axis and any(g.index == 456 and g.char == '2' for g in axis)
    return axis, chars


@pytest.mark.parametrize('defect', ['none', 'visible_intervening_text', 'unknown_control', 'full_size_digit',
                                   'large_distance', 'wrong_direction', 'short_source', 'source_gap_limit', 'budget'])
def test_published_vertical_unit_subscript_requires_blank_source_gap_and_continuous_geometry(published_vertical_unit_source, defect):
    from collections import Counter
    from sailing_pdf.paper_columnfix import Glyph, _side_paragraphs
    glyphs, chars = published_vertical_unit_source
    if defect in ('visible_intervening_text', 'unknown_control'):
        chars = list(chars)
        chars[437] = 'X' if defect == 'visible_intervening_text' else '\x16'
    elif defect in ('full_size_digit', 'large_distance', 'wrong_direction'):
        revised = []
        for g in glyphs:
            if g.index == 456:
                revised.append(Glyph(g.index, g.char, g.x0,
                                     g.y0 + (100 if defect == 'large_distance' else 8 if defect == 'wrong_direction' else 0),
                                     g.x0 + 9.3 if defect == 'full_size_digit' else g.x1,
                                     g.y1 + (100 if defect == 'large_distance' else 8 if defect == 'wrong_direction' else 0),
                                     g.upright))
            else:
                revised.append(g)
        glyphs = revised
    elif defect == 'short_source':
        chars = chars[:450]
    elif defect == 'source_gap_limit':
        chars = [*chars[:456], *([''] * 128), *chars[456:]]
        glyphs = [Glyph(g.index + 128 if g.index >= 456 else g.index, g.char,
                        g.x0, g.y0, g.x1, g.y1, g.upright) for g in glyphs]
    work = {}
    paragraphs = _side_paragraphs(glyphs, chars, _bridge_budget=0 if defect == 'budget' else 65536, _work=work)
    if defect == 'none':
        assert len(paragraphs) == 1
    else:
        assert len(paragraphs) >= 2
    assert work['joined'] == (1 if defect == 'none' else 0)
    assert 0 <= work['spent'] <= work['limit']
    actual = [g for p in paragraphs for line in p.lines for group in line._groups for g in group]
    assert Counter(g.index for g in actual) == Counter(g.index for g in glyphs)
    if defect == 'none':
        assert paragraphs[0].text == 'Gigatons of CO2-equivalent emissions (GtCO2-eq/yr)'
        assert work['spent'] == 26
    elif defect == 'budget':
        assert work['limited']


def test_published_vertical_unit_join_preserves_native_and_public_payloads(monkeypatch):
    from collections import Counter
    from sailing_pdf import _ocr
    from sailing_pdf.paper_columnfix import analyze_page
    monkeypatch.setattr(_ocr, 'run_bounded', lambda *a, **k: pytest.fail('native vertical unit started OCR'))
    with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document[37]
        result = page.extract()
        body = ''.join(result.text.split())
        words = page.get_text('words')
        assert body == ''.join(''.join(w[4] for w in words).split())
        assert any(w[4] == 'CO2-equivalent' for w in words)
        assert len(body) == 1459
        native = document._load(37)
        try:
            assert analyze_page(native, 38, document.settings).markdown == result.text
        finally:
            native.close()
        before = json.loads((ROOT/'docs/web-real-panel-zones-sample.json').read_text(encoding='utf-8'))['cases'][0]['runs'][1]
        assert before['characters'] == len(body)
        assert hashlib.sha256(json.dumps(sorted(Counter(body).items()), ensure_ascii=False,
                                         sort_keys=True).encode()).hexdigest() == before['counter_sha256']


def test_published_control_mapped_ligature_needs_pixels_and_keeps_source_coordinates():
    from sailing_pdf.paper_columnfix import _characters
    from sailing_pdf import _native_mapping
    with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr='auto')) as document:
        native = document._load(37)
        try:
            original = _characters(native, document.settings)
            assert original[1][1385] == '\x16' and 1385 not in {g.index for g in original[0]}
            page = native.get_textpage()
            try:
                candidates = _native_mapping._missing_candidates(native, page.raw, *original)
            finally:
                page.close()
            candidate = next(g for g in candidates if g.index == 1385)
        finally:
            native.close()
        page = document[37]
        result = page.extract()
        words = page.get_text('words')
        revised = next(g for g in page._memo['prepared'][0] if g.index == 1385)
        assert revised.char == 'ff' and revised.bbox == candidate.bbox
        assert page._memo['native_mapping_work']['objects'] == 1
        assert page._memo['native_mapping_work']['frames'] == 2
        assert 'native_mapping_refined' in result.diagnostics.warnings
        assert any(w[4] == 'different' and 486 < w[0] < 487 and 510 < w[2] < 511 for w in words)
        assert any(b.source == 'hybrid' and 'different' in b.content for b in result.blocks)
        assert ''.join(result.text.split()) == ''.join(''.join(w[4] for w in words).split())
        assert not any('\x16' in w[4] for w in words)


@pytest.mark.parametrize('defect', ['low_confidence', 'one_variant', 'neighbor_changed', 'no_ink', 'pixels', 'timeout'])
def test_published_control_mapping_failure_never_inserts_unconfirmed_characters(monkeypatch, defect):
    from sailing_pdf import _process, _native_mapping
    run = _process.run_bounded
    if defect == 'no_ink':
        image = _native_mapping._object_ink
        def blank(*a, **k):
            result = image(*a, **k)
            if result is not None and result is not False:
                result.paste(255, (0, 0, result.width, result.height))
            return result
        monkeypatch.setattr(_native_mapping, '_object_ink', blank)
        def forbidden(*a, **k):
            pytest.fail('a blank missing-glyph region must not start OCR')
        monkeypatch.setattr(_process, 'run_bounded', forbidden)
    elif defect == 'timeout':
        def timed_out(*a, **k):
            raise TimeoutError
        monkeypatch.setattr(_process, 'run_bounded', timed_out)
    elif defect not in ('pixels',):
        def altered(*a, **k):
            code, data = run(*a, **k)
            reader = csv.DictReader(io.StringIO(data.decode('utf-8-sig')), delimiter='\t')
            fields, rows = reader.fieldnames, list(reader)
            for row in rows:
                if row.get('text') == 'different':
                    if defect == 'low_confidence':
                        row['conf'] = '92'
                    elif defect == 'one_variant' and int(row['page_num']) % 2:
                        row['text'] = 'difflrent'
                if row.get('text') == 'these' and defect == 'neighbor_changed':
                    row['text'] = 'those'
            stream = io.StringIO()
            writer = csv.DictWriter(stream, fieldnames=fields, delimiter='\t', quoting=csv.QUOTE_NONE)
            writer.writeheader()
            writer.writerows(rows)
            return code, stream.getvalue().encode()
        monkeypatch.setattr(_process, 'run_bounded', altered)
    settings = sailing_pdf.Settings(max_ocr_pixels=1 if defect == 'pixels' else 40_000_000)
    with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=settings) as document:
        page = document[37]
        result = page.extract()
        assert 'di erent' in result.text
        assert 1385 not in {g.index for g in page._memo['prepared'][0]}
        assert not page._memo.get('native_mapping_indices')


@pytest.mark.parametrize('mode', ['off', 'refine_disabled', 'no_english'])
def test_published_control_mapping_opt_out_does_not_start_ocr(monkeypatch, mode):
    from sailing_pdf import _process, _ocr
    def forbidden(*a, **k):
        pytest.fail('disabled native mapping started OCR')
    monkeypatch.setattr(_process, 'run_bounded', forbidden)
    monkeypatch.setattr(_ocr, 'run_bounded', forbidden)
    settings = sailing_pdf.Settings(ocr='off' if mode == 'off' else 'auto',
                                    ocr_refine=mode != 'refine_disabled',
                                    ocr_languages='kor' if mode == 'no_english' else 'eng')
    with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=settings) as document:
        page = document[37]
        assert 'di erent' in page.extract().text
        assert not page._memo.get('native_mapping_indices')


@pytest.mark.parametrize(('native', 'recognized', 'expected'), [
    ('le\x16t', 'left', {2:'f'}), ('di\x16erent', 'different', {2:'ff'}),
    ('a\x16n', 'affin', {1:'ffi'}), ('OpFcal', 'Optical', {2:'ti'}),
    ('a\x16b\x17c', 'axbybzc', None), ('di\x16erent', 'differents', None),
])
def test_native_mapping_alignment_keeps_all_context_and_rejects_ambiguous_expansions(native, recognized, expected):
    from types import SimpleNamespace
    from sailing_pdf._native_mapping import _expansions
    assert _expansions(native, [SimpleNamespace(text=recognized, confidence=99)]) == expected


@pytest.mark.parametrize('reader', ['native', 'python'])
@pytest.mark.parametrize('defect', ['top_count', 'nested_count', 'negative_top', 'negative_nested', 'cycle', 'shared_budget'])
def test_published_vector_walk_bounds_all_objects_before_child_fetch(monkeypatch, reader, defect):
    import ctypes
    from sailing_pdf import tables
    from sailing_pdf.paper_columnfix import visible_matrix
    if reader == 'native' and tables._native is None:
        pytest.skip('native core not built')
    raw = tables.pdfium_raw
    original = {name: getattr(raw, name) for name in ('FPDFPage_CountObjects', 'FPDFPage_GetObject',
                'FPDFFormObj_CountObjects', 'FPDFFormObj_GetObject')}
    counts = dict(page_get=0, form_count=0, form_get=0)
    with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document._load(37)
        try:
            root_count = original['FPDFPage_CountObjects'](page.raw)
            assert root_count > 1
            if defect == 'shared_budget':
                monkeypatch.setattr(tables, 'MAX_PAGE_OBJECTS', root_count + 2)

            @ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p)
            def page_count(owner):
                if defect == 'top_count':
                    return 2_000_000_000
                if defect == 'negative_top':
                    return -1
                return root_count

            @ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int)
            def page_get(owner, index):
                counts['page_get'] += 1
                pointer = ctypes.cast(owner, original['FPDFPage_GetObject'].argtypes[0])
                return ctypes.cast(original['FPDFPage_GetObject'](pointer, index), ctypes.c_void_p).value

            @ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p)
            def form_count(owner):
                counts['form_count'] += 1
                return (-1 if defect == 'negative_nested' else 2_000_000_000 if defect == 'nested_count'
                        else 2 if defect == 'shared_budget' else 1)

            @ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong)
            def form_get(owner, index):
                counts['form_get'] += 1
                return None if defect == 'shared_budget' else owner

            for name, function in [('FPDFPage_CountObjects', page_count), ('FPDFPage_GetObject', page_get),
                                   ('FPDFFormObj_CountObjects', form_count), ('FPDFFormObj_GetObject', form_get)]:
                typed = ctypes.CFUNCTYPE(original[name].restype, *original[name].argtypes)(
                    ctypes.cast(function, ctypes.c_void_p).value)
                monkeypatch.setattr(raw, name, typed)
            result = tables.ruling_edges(page) if reader == 'native' else tables._python_ruling_edges(page, visible_matrix(page))
            assert result == ([], [], True)
            if defect in ('top_count', 'negative_top'):
                assert counts == dict(page_get=0, form_count=0, form_get=0)
            elif defect in ('nested_count', 'negative_nested'):
                assert counts['form_count'] == 1 and counts['form_get'] == 0
            elif defect == 'cycle':
                assert counts['form_count'] == counts['form_get'] == 15
            else:
                assert counts['form_count'] == 2 and counts['form_get'] == 2
        finally:
            page.close()


@pytest.mark.parametrize('limit_mode', ['exact', 'one_less'])
def test_published_vector_walk_exact_total_object_limit_includes_nested_forms(monkeypatch, limit_mode):
    from sailing_pdf import tables
    from sailing_pdf.paper_columnfix import visible_matrix
    with sailing_pdf.open(real_pdf('irs-1040-2025'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document._load(0)
        try:
            raw = tables.pdfium_raw
            total, pending = 0, [(page.raw, False)]
            while pending:
                parent, form = pending.pop()
                count = raw.FPDFFormObj_CountObjects(parent) if form else raw.FPDFPage_CountObjects(parent)
                total += count
                assert total <= 100000
                for i in range(count):
                    obj = raw.FPDFFormObj_GetObject(parent, i) if form else raw.FPDFPage_GetObject(parent, i)
                    if raw.FPDFPageObj_GetType(obj) == raw.FPDF_PAGEOBJ_FORM and tables._matrix(obj) is not None:
                        pending.append((obj, True))
            baseline = tables.ruling_edges(page)
            assert baseline[0] and baseline[1] and not baseline[2]
            monkeypatch.setattr(tables, 'MAX_PAGE_OBJECTS', total if limit_mode == 'exact' else total - 1)
            native = tables.ruling_edges(page)
            python = tables._python_ruling_edges(page, visible_matrix(page))
            assert native == python
            assert native == (baseline if limit_mode == 'exact' else ([], [], True))
        finally:
            page.close()


def test_published_vector_object_limit_reports_table_failure_and_keeps_all_source_text(monkeypatch):
    from collections import Counter
    from sailing_pdf import tables, _ocr
    def forbidden(*a, **k):
        pytest.fail('object limit must not trigger OCR')
    monkeypatch.setattr(_ocr, 'run_bounded', forbidden)
    counters = []
    for limited in (False, True):
        if limited:
            monkeypatch.setattr(tables, 'MAX_PAGE_OBJECTS', 0)
        with sailing_pdf.open(real_pdf('irs-1040-2025'), settings=sailing_pdf.Settings(ocr='off')) as document:
            page = document[0]
            result = page.extract()
            body = ''.join(''.join(w[4] for w in page.get_text('words')).split())
            counters.append(Counter(body))
            if limited:
                assert not page.find_tables()
                assert 'vector_graphics_too_complex_for_tables' in result.diagnostics.warnings
                with pytest.raises(ValueError, match='vector_graphics_too_complex_for_tables'):
                    page.find_tables(strict=True)
            else:
                assert page.find_tables()
    assert counters[0] == counters[1]


@pytest.mark.parametrize('mode', ['off', 'auto', 'force'])
@pytest.mark.parametrize('tables_first', [False, True])
def test_published_full_xfa_preserves_fallback_but_never_claims_form_body_or_runs_ocr(monkeypatch, mode, tables_first):
    from sailing_pdf import _ocr
    from sailing_pdf._engine import pdfium_raw
    from sailing_pdf.paper_columnfix import analyze_page
    def forbidden(*a, **k):
        pytest.fail('full XFA must not OCR the fallback or execute its form layout')
    monkeypatch.setattr(_ocr, 'run_bounded', forbidden)
    monkeypatch.setattr(pdfium_raw, 'FPDF_LoadXFA', forbidden)
    path = real_pdf('ircc-imm5257e')
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr=mode)) as document:
        page = document[0]
        if tables_first:
            assert page.find_tables().warnings == ('xfa_dynamic_content_not_extracted',)
        result = page.extract()
        assert result.diagnostics.kind == 'unsupported_xfa'
        assert result.diagnostics.confidence == 0
        assert result.diagnostics.warnings == ('xfa_dynamic_content_not_extracted',)
        assert result.text.startswith('Please wait...') and len(result.text) == 680
        assert ''.join(result.text.split()) == ''.join(''.join(w[4] for w in page.get_text('words')).split())
        assert page.get_text('dict')['diagnostics']['kind'] == 'unsupported_xfa'
        assert not page.find_tables()
        with pytest.raises(ValueError, match='xfa_dynamic_content_not_extracted'):
            page.find_tables(strict=True)
        native = document._load(0, text_only=True)
        try:
            analysis = analyze_page(native, 1, document.settings)
            assert analysis.kind == 'unsupported_xfa' and analysis.confidence == 0
            assert analysis.markdown == result.text
            assert 'xfa_dynamic_content_not_extracted' in analysis.warnings
        finally:
            native.close()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest


def test_published_xfa_form_type_probe_is_cached_per_document(monkeypatch):
    from sailing_pdf import _form_diagnostics
    query = _form_diagnostics.raw.FPDF_GetFormType
    calls = []
    def traced(handle):
        calls.append(True)
        return query(handle)
    monkeypatch.setattr(_form_diagnostics.raw, 'FPDF_GetFormType', traced)
    with sailing_pdf.open(real_pdf('ircc-imm5257e')) as document:
        for _ in range(3):
            assert _form_diagnostics.full_xfa(document._pdf)
        document[0].extract()
        document[0].find_tables()
    assert len(calls) == 1


@pytest.mark.parametrize('source', ['irs-1040-2025', 'uscis-i9', 'ipcc-synthesis'])
def test_published_static_forms_and_reports_do_not_become_unsupported_xfa(source):
    with sailing_pdf.open(real_pdf(source), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document[0 if source != 'ipcc-synthesis' else 9]
        result = page.extract()
        assert result.diagnostics.kind != 'unsupported_xfa'
        assert 'xfa_dynamic_content_not_extracted' not in result.diagnostics.warnings
        if source != 'ipcc-synthesis':
            assert page.find_tables()


@pytest.mark.parametrize('workers', [1, 2])
def test_published_full_xfa_whole_document_and_isolated_worker_diagnostics(workers):
    result = sailing_pdf.extract(real_pdf('ircc-imm5257e'), workers=workers,
                                 settings=sailing_pdf.Settings(ocr='force'),
                                 render_pages=False, extract_images=False)
    assert len(result.pages) == 1
    assert result.pages[0].diagnostics.kind == 'unsupported_xfa'
    data = json.loads(result.to_json())
    assert 'xfa_dynamic_content_not_extracted' in data['pages'][0]['diagnostics']['warnings']
    assert result.text.startswith('Please wait...')


def test_published_full_xfa_native_document_analysis_reports_static_fallback_only():
    results = sailing_pdf.analyze_pdf(real_pdf('ircc-imm5257e'), settings=sailing_pdf.Settings(ocr='force'))
    assert len(results) == 1 and results[0].kind == 'unsupported_xfa'
    assert results[0].warnings == ('xfa_dynamic_content_not_extracted',)


def test_published_full_xfa_cli_json_exposes_incomplete_dynamic_content():
    import subprocess
    import sys
    process = subprocess.run([sys.executable, '-m', 'sailing_pdf', str(real_pdf('ircc-imm5257e')),
                              '--format', 'json', '--ocr', 'force', '--no-render', '--no-images'],
                             capture_output=True, timeout=20, cwd=ROOT)
    assert process.returncode == 0, process.stderr.decode(errors='replace')
    result = json.loads(process.stdout)
    assert result['pages'][0]['diagnostics']['kind'] == 'unsupported_xfa'
    assert result['pages'][0]['diagnostics']['warnings'] == ['xfa_dynamic_content_not_extracted']


@pytest.mark.parametrize(('source', 'number'), [('irs-1040-2025', i) for i in (1, 2)]
                         + [('uscis-i9', i) for i in (1, 2, 3, 4)])
def test_published_electronic_forms_keep_native_words_cells_and_source_file(monkeypatch, source, number):
    from sailing_pdf import _ocr
    monkeypatch.setattr(_ocr, 'run_bounded', lambda *a, **k: pytest.fail('native form started OCR'))
    path = real_pdf(source)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr_languages='eng')) as document:
        page = document[number - 1]
        result = page.extract()
        words = page.get_text('words')
        payload = ''.join(block.content if block.type == 'text' else
                          ''.join(cell for row in block.rows for cell in row) if block.type == 'table' else ''
                          for block in result.blocks)
        assert ''.join(payload.split()) == ''.join(''.join(word[4] for word in words).split())
        assert all(0 <= word[0] < word[2] <= page.rect.width
                   and 0 <= word[1] < word[3] <= page.rect.height for word in words)
        assert result.text and page.find_tables()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest


@pytest.mark.parametrize(('source', 'number'), [('irs-1040-2025', i) for i in (1, 2)]
                         + [('uscis-i9', i) for i in (1, 2, 3, 4)])
def test_published_form_merged_output_preserves_text_grid_and_real_empty_cells(source, number):
    from html.parser import HTMLParser
    from collections import Counter
    from sailing_pdf.extraction import _table_strings

    class Reader(HTMLParser):
        def __init__(self):
            super().__init__()
            self.rows, self.cells, self.current = 0, [], None

        def handle_starttag(self, tag, attrs):
            if tag == 'tr':
                self.rows += 1
            elif tag == 'td':
                values = dict(attrs)
                self.current = [int(values.get('rowspan', 1)), int(values.get('colspan', 1)), '']

        def handle_data(self, value):
            if self.current is not None:
                self.current[2] += value

        def handle_endtag(self, tag):
            if tag == 'td':
                self.cells.append(self.current)
                self.current = None

    with sailing_pdf.open(real_pdf(source), settings=sailing_pdf.Settings(ocr='off')) as document:
        for table in document[number - 1].find_tables():
            legacy_rows, plain, _ = _table_strings([list(row) for row in table.rows])
            assert legacy_rows == table.rows
            parser = Reader()
            parser.feed(table.markdown)
            assert parser.rows == len(table.rows)
            assert any(rs > 1 or cs > 1 for rs, cs, _ in parser.cells)
            expected = Counter(''.join(''.join(row) for row in table.rows).split())
            actual = Counter(''.join(text for _rs, _cs, text in parser.cells).split())
            assert expected == actual
            assert ''.join(table.content.split()).replace('|', '') == ''.join(plain.split()).replace('|', '')
            assert table.content.count(' | ') < plain.count(' | ')
            # Real blank fields retain their own HTML cells; only covered slots disappear.
            blanks = [cell for cell in table.cells if not cell.text and not any(
                other is not cell and other.bbox.x0 <= cell.bbox.x0 and other.bbox.y0 <= cell.bbox.y0
                and cell.bbox.x1 <= other.bbox.x1 and cell.bbox.y1 <= other.bbox.y1
                for other in table.cells)]
            assert sum(not text for _rs, _cs, text in parser.cells) >= len(blanks)
            assert len(parser.cells) <= len(table.rows) * len(table.rows[0])


@pytest.mark.parametrize('defect', ['negative', 'outside', 'duplicate', 'covered_text'])
def test_published_form_ambiguous_merge_keeps_rectangular_text(defect):
    from sailing_pdf.extraction import _table_strings
    with sailing_pdf.open(real_pdf('irs-1040-2025'), settings=sailing_pdf.Settings(ocr='off')) as document:
        table = document[0].find_tables()[0]
        rows = [list(row) for row in table.rows]
        spans = [(c.row, c.column, c.row_span, c.column_span) for c in table.cells]
        if defect == 'negative':
            spans[0] = (-1, *spans[0][1:])
        elif defect == 'outside':
            spans[0] = (0, 0, len(rows) + 1, 1)
        elif defect == 'duplicate':
            spans.append(spans[0])
        else:
            r, c, _rs, cs = next(s for s in spans if s[3] > 1)
            assert cs > 1 and not rows[r][c + 1]
            rows[r][c + 1] = 'Unproven overlap'
        assert _table_strings(rows, spans=spans) == _table_strings(rows)


def test_published_form_merge_escapes_markup_and_preserves_literal_text():
    from html import escape
    from sailing_pdf.extraction import _table_strings
    with sailing_pdf.open(real_pdf('uscis-i9'), settings=sailing_pdf.Settings(ocr='off')) as document:
        table = document[2].find_tables()[0]
        rows = [list(row) for row in table.rows]
        cell = next(c for c in table.cells if c.text)
        value = cell.text + ' <script>&"literal"</script>'
        rows[cell.row][cell.column] = value
        spans = [(c.row, c.column, c.row_span, c.column_span) for c in table.cells]
        grid, plain, markup = _table_strings(rows, spans=spans)
        assert grid[cell.row][cell.column] == value and value in plain
        assert escape(value) in markup and '<script>' not in markup


@pytest.mark.parametrize('extend', [False, True])
def test_published_dependents_keep_four_headers_and_seven_row_labels(monkeypatch, extend):
    from sailing_pdf import tables
    if not extend:
        monkeypatch.setattr(tables, '_open_outer_edges', lambda h, v, **kwargs: v)
    with sailing_pdf.open(real_pdf('irs-1040-2025'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document[0]
        table = next(t for t in page.find_tables() if 290 < t.bbox.y0 < 300)
        headers = [cell.text for cell in table.cells if cell.row == 0 and cell.text]
        assert headers == [f'Dependent {i}' for i in range(1, 5 if extend else 4)]
        labels = ['(1) First name', '(2) Last name', '(3) SSN', '(4) Relationship',
                  '(5) Check if lived with you more than half of 2025', '(6) Check if', '(7) Credits']
        if extend:
            assert [next(c.text for c in table.cells if c.row == row and c.column == 0)
                    for row in range(1, 8)] == labels
            assert all(table.content.index('Dependent 4') < table.content.index(label) for label in labels)
            assert table.content.count('Permanently and totally disabled') == 4
            assert table.content.count('Credit for other dependents') == 4
            words = page.get_text('words')
            row_words = [w for w in words if table.bbox.x0 <= w[0] <= table.bbox.x1
                         and table.bbox.y0 <= w[1] <= table.bbox.y1]
            assert sum(w[4] == 'Dependent' for w in row_words) == 4
        else:
            assert all(label not in table.content for label in labels)


@pytest.fixture(scope='module')
def published_open_form_edges():
    from sailing_pdf import tables, _table_backgrounds
    from sailing_pdf.paper_columnfix import _characters, visible_matrix
    with sailing_pdf.open(real_pdf('irs-1040-2025'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document._load(0)
        try:
            glyphs, raw = _characters(page, document.settings)
            h, v, _ = tables.ruling_edges(page)
            h, v = _table_backgrounds.filter_edges(page, glyphs, h, v, visible_matrix(page), page.get_size())
            h, v = tables.merge_edges(h), tables.merge_edges(v)
            band = [edge for edge in h if 308 < edge[0] < 424 and 92 < edge[1] < 94 and edge[2] > 575]
            assert len(band) >= 5
            from sailing_pdf._native_table_sides import support
            return band, v, support((glyphs, raw))
        finally:
            page.close()


@pytest.mark.parametrize('defect', ['none', 'few_rows', 'one_divider', 'broken_dividers', 'unaligned', 'budget'])
def test_published_open_form_sides_require_repeated_rows_and_complete_dividers(published_open_form_edges, defect):
    from sailing_pdf import tables
    h, v, support = published_open_form_edges
    top, bottom = min(e[0] for e in h), max(e[0] for e in h)
    if defect == 'few_rows':
        h = h[:4]
    elif defect == 'one_divider':
        v = [edge for edge in v if edge[0] < 96 or edge[0] > 573 or 143 < edge[0] < 145]
    elif defect == 'broken_dividers':
        v = [edge for edge in v if not (96 < edge[0] < 573 and edge[1] < top + 3 and edge[2] > bottom - 3)]
    elif defect == 'unaligned':
        h = [(y, left, right + i * 10) for i, (y, left, right) in enumerate(h)]
    if defect == 'budget':
        with pytest.raises(tables.TooComplex):
            tables._open_outer_edges(h, v, _open=True, _budget=0, _support=support)
        return
    result = tables._open_outer_edges(h, v, _open=True, _support=support)
    inferred = [edge for edge in result if 90 < edge[0] < 96 and edge[1] <= top + 3 and edge[2] >= bottom - 3]
    assert bool(inferred) == (defect == 'none')


@pytest.mark.parametrize(('source', 'number'), [('ipcc-synthesis', p) for p in (33, 38, 91, 92, 96)]
                         + [('samsung-korean', p) for p in (9, 10)])
def test_published_chart_grids_and_other_tables_keep_prior_word_sequence_without_cell_evidence(monkeypatch, source, number):
    from sailing_pdf import _native_overprints, _native_grid_words
    # Isolate side inference from the separately verified removal of invisible
    # source lines. The historical hash includes those invisible chart labels.
    monkeypatch.setattr(_native_overprints, 'hidden', lambda *a: set())
    monkeypatch.setattr(_native_grid_words, 'rejector', lambda *a, **k: None)
    reference = json.loads((ROOT / 'docs/web-real-words-merged-all.json').read_text(encoding='utf-8'))
    prior = next(s for s in reference['sources'] if s['source'] == source)['pages'][number - 1]
    # Re-pinned by the row-order fix: rows of these pages now read left to right (side-by-
    # side panel titles and axis labels, a footnote beside a table row; checked on the
    # renders, docs/row-order-fix-2026-11-11.md). The characters are the same.
    repinned = {
        ('ipcc-synthesis', 33): '19f53f5fa49ce8c6b2acfe31ccbf39aaf71d061a90a8923d5f809095dc4818b3',
        ('ipcc-synthesis', 96): 'd4ff236def99e5a029b7c0f5316428487e9a5e1306c3ec94ca5fb80a621463ab',
        ('samsung-korean', 10): '0b620a2c946ba2ec4dd9467049709fb523fe8a287014c12b9f2e105d4fe55238',
    }
    # These four 2026-10-30 pins predate later, separately tested native repairs and
    # already failed at commit 3983b65. With mapping refinement, inline scripts,
    # visibility and the row-order fix switched off, ipcc-38 reproduces its pin exactly;
    # the shared-origin ligature-piece rule removed ipcc-91/92's old overlapping_text
    # warning. The characters match PyMuPDF's words up to expanded ligatures (ﬁ -> fi)
    # and removed duplicate labels (docs/test-failures-2026-11-11.md).
    updated = {
        ('ipcc-synthesis', 38): ('0b50b6f9f98ea3c8619276f83d942c902e788f3c40742bfb94ccd051442772e6', 1554),
        ('ipcc-synthesis', 91): ('51a75089edd1e6ebb62fc2265ff7220ee1241ab52a5068c57631ea2c921e3967', 2466),
        ('ipcc-synthesis', 92): ('de59cb50c080cf4e4e61148428a72e781ecea6d2dffb33da5024332d32e49011', 4906),
        ('samsung-korean', 9): ('2824c91b859d34a7bc61455304e05822c892effb9ebec8e66988a31db9c7ae6a', 2044),
    }
    # On p33 and p38, the gutter pass completes chart panels and their text before
    # the neighboring panels. The original ink and pin changes are in the re-audit.
    from sailing_pdf import _native_table_sides
    support = _native_table_sides.support
    runs = []
    for side_inference in (True, False):
        monkeypatch.setattr(_native_table_sides, 'support', support if side_inference else lambda *a: None)
        with sailing_pdf.open(real_pdf(source), settings=sailing_pdf.Settings(
                ocr_languages='kor+eng' if source == 'samsung-korean' else 'eng')) as document:
            words = document[number - 1].get_text('words')
            runs.append(''.join(''.join(word[4] for word in words).split()))
    actual = runs[0]
    # Without cell evidence, side inference leaves the word sequence as it was.
    assert runs[1] == actual
    if (source, number) in repinned:
        assert len(actual) == prior['word_chars']
    if (source, number) in updated:
        expected, characters = updated[(source, number)]
        assert len(actual) == characters
    else:
        expected = repinned.get((source, number), prior['word_sha256'])
    assert hashlib.sha256(actual.encode()).hexdigest() == expected


@pytest.mark.parametrize(('number', 'expected', 'old_tables', 'new_tables'), [
    (38, ('global', 'greenhouse', 'Implemented', 'Nationally', 'Determined', 'Contributions',
          'comparison', 'IMP-Neg', 'IMP-GS', 'IMP-Ren', 'IMP-LD', 'IMP-SP'), 2, 0),
    (99, ('indicates', 'maximum', 'emissions', 'within', 'chance'), 1, 0),
])
def test_published_plot_grids_keep_whole_words_and_all_characters(monkeypatch, number, expected, old_tables, new_tables):
    from collections import Counter
    from sailing_pdf import _native_grid_words, _ocr
    monkeypatch.setattr(_ocr, 'run_bounded', lambda *a, **k: pytest.fail('native plot started OCR'))
    rejector = _native_grid_words.rejector
    runs = []
    for enabled in (False, True):
        monkeypatch.setattr(_native_grid_words, 'rejector', rejector if enabled else lambda *a, **k: None)
        with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr='off')) as document:
            page = document[number - 1]
            result = page.extract()
            words = page.get_text('words')
            body = ''.join(''.join(w[4] for w in words).split())
            payload = ''.join(b.content if b.type == 'text' else ''.join(c for row in b.rows for c in row)
                              if b.type == 'table' else '' for b in result.blocks)
            assert ''.join(payload.split()) == body
            runs.append((Counter(body), {w[4].strip('(),.') for w in words}, len(page.find_tables())))
            assert ('native_grid_crosses_words' in result.diagnostics.warnings) == enabled
    assert runs[0][0] == runs[1][0]
    assert not set(expected) <= runs[0][1]
    assert set(expected) <= runs[1][1]
    assert runs[0][2] == old_tables and runs[1][2] == new_tables


@pytest.fixture
def published_plot_grid_ownership(monkeypatch):
    from sailing_pdf import _native_grid_words, tables
    from sailing_pdf.extraction import upright_lines
    with monkeypatch.context() as control:
        control.setattr(_native_grid_words, 'rejector', lambda *a, **k: None)
        with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr='off')) as document:
            page = document[37]
            grid = page.find_tables()[0]
            prepared = page._memo['prepared']
            lines = upright_lines(prepared, document.settings, page._memo)[2]
            native = document._load(37)
            try:
                _, vertical, _ = tables.ruling_edges(native)
            finally:
                native.close()
            owners = {}
            tables.cell_rows([(c.bbox.x0, c.bbox.y0, c.bbox.x1, c.bbox.y1) for c in grid.cells],
                             *prepared, owners=owners)
    return prepared, lines, vertical, owners


@pytest.mark.parametrize('defect', ['none', 'missing', 'glyph_limit', 'vertical_limit', 'no_strokes', 'short_strokes',
                                   'one_seam', 'one_row', 'merged_cell', 'partial_word', 'source_gap', 'source_missing',
                                   'source_alias', 'source_separator', 'budget'])
def test_published_plot_rejection_requires_multiple_rows_physical_rules_and_exact_owners(published_plot_grid_ownership, defect):
    from sailing_pdf import _native_grid_words
    prepared, lines, vertical, owners = published_plot_grid_ownership
    warnings = []
    if defect == 'missing':
        prepared = None
    elif defect == 'glyph_limit':
        prepared = ([prepared[0][0]] * 20001, prepared[1])
    elif defect == 'vertical_limit':
        vertical = [vertical[0]] * 2001
    elif defect == 'no_strokes':
        vertical = []
    elif defect == 'short_strokes':
        vertical = [(x, y0, y0 + .1) for x, y0, _ in vertical]
    elif defect == 'one_seam':
        vertical = [edge for edge in vertical if 189 < edge[0] < 190]
    elif defect == 'one_row':
        lines = [line for line in lines if 134 < line.y < 137]
    elif defect == 'merged_cell':
        owners = {(0, 0): [g for group in owners.values() for g in group]}
    elif defect == 'partial_word':
        starts = {group[0].index for line in lines for group in line._groups if group}
        owners = {key: [g for g in group if g.index not in starts] for key, group in owners.items()}
    elif defect == 'source_missing':
        prepared = (prepared[0], [])
    elif defect in ('source_gap', 'source_alias', 'source_separator'):
        from dataclasses import replace
        from sailing_pdf.paper_columnfix import Glyph
        # Change source-array provenance only. Keep the original physical words,
        # strokes and cell membership, so geometry alone would reject the grid.
        stride = 10 if defect == 'source_gap' else 2
        revised = {g.index: Glyph(g.index * stride, g.char, g.x0, g.y0, g.x1, g.y1, g.upright)
                   for g in prepared[0]}
        raw = ['' if defect == 'source_alias' else ' '] * (len(prepared[1]) * stride)
        for g in revised.values():
            raw[g.index] = g.char
        prepared = (list(revised.values()), raw)
        lines = [replace(line, _groups=tuple(tuple(revised[g.index] for g in group) for group in line._groups))
                 for line in lines]
        owners = {key: [revised[g.index] for g in group] for key, group in owners.items()}
    work = {}
    reject = _native_grid_words.rejector(prepared, lines, vertical, warnings,
                                        limit=0 if defect == 'budget' else 250000, _work=work)
    assert bool(reject is not None and reject(owners)) == (defect in ('none', 'source_alias'))
    assert 0 <= work['spent'] <= work['limit']
    if defect == 'budget':
        assert warnings == ['native_grid_word_limit_exceeded']


def test_published_plot_ownership_budget_keeps_existing_cells_without_mutating_members(published_plot_grid_ownership):
    from sailing_pdf import _native_grid_words
    prepared, lines, vertical, owners = published_plot_grid_ownership
    work = {}
    assert _native_grid_words.rejector(prepared, lines, vertical, [], _work=work) is not None
    limit = work['spent']
    warnings, limited = [], {}
    reject = _native_grid_words.rejector(prepared, lines, vertical, warnings, limit=limit, _work=limited)
    assert reject is not None
    original = {key: tuple(g.index for g in group) for key, group in owners.items()}
    assert not reject(owners)
    assert warnings == ['native_grid_word_limit_exceeded'] and limited['spent'] <= limit
    assert original == {key: tuple(g.index for g in group) for key, group in owners.items()}


@pytest.fixture
def published_vertical_plot_ownership(monkeypatch):
    from sailing_pdf import _native_grid_words, tables
    from sailing_pdf.extraction import upright_lines
    with monkeypatch.context() as control:
        control.setattr(_native_grid_words, 'rejector', lambda *a, **k: None)
        with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr='off')) as document:
            page = document[37]
            grid = page.find_tables()[-1]
            prepared = page._memo['prepared']
            lines = upright_lines(prepared, document.settings, page._memo)[2]
            native = document._load(37)
            try:
                horizontal, vertical, _ = tables.ruling_edges(native)
            finally:
                native.close()
            owners = {}
            tables.cell_rows([(c.bbox.x0, c.bbox.y0, c.bbox.x1, c.bbox.y1) for c in grid.cells],
                             *prepared, owners=owners)
    return prepared, lines, horizontal, vertical, owners


@pytest.mark.parametrize('defect', ['none', 'no_horizontal', 'missing_ticks', 'nonlinear_ticks', 'no_turned',
                                   'merged', 'few_labels', 'budget'])
def test_published_vertical_plot_needs_split_labels_and_physical_numeric_axis(published_vertical_plot_ownership, defect):
    from sailing_pdf import _native_grid_words
    prepared, lines, horizontal, vertical, owners = published_vertical_plot_ownership
    if defect == 'no_horizontal':
        horizontal = []
    elif defect == 'missing_ticks':
        prepared = (prepared[0], ['X' if c.isdigit() else c for c in prepared[1]])
    elif defect == 'nonlinear_ticks':
        chars = list(prepared[1])
        assert ''.join(chars[200:202]) == '60'
        assert ''.join(chars[190:192]) == '20'
        chars[201] = '5'
        chars[191] = '7'
        prepared = (prepared[0], chars)
    elif defect == 'no_turned':
        prepared = ([g for g in prepared[0] if g.upright], prepared[1])
    elif defect == 'merged':
        owners = {(375, 414): [g for group in owners.values() for g in group]}
    elif defect == 'few_labels':
        # Keep just one source label's glyph ownership. Geometry and ticks are
        # untouched, but a lone rotated table heading cannot reject the table.
        owners = {key: [g for g in group if g.upright or 223 <= g.index <= 229]
                  for key, group in owners.items()}
    warnings, work = [], {}
    guard = _native_grid_words.rejector(prepared, lines, vertical, warnings, horizontal=horizontal,
                                        limit=0 if defect == 'budget' else 250000, _work=work)
    assert bool(guard is not None and guard(owners)) == (defect == 'none')
    assert 0 <= work['spent'] <= work['limit']
    assert ('native_grid_crosses_vertical_labels' in warnings) == (defect == 'none')


def test_published_axis_budget_exhaustion_cannot_fall_back_to_partial_horizontal_evidence(
        monkeypatch, published_vertical_plot_ownership, published_plot_grid_ownership):
    from sailing_pdf import _native_grid_words
    prepared, lines, horizontal, vertical, bar_owners = published_vertical_plot_ownership
    plot_owners = published_plot_grid_ownership[-1]
    owners = {**plot_owners, **bar_owners}
    warnings, work = [], {}
    def exhausted(owners, ticks, rules, consume):
        assert not consume(1_000_000)
        return False
    monkeypatch.setattr(_native_grid_words, '_axis_ticks', exhausted)
    guard = _native_grid_words.rejector(prepared, lines, vertical, warnings, horizontal=horizontal, _work=work)
    assert guard is not None and not guard(owners)
    assert work['limited'] and work['rejected'] == 0
    assert 'native_grid_word_limit_exceeded' in warnings
    assert 'native_grid_crosses_words' not in warnings


@pytest.fixture
def published_lettered_plot_page():
    from sailing_pdf.paper_columnfix import _characters
    from sailing_pdf._native_visibility import filter_glyphs
    with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document._load(37)
        try:
            prepared = filter_glyphs(page, _characters(page, document.settings), document.settings, {})
            yield page, prepared, document.settings
        finally:
            page.close()


def test_published_lettered_plot_partitions_every_glyph_and_keeps_subscripts_with_headings(published_lettered_plot_page):
    from collections import Counter
    from sailing_pdf import _native_plot_panels
    page, (glyphs, chars), settings = published_lettered_plot_page
    lines, paragraphs = _native_plot_panels.layout(page, glyphs, chars, settings)
    actual = [g for line in lines for group in line._groups for g in group]
    assert Counter(g.index for g in glyphs) == Counter(g.index for g in actual)
    headings = [p.text for p in paragraphs if p.text.startswith(tuple(f'{c}) ' for c in 'abcde'))]
    assert len(headings) == 5
    assert [h[:2] for h in headings] == ['a)', 'b)', 'c)', 'd)', 'e)']
    assert 'CO2 emissions' in headings[1] and '(CH4)' in headings[2]
    assert 'CO2 will' in headings[3] and 'CO2, compared' in headings[4]
    texts = [p.text for p in paragraphs]
    b, c, e = [texts.index(headings[i]) for i in (1, 2, 4)]
    assert any('GtCO2/yr' in t for t in texts[b:c])
    assert all(any(label in t for t in texts[e:]) for label in ('IMP-Neg', 'IMP-GS', 'IMP-Ren', 'IMP-LD', 'IMP-SP'))
    assert not any(t == 'n' or t.startswith('Sources et zero') for t in texts)


@pytest.mark.parametrize('defect', ['missing_marker', 'repeated_marker', 'nonconsecutive', 'missing_backgrounds',
                                   'overlapping_backgrounds', 'glyph_limit', 'source_limit', 'sparse_panel'])
def test_published_lettered_plot_requires_complete_nonoverlapping_evidence(monkeypatch, published_lettered_plot_page, defect):
    from sailing_pdf import _native_plot_panels, _native_panels
    from sailing_pdf.paper_columnfix import Box
    page, (glyphs, chars), settings = published_lettered_plot_page
    if defect == 'missing_marker':
        glyphs = [g for g in glyphs if g.index != 617]
    elif defect in ('repeated_marker', 'nonconsecutive'):
        chars = list(chars)
        assert chars[1454] == 'e'
        chars[1454] = 'd' if defect == 'repeated_marker' else 'g'
    elif defect == 'missing_backgrounds':
        monkeypatch.setattr(_native_panels, '_filled_boxes', lambda *a: [])
    elif defect == 'overlapping_backgrounds':
        boxes = _native_panels._filled_boxes(page)
        boxes = [Box(b.x0, b.y0, 380, b.y1) if 381 < b.y0 < 382 else b for b in boxes]
        monkeypatch.setattr(_native_panels, '_filled_boxes', lambda *a: boxes)
    elif defect == 'glyph_limit':
        glyphs = [glyphs[0]] * 20001
    elif defect == 'source_limit':
        chars = [' '] * 100001
    elif defect == 'sparse_panel':
        glyphs = [g for g in glyphs if not (630 < g.cy < 702 and 65 < g.x0 < 340) or g.index == 617]
    assert _native_plot_panels.layout(page, glyphs, chars, settings) is None


@pytest.mark.parametrize('mode', ['off', 'auto'])
def test_published_lettered_panel_order_matches_native_analysis_and_public_words(monkeypatch, mode):
    from collections import Counter
    from sailing_pdf import _native_plot_panels, _ocr, _process
    from sailing_pdf.paper_columnfix import analyze_page
    monkeypatch.setattr(_ocr, 'run_bounded', lambda *a, **k: pytest.fail('native panel order started OCR'))
    monkeypatch.setattr(_process, 'run_bounded', lambda *a, **k: pytest.fail('geometry-only test started OCR'))
    original = _native_plot_panels.layout
    runs = []
    for enabled in (False, True):
        monkeypatch.setattr(_native_plot_panels, 'layout', original if enabled else lambda *a: None)
        # This test isolates geometry from separately tested pixel-based native
        # mapping repairs; native analysis intentionally never invokes OCR.
        with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr=mode, ocr_refine=False)) as document:
            page = document[37]
            result = page.extract()
            body = ''.join(result.text.split())
            words = ''.join(''.join(w[4] for w in page.get_text('words')).split())
            assert body == words
            runs.append(Counter(body))
            if enabled:
                native = document._load(37)
                try:
                    assert analyze_page(native, 38, document.settings).markdown == result.text
                finally:
                    native.close()
                positions = [result.text.index('\n\n' + f'{c}) ') for c in 'abcde']
                assert positions == sorted(positions)
                assert result.diagnostics.kind == 'native_panels'
    assert runs[0] == runs[1]


@pytest.mark.parametrize(('defect', 'expected'), [('none', 2), ('missing_glyph', 1), ('all_upright', 0),
    ('position_jump', 1), ('source_mismatch', 1), ('source_linebreak', 1), ('budget', 0),
    ('glyph_limit', 0), ('source_limit', 0)])
def test_published_curved_source_lines_require_complete_continuous_evidence(published_lettered_plot_page, defect, expected):
    from collections import Counter
    from sailing_pdf import _native_curved_lines
    from sailing_pdf.paper_columnfix import Glyph
    _, (glyphs, chars), _ = published_lettered_plot_page
    if defect == 'missing_glyph':
        glyphs = [g for g in glyphs if g.index != 704]
    elif defect == 'all_upright':
        glyphs = [Glyph(g.index, g.char, g.x0, g.y0, g.x1, g.y1, True) for g in glyphs]
    elif defect == 'position_jump':
        glyphs = [Glyph(g.index, g.char, g.x0+100, g.y0, g.x1+100, g.y1, g.upright)
                  if g.index == 704 else g for g in glyphs]
    elif defect in ('source_mismatch', 'source_linebreak'):
        chars = list(chars)
        assert chars[704] == 'i'
        chars[704] = 'X' if defect == 'source_mismatch' else '\n'
    elif defect == 'glyph_limit':
        glyphs = [glyphs[0]] * 20001
    elif defect == 'source_limit':
        chars = [' '] * 100001
    work = {}
    result = _native_curved_lines.find(glyphs, chars, limit=0 if defect == 'budget' else 200000, _work=work)
    assert len(result) == expected
    assert work['recovered'] == expected and 0 <= work['spent'] <= work['limit']
    actual = [g for p in result for line in p.lines for group in line._groups for g in group]
    assert all(count == 1 for count in Counter(g.index for g in actual).values())
    assert {g.index for g in actual} <= {g.index for g in glyphs}
    if defect == 'none':
        assert [p.text for p in result] == ['Limit warming to 2°C', 'Limit warming to 1.5°C']
    elif defect == 'budget':
        assert work['limited']


def test_published_curved_labels_keep_native_words_coordinates_and_exact_payload(monkeypatch):
    from collections import Counter
    from sailing_pdf import _native_curved_lines, _ocr
    monkeypatch.setattr(_ocr, 'run_bounded', lambda *a, **k: pytest.fail('native curved label started OCR'))
    original = _native_curved_lines.find
    runs = []
    for enabled in (False, True):
        monkeypatch.setattr(_native_curved_lines, 'find', original if enabled else
                            lambda *a, **k: k.get('_work', {}).update(limited=False) or ())
        with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr='off')) as document:
            page = document[37]
            result = page.extract()
            words = page.get_text('words')
            body = ''.join(result.text.split())
            assert body == ''.join(''.join(w[4] for w in words).split())
            runs.append(Counter(body))
            labels = [b for b in result.blocks if b.content in ('Limit warming to 2°C', 'Limit warming to 1.5°C')]
            assert len(labels) == (2 if enabled else 0)
            if enabled:
                assert all(200 < b.rect.x0 < 220 and 260 < b.rect.y0 < 310 for b in labels)
                assert [w[4] for w in words if 230 < (w[0]+w[2])/2 < 265 and 275 < (w[1]+w[3])/2 < 325].count('warming') == 2
                assert 'native_curved_source_lines' in result.diagnostics.warnings
    assert runs[0] == runs[1]


def test_published_curved_retry_budget_is_atomic_even_after_a_valid_line(published_lettered_plot_page):
    from sailing_pdf import _native_curved_lines
    _, (glyphs, chars), _ = published_lettered_plot_page
    full = {}
    assert len(_native_curved_lines.find(glyphs, chars, _work=full)) == 2
    work = {}
    assert _native_curved_lines.find(glyphs, chars, limit=full['spent'] - 1, _work=work) == ()
    assert work['limited'] and work['recovered'] == 0 and work['spent'] <= work['limit']


def test_published_curved_source_lines_work_without_a_lettered_panel(monkeypatch, published_lettered_plot_page):
    from sailing_pdf import _native_plot_panels
    from sailing_pdf.paper_columnfix import analyze_page
    page, (glyphs, chars), settings = published_lettered_plot_page
    monkeypatch.setattr(_native_plot_panels, 'layout', lambda *a: None)
    selected = [g for g in glyphs if 694 <= g.index <= 713]
    result = analyze_page(page, 38, settings, prepared=(selected, chars))
    assert result.markdown == 'Limit warming to 2°C'
    assert 'native_curved_source_lines' in result.warnings


@pytest.fixture
def published_panel_zone_groups(published_lettered_plot_page):
    from sailing_pdf._native_panels import _filled_boxes
    from sailing_pdf.tables import ruling_edges, merge_edges
    page, (glyphs, chars), _ = published_lettered_plot_page
    boxes = _filled_boxes(page)
    main = next(b for b in boxes if 127 < b.y0 < 128 and b.x0 < 100)
    bars = next(b for b in boxes if 374 < b.y0 < 375)
    horizontal, _, _ = ruling_edges(page)
    first = [g for g in glyphs if 69 <= (g.x0+g.x1)/2 < 529 and 127 <= g.cy < 371]
    second = [g for g in glyphs if 342 <= (g.x0+g.x1)/2 < 529 and 374 <= g.cy < 595]
    return glyphs, chars, main, bars, first, second, merge_edges(horizontal)


@pytest.mark.parametrize('defect', ['none', 'missing_source', 'mismatched_source', 'glyph_limit',
                                   'source_limit', 'budget', 'no_rules', 'no_ticks', 'displaced_rules'])
def test_published_panel_zone_split_keeps_source_atoms_and_requires_axis_evidence(published_panel_zone_groups, defect):
    from collections import Counter
    from sailing_pdf import _native_panel_zones
    glyphs, chars, main, bars, first, second, horizontal = published_panel_zone_groups
    if defect == 'missing_source':
        chars = []
    elif defect == 'mismatched_source':
        chars = list(chars)
        chars[704] = 'X'
    elif defect == 'glyph_limit':
        glyphs = [glyphs[0]] * 20001
    elif defect == 'source_limit':
        chars = [' '] * 100001
    elif defect == 'no_rules':
        horizontal = []
    elif defect == 'no_ticks':
        second = [g for g in second if not g.char.isdigit()]
    elif defect == 'displaced_rules':
        horizontal = [(y+300, a, b) for y, a, b in horizontal]
    work = {}
    split = _native_panel_zones.splitter(glyphs, chars, horizontal=horizontal,
                                         limit=0 if defect == 'budget' else 200000, _work=work)
    if defect in ('missing_source', 'mismatched_source', 'glyph_limit', 'source_limit', 'budget'):
        assert split is None
        return
    zones = split(second, bars)
    assert zones is not None
    members = {name: group for name, group in zones}
    assert ('left' in members) == (defect == 'none')
    assert Counter(g.index for g in second) == Counter(g.index for _, group in zones for g in group)
    assert work['spent'] <= work['limit']
    if defect == 'none':
        assert {190, 195, 200} <= {g.index for g in members['left']}
        first_zones = split(first, main)
        assert {name for name, _ in first_zones} == {'left', 'body', 'bottom', 'right'}
        ownership = {g.index: name for name, group in first_zones for g in group}
        import re
        source = ''.join(c if len(c) == 1 else '\0' for c in chars)
        for token in re.finditer(r'[^\s\0]+', source):
            present = [i for i in range(token.start(), token.end()) if i in ownership]
            if present:
                assert len({ownership[i] for i in present}) == 1


def test_published_panel_zone_budget_is_shared_without_mutating_original_members(published_panel_zone_groups):
    from sailing_pdf import _native_panel_zones
    glyphs, chars, main, _, first, _, _ = published_panel_zone_groups
    limit = len(glyphs) + len(chars) + len(first)*3
    work = {}
    split = _native_panel_zones.splitter(glyphs, chars, limit=limit, _work=work)
    original = tuple(g.index for g in first)
    assert split(first, main) is not None
    assert split(first, main) is None
    assert work['limited'] and work['spent'] <= limit
    assert tuple(g.index for g in first) == original


@pytest.mark.parametrize('mode', ['off', 'auto'])
def test_published_panel_explanations_do_not_merge_with_plot_ticks_and_annotations(monkeypatch, mode):
    from collections import Counter
    from sailing_pdf import _native_panel_zones, _ocr, _process
    from sailing_pdf.paper_columnfix import analyze_page
    monkeypatch.setattr(_ocr, 'run_bounded', lambda *a, **k: pytest.fail('native panel zone started OCR'))
    monkeypatch.setattr(_process, 'run_bounded', lambda *a, **k: pytest.fail('geometry-only test started OCR'))
    factory = _native_panel_zones.splitter
    counters = []
    for enabled in (False, True):
        monkeypatch.setattr(_native_panel_zones, 'splitter', factory if enabled else lambda *a, **k: None)
        with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr=mode, ocr_refine=False)) as document:
            page = document[37]
            result = page.extract()
            words = page.get_text('words')
            text = ''.join(result.text.split())
            assert text == ''.join(''.join(w[4] for w in words).split())
            counters.append(Counter(text))
            explanations = [b.content for b in result.blocks if b.content.startswith('Implemented policies result')]
            assert bool(explanations) == enabled
            if enabled:
                assert explanations == ['Implemented policies result in projected emissions that lead to warming of 3.2°C, with a range of 2.2°C to 3.5°C (mediumconfidence)']
                assert any(b.content == '80' for b in result.blocks)
                native = document._load(37)
                try:
                    assert analyze_page(native, 38, document.settings).markdown == result.text
                finally:
                    native.close()
    assert counters[0] == counters[1]


def test_published_panel_zone_limit_retains_original_text_and_reports_fallback(monkeypatch):
    from collections import Counter
    from sailing_pdf import _native_panel_zones
    original = _native_panel_zones.splitter
    counters = []
    for limited in (False, True):
        if limited:
            def exhausted(*a, **k):
                return original(*a, **k, limit=0)
            monkeypatch.setattr(_native_panel_zones, 'splitter', exhausted)
        with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr='off')) as document:
            result = document[37].extract()
            counters.append(Counter(''.join(result.text.split())))
            assert ('native_panel_zone_limit_exceeded' in result.diagnostics.warnings) == limited
    assert counters[0] == counters[1]


def test_published_chart_overprints_require_causal_pixels_and_preserve_visible_copies(monkeypatch):
    from collections import Counter
    from sailing_pdf import _ocr, _native_overprints, _native_visibility
    from sailing_pdf.paper_columnfix import _characters
    monkeypatch.setattr(_ocr, 'run_bounded', lambda *a, **k: pytest.fail('native chart started OCR'))
    with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document._load(37)
        try:
            original = _characters(page, document.settings)
            pixels = _original_page_pixels(page)
            memo = {}
            visible, chars = _native_visibility.filter_glyphs(page, original, document.settings, memo)
            removed = memo['native_occluded_indices']
            assert len(removed) == 93
            # All five visible copies survive. The matching previous copies are
            # removed only after before/inactive/restored pixel comparisons.
            assert {694, 716, 738, 889, 916} <= {g.index for g in visible}
            assert {372, 394, 432, 324, 351} <= removed
            assert Counter(g.char for g in original[0]) == Counter(g.char for g in visible) + Counter(
                g.char for g in original[0] if g.index in removed)
            assert all(chars[i] == '' for i in removed)
            assert _original_page_pixels(page) == pixels
            work = memo['native_overprint_work']
            assert work['renders'] == 15 and work['pixels'] <= 1_000_000
            # A second pass cannot progressively erase the visible copy.
            assert _native_overprints.candidates((visible, chars)) == ()
        finally:
            page.close()
        extracted = document[37]
        result = extracted.extract()
        assert extracted._memo['native_overprint_work']['removed'] == 93
        assert 'IImmpplleemmeenn' not in result.text
        payload = ''.join(b.content if b.type == 'text' else ''.join(c for row in b.rows for c in row)
                          if b.type == 'table' else '' for b in result.blocks)
        assert ''.join(payload.split()) == ''.join(''.join(w[4] for w in extracted.get_text('words')).split())


def test_published_overprint_proof_cannot_discard_both_pixel_redundant_copies(monkeypatch):
    from sailing_pdf import _native_visibility
    from sailing_pdf.paper_columnfix import _characters
    crop = _native_visibility._Renders.crop
    saved = []

    def redundant(renders, box, scale, padding=0):
        # Fault-inject pixel equivalence for either copy of the actual source
        # lines. This is a deletion-safety check, not an accuracy measurement.
        image, offset = crop(renders, box, scale, padding)
        if len(saved) % 3 == 0:
            saved.append(image.copy())
        else:
            image.close()
            image = saved[-1].copy()
            saved.append(saved[-1])
        return image, offset

    monkeypatch.setattr(_native_visibility._Renders, 'crop', redundant)
    with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document._load(37)
        try:
            original = _characters(page, document.settings)
            visible, _ = _native_visibility.filter_glyphs(page, original, document.settings, {})
            assert len(original[0]) - len(visible) == 93
            assert {694, 716, 738, 889, 916} <= {g.index for g in visible}
        finally:
            page.close()
            for image in saved[::3]:
                image.close()


@pytest.mark.parametrize('failure', ['render', 'pixels', 'render_count', 'deadline', 'deactivate', 'restored_pixels', 'restore'])
def test_published_grouped_overprint_failure_restores_every_attempted_object(monkeypatch, failure):
    from sailing_pdf import _native_visibility
    from sailing_pdf.paper_columnfix import _characters
    crop = _native_visibility._Renders.crop
    set_active = _native_visibility.raw.FPDFPageObj_SetIsActive
    calls, deactivated, restored = [], [], []
    monkeypatch.setattr(_native_visibility, '_covered_glyphs', lambda page, prepared, *a: prepared)

    def change(obj, active):
        if active:
            restored.append(obj)
            result = set_active(obj, True)
            return False if failure == 'restore' else result
        deactivated.append(obj)
        if failure == 'deactivate' and len(deactivated) == 3:
            return False
        return set_active(obj, False)

    def probe(renders, box, scale, padding=0):
        calls.append(True)
        if len(calls) == 2 and failure == 'render':
            raise ValueError('injected_grouped_render_failure')
        image, offset = crop(renders, box, scale, padding)
        if len(calls) == 1:
            if failure == 'pixels':
                renders.limit = renders.pixels
            elif failure == 'render_count':
                renders.count = 64
            elif failure == 'deadline':
                renders.deadline = 0
        if len(calls) == 3 and failure == 'restored_pixels':
            pixel = image.getpixel((0, 0))
            image.putpixel((0, 0), tuple(255 - value for value in pixel))
        return image, offset

    monkeypatch.setattr(_native_visibility._Renders, 'crop', probe)
    monkeypatch.setattr(_native_visibility.raw, 'FPDFPageObj_SetIsActive', change)
    with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document._load(37)
        try:
            original = _characters(page, document.settings)
            pixels = _original_page_pixels(page)
            memo = {}
            if failure == 'restore':
                with pytest.raises(RuntimeError, match='native_overprint_restore_failed'):
                    _native_visibility.filter_glyphs(page, original, document.settings, memo)
            else:
                assert _native_visibility.filter_glyphs(page, original, document.settings, memo) is original
                assert 'native_occluded_indices' not in memo
            assert deactivated and len(restored) >= len(deactivated)
            assert _original_page_pixels(page) == pixels
        finally:
            page.close()


@pytest.mark.parametrize('defect', ['missing', 'numbers_only', 'glyph_limit', 'work_limit'])
def test_published_open_form_requires_native_labels_with_bounded_work(monkeypatch, published_open_form_edges, defect):
    from sailing_pdf import _native_table_sides, tables
    from sailing_pdf.paper_columnfix import _characters
    h, v, _ = published_open_form_edges
    with sailing_pdf.open(real_pdf('irs-1040-2025'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document._load(0)
        try:
            glyphs, raw = _characters(page, document.settings)
        finally:
            page.close()
    if defect == 'missing':
        supports = _native_table_sides.support(None)
        assert supports is None
    elif defect == 'glyph_limit':
        supports = _native_table_sides.support(([glyphs[0]] * 20001, raw))
        assert supports is None
    elif defect == 'numbers_only':
        supports = _native_table_sides.support(([g for g in glyphs if not g.char.isalpha()], raw))
    else:
        supports = _native_table_sides.support((glyphs, raw))
        monkeypatch.setattr(_native_table_sides, '_get_lines', lambda *a, **k: pytest.fail('native words built past budget'))
        accepted, remaining = supports(h, [e[0] for e in h], v, 0)
        assert not accepted and remaining == 0
        return
    result = tables._open_outer_edges(h, v, _open=True, _support=supports)
    assert not any(90 < x < 96 and top < 310 and bottom > 420 for x, top, bottom in result)


@pytest.mark.parametrize('filter_background', [False, True])
def test_published_form_background_cannot_cut_seven_complete_field_labels(monkeypatch, filter_background):
    from sailing_pdf import _table_backgrounds
    if not filter_background:
        monkeypatch.setattr(_table_backgrounds, 'filter_edges', lambda page, glyphs, h, v, *a: (h, v))
    labels = json.loads((ROOT / 'docs/web-real-forms-labels.json').read_text(encoding='utf-8'))['cases'][0]['contains']
    with sailing_pdf.open(real_pdf('irs-1040-2025'), settings=sailing_pdf.Settings(ocr='off')) as document:
        result = document[0].extract()
        assert all((label in result.text) == filter_background for label in labels)
        assert ('table_background_edges_ignored' in result.diagnostics.warnings) == filter_background
        if filter_background:
            name_cells = [cell for table in document[0].find_tables() for cell in table.cells
                          if cell.text == 'Your first name and middle initial']
            assert len(name_cells) == 1 and name_cells[0].bbox.x0 == pytest.approx(36)
            assert name_cells[0].bbox.x1 == pytest.approx(252)


@pytest.mark.parametrize('defect', ['objects', 'glyphs', 'alpha', 'unreadable_color', 'candidates', 'no_crossing'])
def test_published_form_background_optional_probe_retains_rules_without_complete_evidence(monkeypatch, defect):
    from sailing_pdf import _table_backgrounds, tables
    from sailing_pdf._engine import pdfium_raw as raw
    from sailing_pdf.paper_columnfix import _characters, visible_matrix
    with sailing_pdf.open(real_pdf('irs-1040-2025'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document._load(0)
        try:
            glyphs, _ = _characters(page, document.settings)
            horizontal, vertical, _ = tables.ruling_edges(page)
            visible, size = visible_matrix(page), page.get_size()
            if defect in ('objects', 'glyphs'):
                if defect == 'objects':
                    monkeypatch.setattr(raw, 'FPDFPage_CountObjects', lambda *a: 2001)
                else:
                    glyphs = [glyphs[0]] * 20001
                monkeypatch.setattr(raw, 'FPDFPage_GetObject', lambda *a: pytest.fail('object probed past budget'))
            elif defect in ('alpha', 'unreadable_color'):
                get_color = raw.FPDFPageObj_GetFillColor

                def color(obj, red, green, blue, alpha):
                    value = get_color(obj, red, green, blue, alpha)
                    alpha.value = 254
                    return 0 if defect == 'unreadable_color' else value

                monkeypatch.setattr(raw, 'FPDFPageObj_GetFillColor', color)
            elif defect == 'candidates':
                obj = raw.FPDFPage_GetObject(page.raw, 1)
                monkeypatch.setattr(raw, 'FPDFPage_CountObjects', lambda *a: 17)
                monkeypatch.setattr(raw, 'FPDFPage_GetObject', lambda *a: obj)
            elif defect == 'no_crossing':
                glyphs = [g for g in glyphs if 120 < g.x0 < g.x1 < 240 and 100 < g.y0 < g.y1 < 700]
                assert glyphs
            revised = _table_backgrounds.filter_edges(page, glyphs, horizontal, vertical, visible, size)
            assert revised[0] is horizontal and revised[1] is vertical
        finally:
            page.close()


def test_published_form_background_keeps_a_separately_owned_coincident_rule():
    from sailing_pdf import _table_backgrounds, tables
    from sailing_pdf.paper_columnfix import _characters, visible_matrix
    with sailing_pdf.open(real_pdf('irs-1040-2025'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document._load(0)
        try:
            glyphs, _ = _characters(page, document.settings)
            horizontal, vertical, _ = tables.ruling_edges(page)
            edge = next(e for e in vertical if 91 < e[0] < 92 and e[2] - e[1] > 700)
            assert vertical.count(edge) == 1
            extra = [*vertical, edge]
            _hs, vs = _table_backgrounds.filter_edges(page, glyphs, horizontal, extra,
                                                       visible_matrix(page), page.get_size())
            assert vs.count(edge) == 1
        finally:
            page.close()


def test_published_slide_title_stays_outside_science_team_grid():
    with sailing_pdf.open(real_pdf('tempo-paired-pdf'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document[18]
        table = page.find_tables(strict=True)[0]
        assert len(table.rows) == 30
        assert table.rows[0] == ('Team Member', 'Institution', 'Role', 'Responsibility')
        assert 'TEMPO science team' not in table.content
        result = page.extract()
        assert result.blocks[0].type == 'text' and result.blocks[0].content == 'TEMPO science team'
        assert result.blocks[1].type == 'table'
        assert ' '.join(word[4] for word in page.get_text('words')).startswith('TEMPO science team Team Member')


@pytest.mark.parametrize('number', [17, 22, 23])
def test_published_tounicode_hyphen_alias_is_one_visible_character(number):
    with sailing_pdf.open(real_pdf('tempo-paired-pdf'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document[number - 1]
        assert '-‐' not in page.get_text()
        assert not any('-‐' in cell.text for table in page.find_tables() for cell in table.cells)
        assert not any('-‐' in word[4] for word in page.get_text('words'))


def test_published_photo_slide_is_not_forced_into_single_paragraph_ocr():
    from sailing_pdf._ocr import _segmentation
    with sailing_pdf.open(real_pdf('tempo-paired-pdf')) as document:
        page = document._load(2)
        try:
            bitmap = page.render(scale=1)
            try:
                with bitmap.to_pil().convert('L') as image:
                    assert _segmentation(image) == 3
            finally:
                bitmap.close()
        finally:
            page.close()
        result = document[2].extract()
        assert 'The view from GEO' in result.text
        assert len(result.text) < 160  # Only title, footer and visible logos; no photo texture transcript.


def test_published_native_eclipse_panels_keep_header_with_its_body():
    with sailing_pdf.open(real_pdf('nasa-eclipse'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document[16]
        words = page.get_text('words')
        text = ' '.join(page.get_text().split())
        assert ' '.join(word[4] for word in words) == text
        anchors = ['Partial eclipse begins', 'The Moon touches', 'Totality starts',
                   'For a few seconds', 'Total eclipse', 'The Moon covers the entire disk',
                   'Totality ends', 'The Moon starts moving away', 'Partial eclipse ends',
                   'The Moon no longer covers any part']
        positions = [text.index(anchor) for anchor in anchors]
        assert positions == sorted(positions)


def test_published_korean_horizontal_rules_preserve_emission_and_energy_cells():
    from unicodedata import normalize
    with sailing_pdf.open(real_pdf('samsung-korean'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document[61]
        tables = page.find_tables(strict=True)
        rows = [tuple(normalize('NFKC', cell) for cell in row) for table in tables for row in table.rows]
        assert ('(시장기반) 온실가스 배출량1)', '천 톤CO2e', '17,400', '15,053', '13,291') in rows
        assert ('직접 배출량(Scope 1)', '천 톤CO2e', '7,604', '5,972', '3,733') in rows
        assert ('사업장 에너지 사용량', 'GWh', '32,322', '35,177', '36,399') in rows
        assert ('재생에너지 전환율', '%', '20.5', '30.7', '31.0') in rows
        assert all(len(table.rows[0]) == 5 for table in tables)
        text = page.get_text()
        assert '2022년부터' in text and '신규 기준으로 산정' in text


@pytest.mark.parametrize(('number', 'edge_text'), [(39, '))'), (51, '3'), (60, '1'), (72, ') )')])
def test_published_scan_text_layer_is_clipped_to_visible_page(number, edge_text):
    with sailing_pdf.open(real_pdf('nist-handbook'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document[number - 1]
        words = page.get_text('words')  # Exercise the words-first cache as well.
        result = page.extract()
        assert result.blocks[0].content == edge_text
        for box in [block.rect for block in result.blocks]:
            assert 0 <= box.x0 < box.x1 <= page.rect.width
            assert 0 <= box.y0 < box.y1 <= page.rect.height
        for x0, y0, x1, y1, *_ in words:
            assert 0 <= x0 < x1 <= page.rect.width
            assert 0 <= y0 < y1 <= page.rect.height
        assert any(word[1] == 0 for word in words)


@pytest.mark.parametrize('first', ['text', 'words'])
def test_published_raster_label_does_not_split_a_native_slide_paragraph(first):
    with sailing_pdf.open(real_pdf('tempo-paired-pdf'),
                          settings=sailing_pdf.Settings(ocr_languages='eng')) as document:
        page = document[12]
        page.get_text(first)
        text = ' '.join(page.get_text().split())
        paragraph = ('TEMPO will use the EPA’s Remote Sensing Information Gateway (RSIG) for '
                     'subsetting, visualization, and product distribution – to make TEMPO YOUR instrument')
        assert paragraph in text
        assert any(block.content == paragraph and block.source == 'native' for block in page.extract().blocks)
        assert text.index('www.epa.gov/rsig') < text.index(paragraph) < text.index('6/17/14')
        assert ' '.join(word[4] for word in page.get_text('words')) == text


@pytest.mark.parametrize('psm', [3, 6])
def test_published_low_resolution_scan_rechecks_uncertain_word_with_its_line(psm):
    with sailing_pdf.open(real_pdf('nist-handbook'), settings=sailing_pdf.Settings(
            ocr='force', ocr_languages='eng', ocr_psm=psm)) as document:
        page = document[40]
        result = page.extract()
        assert 'Access to the journals' in result.text
        assert 'ocr_region_refined' in result.diagnostics.warnings
        assert 'ocr_low_resolution' in result.diagnostics.warnings
        words = page.get_text('words')
        assert ' '.join(word[4] for word in words) == ' '.join(result.text.split())
        access = next(word for word in words if word[4] == 'Access')
        assert 60 < access[0] < 80 and 95 < access[1] < 110


@pytest.mark.parametrize('defect', ['one_variant', 'low_confidence', 'changed_neighbor'])
def test_published_scan_rejects_unsafe_context_proposals(monkeypatch, defect):
    from sailing_pdf import _ocr_regions
    original = _ocr_regions._context_retries

    def guarded(*args, **kwargs):
        run = kwargs['run']

        def altered(*run_args, **run_kwargs):
            code, data = run(*run_args, **run_kwargs)
            reader = csv.DictReader(io.StringIO(data.decode('utf-8-sig')), delimiter='\t')
            fields, rows = reader.fieldnames, list(reader)
            assert any(row.get('text') == 'Access' for row in rows)
            for row in rows:
                if row.get('text') == 'Access':
                    if defect == 'low_confidence':
                        row['conf'] = '92'
                    elif defect == 'one_variant' and row['page_num'] == '1':
                        row['text'] = 'Aecess'
                elif row.get('text') == 'journals' and defect == 'changed_neighbor':
                    row['text'] = 'journeys'
            stream = io.StringIO()
            writer = csv.DictWriter(stream, fieldnames=fields, delimiter='\t', quoting=csv.QUOTE_NONE)
            writer.writeheader()
            writer.writerows(rows)
            return code, stream.getvalue().encode()

        kwargs['run'] = altered
        return original(*args, **kwargs)

    monkeypatch.setattr(_ocr_regions, '_context_retries', guarded)
    with sailing_pdf.open(real_pdf('nist-handbook'), settings=sailing_pdf.Settings(
            ocr='force', ocr_languages='eng')) as document:
        text = document[40].get_text()
        assert 'Aecess to the journals' in text
        assert 'journeys' not in text


@pytest.mark.parametrize(('source', 'number', 'first'), [
    ('samsung-korean', 70, 'text'), ('samsung-korean', 71, 'words'),
    ('samsung-korean', 72, 'text'), ('samsung-korean', 73, 'words'),
    ('tempo-paired-pdf', 2, 'text'), ('tempo-paired-pdf', 4, 'words'), ('tempo-paired-pdf', 7, 'text'),
    ('nasa-geos', 3, 'text'), ('nasa-geos', 6, 'words'), ('nasa-geos', 7, 'text'), ('nasa-geos', 9, 'words'),
    ('nasa-eclipse', 15, 'text'), ('nist-handbook', 13, 'words'),
])
def test_published_hybrid_words_belong_to_their_reconstructed_blocks(source, number, first):
    languages = 'kor+eng' if source == 'samsung-korean' else 'eng'
    with sailing_pdf.open(real_pdf(source), settings=sailing_pdf.Settings(ocr_languages=languages)) as document:
        page = document[number - 1]
        page.get_text(first)
        words = page.get_text('words')
        # Line-ending hyphens and Korean segmentation can have different token
        # boundaries. Table text serializes extra pipes between actual cells.
        expected = ''
        for block_no, block in enumerate(page.extract().blocks):
            if block.type == 'text':
                assigned = ''.join(word[4] for word in words if word[5] == block_no)
                assert ''.join(assigned.split()) == ''.join(block.content.split())
                expected += block.content
            elif block.type == 'table':
                expected += ''.join(cell for row in block.rows for cell in row)
        assert ''.join(''.join(word[4] for word in words).split()) == ''.join(expected.split())


@pytest.mark.parametrize(('number', 'first'), [(17, 'text'), (22, 'words'), (23, 'tables')])
def test_published_native_mapping_repairs_use_source_glyph_pixels(number, first):
    with sailing_pdf.open(real_pdf('tempo-paired-pdf')) as document:
        page = document[number - 1]
        if first == 'tables':
            page.find_tables(strict=True)
        else:
            page.get_text(first)
        result = page.extract()
        tables = page.find_tables(strict=True)
        assert 'native_mapping_refined' in result.diagnostics.warnings
        assert not any(value in result.text for value in ('OpFcal', 'DescripFon', 'iniFal', 'aKer', 'producKon', 'aVer'))
        if number in (17, 22):
            assert tables[0].rows[8][0].lstrip('*') == 'Aerosol Optical Depth'
        else:
            assert tables[0].rows[0][1] == 'Description'
            assert tables[0].rows[0][2] == 'Time beyond on-orbit checkout to deliver initial data'
            assert tables[0].rows[3][3] == 'Within 24 hours of production of Level 1 at SAO'
            assert tables[0].rows[4][3] == ('1 month after completion of data accumulation required '
                                          'for individual geophysical products')
        assert any(block.type == 'table' and block.source == 'hybrid' for block in result.blocks)
        expected = ''.join(block.content if block.type == 'text' else
                           ''.join(cell for row in block.rows for cell in row) if block.type == 'table' else ''
                           for block in result.blocks)
        assert ''.join(''.join(word[4] for word in page.get_text('words')).split()) == ''.join(expected.split())


def test_published_native_camel_case_names_do_not_trigger_ocr(monkeypatch):
    from sailing_pdf import _process
    monkeypatch.setattr(_process, 'run_bounded', lambda *a, **k: pytest.fail('valid names triggered OCR'))
    with sailing_pdf.open(real_pdf('tempo-paired-pdf')) as document:
        text = document[18].get_text()
        assert 'McLinden' in text and 'McElroy' in text
        assert not any('native_mapping' in warning for warning in document[18].extract().diagnostics.warnings)


@pytest.mark.parametrize('defect', ['one_variant', 'low_confidence', 'numeric_change'])
def test_published_native_mapping_refuses_unsafe_ocr_output(monkeypatch, defect):
    from sailing_pdf import _process
    run = _process.run_bounded

    def altered(*args, **kwargs):
        code, data = run(*args, **kwargs)
        reader = csv.DictReader(io.StringIO(data.decode('utf-8-sig')), delimiter='\t')
        fields, rows = reader.fieldnames, list(reader)
        for row in rows:
            if row.get('text') == 'Optical':
                if defect == 'one_variant' and int(row['page_num']) % 2:
                    row['text'] = 'Optional'
                elif defect == 'low_confidence':
                    row['conf'] = '92'
            elif row.get('text') == '24' and defect == 'numeric_change':
                row['text'] = '25'
        stream = io.StringIO()
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter='\t', quoting=csv.QUOTE_NONE)
        writer.writeheader()
        writer.writerows(rows)
        return code, stream.getvalue().encode()

    monkeypatch.setattr(_process, 'run_bounded', altered)
    number = 23 if defect == 'numeric_change' else 17
    with sailing_pdf.open(real_pdf('tempo-paired-pdf')) as document:
        table = document[number - 1].find_tables(strict=True)[0]
        if number == 17:
            assert table.rows[8][0] == '*Aerosol OpFcal Depth'
        else:
            assert table.rows[3][3] == 'Within 24 hours of producKon of Level 1 at SAO'


def test_published_valid_native_names_survive_even_a_false_width_alarm(monkeypatch):
    from sailing_pdf import _native_mapping
    monkeypatch.setattr(_native_mapping, '_width_mismatch', lambda *args: True)
    with sailing_pdf.open(real_pdf('tempo-paired-pdf')) as document:
        text = document[18].get_text()
        assert 'McLinden' in text and 'McElroy' in text
        assert not document[18]._memo.get('native_mapping_indices')


@pytest.mark.parametrize('first', ['words', 'text'])
def test_published_native_science_team_words_follow_cached_cells(first):
    with sailing_pdf.open(real_pdf('tempo-paired-pdf')) as document:
        page = document[18]
        page.get_text(first)
        result = page.extract()
        expected = ''.join(block.content if block.type == 'text' else
                           ''.join(cell for row in block.rows for cell in row) if block.type == 'table' else ''
                           for block in result.blocks)
        assert ''.join(''.join(word[4] for word in page.get_text('words')).split()) == ''.join(expected.split())


@pytest.mark.parametrize('first', ['text', 'words', 'tables'])
@pytest.mark.parametrize('ocr', ['auto', 'off'])
def test_published_opaque_table_excludes_covered_footer(first, ocr):
    with sailing_pdf.open(real_pdf('tempo-paired-pdf'), settings=sailing_pdf.Settings(ocr=ocr)) as document:
        page = document[18]
        page.find_tables() if first == 'tables' else page.get_text(first)
        assert 'J. Kim' in page.get_text()
        assert '6/17/14' not in page.get_text()
        assert all(word[4] != '6/17/14' for word in page.get_text('words'))
        assert page.find_tables()[0].rows[27][0] == 'J. Kim'
        assert 'native_occluded_text_removed' in page.extract().diagnostics.warnings
        assert page._memo['native_visibility_work']['removed'] == 7


def test_published_no_tables_text_path_checks_the_same_covered_footer():
    from sailing_pdf.extraction import extract_page
    with sailing_pdf.open(real_pdf('tempo-paired-pdf'), settings=sailing_pdf.Settings(ocr='off')) as document:
        result = extract_page(document, 18, 96, tables=False)
        assert 'J. Kim' in result.text and '6/17/14' not in result.text
        assert 'native_occluded_text_removed' in result.diagnostics.warnings


@pytest.mark.parametrize('number', [7, 13, 23])
def test_published_visible_slide_footer_is_preserved(number):
    with sailing_pdf.open(real_pdf('tempo-paired-pdf')) as document:
        page = document[number - 1]
        assert '6/17/14' in page.get_text()
        assert any(word[4] == '6/17/14' for word in page.get_text('words'))


@pytest.mark.parametrize('failure', ['pixels', 'render', 'paint_order'])
def test_published_covered_text_is_kept_when_visibility_cannot_be_proved(monkeypatch, failure):
    from sailing_pdf import _native_visibility
    if failure == 'render':
        def failed_render(*args, **kwargs):
            raise ValueError('injected_render_failure')
        monkeypatch.setattr(_native_visibility._Renders, 'crop', failed_render)
    elif failure == 'paint_order':
        covers = _native_visibility._covers

        def before_text(page, *args):
            texts, rectangles = covers(page, *args)
            return texts, [(box, color, -1) for box, color, _rank in rectangles]
        monkeypatch.setattr(_native_visibility, '_covers', before_text)
    settings = sailing_pdf.Settings(max_page_pixels=1 if failure == 'pixels' else 40_000_000)
    with sailing_pdf.open(real_pdf('tempo-paired-pdf'), settings=settings) as document:
        page = document[18]
        assert '6/17/14' in page.get_text()
        assert 'native_occluded_text_removed' not in page.extract().diagnostics.warnings
        if failure == 'pixels':
            assert 'native_visibility_limit_exceeded' in page.extract().diagnostics.warnings


def test_published_visible_characters_fail_even_a_false_rectangle_alarm(monkeypatch):
    import ctypes
    from sailing_pdf import _native_visibility
    from sailing_pdf._engine import pdfium_raw
    from sailing_pdf import Box
    inspected = []
    original = _native_visibility._background_only

    def inspect(image, color):
        inspected.append(image.size)
        return original(image, color)

    def false_alarm(page, *args):
        # Only the visible date on this real slide is inside the alleged cover.
        texts = {}
        for i in range(pdfium_raw.FPDFPage_CountObjects(page.raw)):
            obj = pdfium_raw.FPDFPage_GetObject(page.raw, i)
            if pdfium_raw.FPDFPageObj_GetType(obj) == pdfium_raw.FPDF_PAGEOBJ_TEXT:
                texts[ctypes.cast(obj, ctypes.c_void_p).value] = i
        return texts, [(Box(45, 550, 100, 580), (255, 255, 255), 10000)]

    monkeypatch.setattr(_native_visibility, '_covers', false_alarm)
    monkeypatch.setattr(_native_visibility, '_background_only', inspect)
    with sailing_pdf.open(real_pdf('tempo-paired-pdf')) as document:
        page = document[22]
        assert '6/17/14' in page.get_text()
        assert not page._memo.get('native_occluded_indices')
        assert inspected


@pytest.mark.parametrize(('source', 'number'), [('ipcc-synthesis', 33), ('ipcc-synthesis', 37),
    ('ipcc-synthesis', 100), ('samsung-korean', 8), ('samsung-korean', 23), ('samsung-korean', 63)])
@pytest.mark.parametrize('first', ['text', 'words'])
def test_published_report_words_use_final_paragraph_and_cell_ownership(source, number, first):
    languages = 'kor+eng' if source == 'samsung-korean' else 'eng'
    with sailing_pdf.open(real_pdf(source), settings=sailing_pdf.Settings(ocr_languages=languages)) as document:
        page = document[number - 1]
        first_words = page.get_text('words') if first == 'words' else None
        result = page.extract()
        words = page.get_text('words')
        if first_words is not None:
            assert words == first_words
        payload = ''.join(block.content if block.type == 'text' else
                          ''.join(cell for row in block.rows for cell in row) if block.type == 'table' else ''
                          for block in result.blocks)
        assert ''.join(''.join(word[4] for word in words).split()) == ''.join(payload.split())


@pytest.mark.parametrize(('number', 'covered_number'), [(51, '35'), (53, '37'), (57, '41'), (83, '67'),
    (107, '91'), (135, '119'), (147, '131'), (151, '135'), (159, '143'), (175, '159'), (179, '163')])
def test_published_ipcc_color_panels_cover_only_the_earlier_page_number(number, covered_number):
    from sailing_pdf.paper_columnfix import _characters
    with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr='off')) as document:
        original_page = document._load(number - 1)
        try:
            original, _chars = _characters(original_page, document.settings)
        finally:
            original_page.close()
        page = document[number - 1]
        result = page.extract()
        remaining = {glyph.index: glyph for glyph in page._memo['prepared'][0]}
        removed = [glyph for glyph in original if glyph.index not in remaining]
        assert ''.join(glyph.char for glyph in removed) == covered_number
        assert 'native_occluded_text_removed' in result.diagnostics.warnings
        assert all(glyph.char == remaining[glyph.index].char and glyph.bbox == remaining[glyph.index].bbox
                   for glyph in original if glyph.index in remaining)


@pytest.mark.parametrize('failure', ['timeout', 'pixels', 'unavailable', 'malformed'])
def test_published_mapping_failure_keeps_all_native_text(monkeypatch, failure):
    from sailing_pdf import _process, _ocr_runtime, _native_mapping
    if failure == 'timeout':
        def timed_out(*args, **kwargs):
            raise TimeoutError
        monkeypatch.setattr(_process, 'run_bounded', timed_out)
    elif failure == 'unavailable':
        monkeypatch.setattr(_ocr_runtime, 'command', lambda settings: None)
    elif failure == 'malformed':
        oversized_field = b'level\tpage_num\ttext\n5\t1\t' + b'A' * 140000 + b'\n'
        monkeypatch.setattr(_process, 'run_bounded', lambda *args, **kwargs: (0, oversized_field))
    else:
        monkeypatch.setattr(_native_mapping.raw, 'FPDFTextObj_GetRenderedBitmap',
                            lambda *args: pytest.fail('allocated beyond the pixel budget'))
    settings = sailing_pdf.Settings(max_ocr_pixels=1 if failure == 'pixels' else 8_000_000)
    with sailing_pdf.open(real_pdf('tempo-paired-pdf'), settings=sailing_pdf.Settings(ocr='off')) as document:
        expected = document[16].get_text()
    with sailing_pdf.open(real_pdf('tempo-paired-pdf'), settings=settings) as document:
        result = document[16].extract()
        assert result.text == expected
        warning = {'timeout': 'native_mapping_timeout', 'pixels': 'native_mapping_limit_exceeded',
                   'unavailable': 'native_mapping_unavailable', 'malformed': 'native_mapping_failed'}[failure]
        assert warning in result.diagnostics.warnings


@pytest.fixture(scope='module')
def published_native_analysis():
    cached = {}

    def analyze(source):
        if source not in cached:
            cached[source] = sailing_pdf.analyze_pdf(real_pdf(source), settings=sailing_pdf.Settings(ocr='off'))
        return cached[source]

    return analyze


def test_published_native_analysis_keeps_eclipse_panel_headings_with_their_body(published_native_analysis):
    result = published_native_analysis('nasa-eclipse')[16]
    text = ' '.join(result.markdown.split())
    anchors = ['Partial eclipse begins', 'The Moon touches', 'Totality starts', 'For a few seconds',
               'Total eclipse', 'The Moon covers the entire disk', 'Totality ends', 'The Moon starts moving away',
               'Partial eclipse ends', 'The Moon no longer covers any part']
    positions = [text.index(anchor) for anchor in anchors]
    assert positions == sorted(positions)
    assert result.kind == 'native_panels' and 'native_panel_order' in result.warnings


def test_published_native_analysis_excludes_covered_date_and_keeps_visible_one(published_native_analysis):
    results = published_native_analysis('tempo-paired-pdf')
    assert '6/17/14' not in results[18].markdown and 'J. Kim' in results[18].markdown
    assert 'native_occluded_text_removed' in results[18].warnings
    assert '6/17/14' in results[12].markdown


def test_published_native_poster_uses_the_verified_section_order(published_native_analysis):
    result = published_native_analysis('cern-poster')[0]
    anchors = ['Abstract', 'Why the ME0 detector?', 'Mechanical design and Construction',
               'Validation procedure for ME0 PCBs', 'Validation Tests at Production site',
               'Acknowledgement', 'Bibliography']
    positions = [result.markdown.index(anchor) for anchor in anchors]
    assert positions == sorted(positions)
    assert result.markdown == '\n\n'.join(block.text for block in result.paragraphs)


@pytest.mark.parametrize(('number', 'covered_number'), [(51, '35'), (53, '37'), (57, '41'), (83, '67'),
    (107, '91'), (135, '119'), (147, '131'), (151, '135'), (159, '143'), (175, '159'), (179, '163')])
def test_published_native_analysis_checks_covered_numbers_including_sparse_pages(
        published_native_analysis, number, covered_number):
    from sailing_pdf.paper_columnfix import _characters
    result = published_native_analysis('ipcc-synthesis')[number - 1]
    visible = {glyph.index for line in result.lines for group in line._groups for glyph in group}
    with sailing_pdf.open(real_pdf('ipcc-synthesis')) as document:
        page = document._load(number - 1)
        try:
            glyphs, _chars = _characters(page, sailing_pdf.Settings(ocr='off'))
        finally:
            page.close()
    footer = [g for g in glyphs if 550 < g.x0 < 575 and 750 < g.y0 < 765]
    assert ''.join(g.char for g in footer) == covered_number
    assert all(g.index not in visible for g in footer)
    assert 'native_occluded_text_removed' in result.warnings


def test_published_native_apis_do_not_start_ocr_even_with_force_setting(monkeypatch):
    from sailing_pdf import _process
    monkeypatch.setattr(_process, 'run_bounded', lambda *a, **k: pytest.fail('native API started OCR'))
    results = sailing_pdf.analyze_pdf(real_pdf('tempo-paired-pdf'), settings=sailing_pdf.Settings(ocr='force'))
    assert '6/17/14' not in results[18].markdown
    assert 'OpFcal' in results[16].markdown  # Native API never rewrites mappings using OCR.
    with sailing_pdf.open(real_pdf('tempo-paired-pdf')) as document:
        page = document._load(18)
        try:
            result = sailing_pdf.analyze_page(page, 19)
            assert result.markdown == results[18].markdown
            assert 'native_occluded_text_removed' in result.warnings
        finally:
            page.close()


def _original_page_pixels(page):
    bitmap = page.render(scale=1, may_draw_forms=False)
    try:
        with bitmap.to_pil() as image:
            return image.size, image.tobytes()
    finally:
        bitmap.close()


@pytest.mark.parametrize('number', [8, 9])
def test_published_chart_lines_do_not_keep_fully_hidden_native_letters(monkeypatch, number):
    from sailing_pdf import _process, _native_visibility
    from sailing_pdf.paper_columnfix import _characters
    monkeypatch.setattr(_process, 'run_bounded', lambda *a, **k: pytest.fail('visibility started OCR'))
    path = real_pdf('nasa-geos')
    before_file = hashlib.sha256(path.read_bytes()).hexdigest()
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr='off')) as document:
        original_page = document._load(number - 1)
        try:
            before_pixels = _original_page_pixels(original_page)
            original = _characters(original_page, document.settings)
            memo = {}
            visible, chars = _native_visibility.filter_glyphs(original_page, original, document.settings, memo)
            assert _original_page_pixels(original_page) == before_pixels
        finally:
            original_page.close()
        remaining = {glyph.index: glyph for glyph in visible}
        assert not ({0, 7, 41, 52} & remaining.keys())  # Chart ink crosses these four source glyph boxes.
        assert len(memo['native_occluded_indices']) == 53
        assert all(chars[index] == '' for index in memo['native_occluded_indices'])
        assert all(g.char == remaining[g.index].char and g.bbox == remaining[g.index].bbox
                   for g in original[0] if g.index in remaining)
        work = memo['native_visibility_work']
        assert work['differential_candidates'] == work['differential_removed'] == 4
        assert work['renders'] <= 64 and work['pixels'] <= 1_000_000
        page = document[number - 1]
        assert 'National Aeronautics and Space Administration' in page.get_text()
        assert not any(word[4] in ('GM', 'ga') for word in page.get_text('words'))
        assert page._memo['native_occluded_indices'] == memo['native_occluded_indices']
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before_file


def test_published_covered_date_is_not_the_other_labels_ink():
    with sailing_pdf.open(real_pdf('tempo-paired-pdf'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document[20]
        assert 'Transboundary Air Pollution' in page.get_text()
        assert set(range(7)) <= page._memo['native_occluded_indices']
        assert page._memo['native_visibility_work']['differential_removed'] == 2
        assert '6/17/14' in document[12].get_text()


def test_published_cover_logo_does_not_keep_a_hidden_page_number():
    from sailing_pdf import _native_visibility
    from sailing_pdf.paper_columnfix import _characters
    with sailing_pdf.open(real_pdf('ipcc-synthesis'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document._load(0)
        try:
            original = _characters(page, document.settings)
            assert original[0][0].index == 0 and original[0][0].char == '1'
            before_pixels = _original_page_pixels(page)
            memo = {}
            filtered, chars = _native_visibility.filter_glyphs(page, original, document.settings, memo)
            assert memo['native_occluded_indices'] == frozenset({0})
            assert memo['native_visibility_work']['differential_removed'] == 1
            assert chars[0] == '' and filtered == original[0][1:]
            assert _original_page_pixels(page) == before_pixels
        finally:
            page.close()
        assert 'CLIMATE CHANGE 2023' in document[0].get_text()
        assert all(word[4] != '1' for word in document[0].get_text('words'))


@pytest.mark.parametrize('failure', ['render', 'pixels', 'render_count', 'deadline', 'deactivate', 'restored_pixels'])
def test_published_differential_failure_restores_objects_and_keeps_original_glyphs(monkeypatch, failure):
    from sailing_pdf import _native_visibility
    from sailing_pdf.paper_columnfix import _characters
    crop = _native_visibility._Renders.crop
    set_active = _native_visibility.raw.FPDFPageObj_SetIsActive
    calls, restorations = [], []

    def change(obj, active):
        if active:
            restorations.append(True)
        if failure == 'deactivate' and not active:
            return False
        return set_active(obj, active)

    def probe(renders, box, scale, padding=0):
        if scale == 4:
            calls.append(True)
            if len(calls) == 2 and failure == 'render':
                raise ValueError('injected_differential_render_failure')
        result = crop(renders, box, scale, padding)
        if scale == 4 and len(calls) == 1:
            if failure == 'pixels':
                renders.limit = renders.pixels
            elif failure == 'render_count':
                renders.count = 64
            elif failure == 'deadline':
                renders.deadline = 0
        if scale == 4 and len(calls) == 3 and failure == 'restored_pixels':
            pixel = result[0].getpixel((0, 0))
            result[0].putpixel((0, 0), tuple(255 - value for value in pixel))
        return result

    monkeypatch.setattr(_native_visibility._Renders, 'crop', probe)
    monkeypatch.setattr(_native_visibility.raw, 'FPDFPageObj_SetIsActive', change)
    with sailing_pdf.open(real_pdf('nasa-geos'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document._load(7)
        try:
            original = _characters(page, document.settings)
            pixels = _original_page_pixels(page)
            memo = {}
            assert _native_visibility.filter_glyphs(page, original, document.settings, memo) is original
            assert calls and restorations
            assert _original_page_pixels(page) == pixels
            assert 'native_occluded_indices' not in memo
            expected = 'native_visibility_limit_exceeded' if failure in ('pixels', 'render_count', 'deadline') else 'native_visibility_failed'
            assert memo['native_visibility_warnings'] == (expected,)
        finally:
            page.close()


def test_published_differential_unavailable_keeps_uncertain_chart_letters(monkeypatch):
    from sailing_pdf import _native_visibility
    from sailing_pdf.paper_columnfix import _characters
    monkeypatch.setattr(_native_visibility.raw, 'FPDFPageObj_SetIsActive', None)
    with sailing_pdf.open(real_pdf('nasa-geos'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document._load(7)
        try:
            original = _characters(page, document.settings)
            pixels = _original_page_pixels(page)
            memo = {}
            visible, _ = _native_visibility.filter_glyphs(page, original, document.settings, memo)
            assert {0, 7, 41, 52} <= {g.index for g in visible}
            assert len(memo['native_occluded_indices']) == 49
            assert memo['native_visibility_work']['differential_removed'] == 0
            assert _original_page_pixels(page) == pixels
        finally:
            page.close()


@pytest.mark.parametrize('number', [8, 9])
@pytest.mark.parametrize('language', ['eng', 'kor+eng'])
def test_published_sparse_chart_retains_legends_and_reads_each_axis_before_the_next(monkeypatch, number, language):
    from sailing_pdf import _ocr
    calls, run = [], _ocr.run_bounded

    def traced(command, payload, **kwargs):
        calls.append(command[command.index('--psm') + 1])
        return run(command, payload, **kwargs)

    monkeypatch.setattr(_ocr, 'run_bounded', traced)
    with sailing_pdf.open(real_pdf('nasa-geos'), settings=sailing_pdf.Settings(ocr_languages=language)) as document:
        page = document[number - 1]
        result = page.extract()
        words = page.get_text('words')
        assert calls[0] == '11' and 3 <= len(calls) <= 4 and set(calls[1:]) == {'7'}
        axis_work, region_work = page._memo['ocr_axis_work'], page._memo['ocr_region_work']
        assert axis_work['accepted'] == 4 and axis_work['frames'] == 20
        assert axis_work['frames'] + region_work['frames'] <= 64
        assert axis_work['pixels'] + region_work['pixels'] <= document.settings.max_ocr_pixels
        assert axis_work['probe_pixels'] <= 1_000_000
        assert axis_work['ticks_removed'] >= 10 if number == 8 else axis_work['ticks_removed'] == 0
        legends = [word[4].strip('—–_-') for word in words if 237 < word[0] < 256 and 240 < word[1] < 253]
        assert legends == ['CFv1', 'CFv2']
        assert len(page._memo['human_row_containers']) == 4
        dates = [word for word in words if '/' in word[4] and word[0] < 280]
        assert len(dates) == 20
        assert [word[1] for word in dates] == sorted(word[1] for word in dates)
        for offset in range(0, 20, 5):
            assert [word[0] for word in dates[offset:offset + 5]] == sorted(word[0] for word in dates[offset:offset + 5])
        assert 'ocr_region_refined' in result.diagnostics.warnings
        assert 'ocr_axis_refined' in result.diagnostics.warnings
        labels = [line for line in page._memo['human_reading_lines'] if getattr(line, 'axis_label', False)]
        assert [line.text for line in labels] == ['Ozone (ppbv)', 'NO2 (pptv)', 'CO (ppbv)', 'SO2 (ppbv)']
        expected = [(20, 195, 41, 254), (20, 280, 41, 335), (20, 360, 41, 418), (20, 443, 41, 499)]
        for line, box in zip(labels, expected):
            assert all(box[0] <= word.bbox.x0 < word.bbox.x1 <= box[2]
                       and box[1] <= word.bbox.y0 < word.bbox.y1 <= box[3] for word in line.words)
            # A rotated label's original words descend in physical y order;
            # sorting their source x coordinates must not reorder the text.
            assert line.words[0].bbox.y0 > line.words[1].bbox.y1
        assert result.text.index('Annual surface concentration') < result.text.index('Ozone (ppbv)')
        assert result.text.index('Northern hemisphere midlatitudes') < result.text.index('Ozone (ppbv)')
        payload = ''.join(block.content if block.type == 'text' else
                          ''.join(cell for row in block.rows for cell in row) if block.type == 'table' else ''
                          for block in result.blocks)
        assert ''.join(payload.split()) == ''.join(''.join(word[4] for word in words).split())


@pytest.fixture(scope='module')
def published_unrefined_sparse_chart():
    from sailing_pdf import _ocr
    captured, run = [], _ocr.run_bounded

    def traced(command, payload, **kwargs):
        captured.append((list(command), payload, dict(kwargs.get('env', {}))))
        return run(command, payload, **kwargs)

    _ocr.run_bounded = traced
    try:
        with sailing_pdf.open(real_pdf('nasa-geos'), settings=sailing_pdf.Settings(
                ocr_languages='eng', ocr_refine=False)) as document:
            page = document[7]
            page.extract()
            lines = page._memo['ocr_lines'][0]
    finally:
        _ocr.run_bounded = run
    assert captured and captured[0][0][captured[0][0].index('--psm') + 1] == '11'
    assert any('cFvi' in word.text for line in lines for word in line.words)
    return captured[0], lines


@pytest.fixture(scope='module')
def published_axis_retry(published_unrefined_sparse_chart):
    import time
    from PIL import Image
    from sailing_pdf import _ocr, _ocr_axes
    (command, payload, env), lines = published_unrefined_sparse_chart
    replies, state, memo = [], {}, {}

    def traced(*args, **kwargs):
        reply = _ocr.run_bounded(*args, **kwargs)
        replies.append(reply)
        return reply

    with Image.open(io.BytesIO(payload)) as image:
        _ocr._layout_hints(image, (792, 612), sparse=True, state=state)
        revised, warnings = _ocr_axes.refine_axes(image, lines, (792, 612), state['ocr_axis_ticks'], command,
            run=traced, settings=sailing_pdf.Settings(ocr_languages='eng'), env=env,
            deadline=time.monotonic() + 30, memo=memo)
    assert len(replies) == 1 and replies[0][0] == 0
    assert warnings == ('ocr_axis_refined',) and memo['ocr_axis_work']['accepted'] == 4
    assert memo['ocr_axis_work']['ticks_removed'] == 15
    assert sum(getattr(line, 'axis_label', False) for line in revised) == 4
    return state['ocr_axis_ticks'], replies[0]


@pytest.mark.parametrize('defect', ['one_variant', 'low_confidence', 'disagreement', 'timeout',
                                  'glyph_confidence', 'glyph_disagreement', 'glyph_value', 'line_value'])
def test_published_axis_labels_require_two_readings_and_independent_subscript_pixels(
        published_unrefined_sparse_chart, published_axis_retry, defect):
    import time
    from PIL import Image
    from sailing_pdf import _ocr_axes
    (command, payload, env), lines = published_unrefined_sparse_chart
    axes, (code, output) = published_axis_retry
    rows = list(csv.DictReader(io.StringIO(output.decode('utf-8-sig')), delimiter='\t', quoting=csv.QUOTE_NONE))
    for row in rows:
        if row['level'] != '5':
            continue
        even = int(row['page_num']) % 2 == 0
        if defect == 'one_variant' and even:
            row['level'] = '4'
        elif defect == 'low_confidence':
            row['conf'] = '84'
        elif defect == 'disagreement' and even:
            row['text'] += 'x'
        elif row['text'] == '2':
            if defect == 'glyph_confidence':
                row['conf'] = '92'
            elif defect == 'glyph_value' or defect == 'glyph_disagreement' and even:
                row['text'] = '3'
        elif defect == 'line_value':
            row['text'] = row['text'].replace('NO2', 'NO3').replace('SO2', 'SO3')
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0]), delimiter='\t', quoting=csv.QUOTE_NONE)
    writer.writeheader()
    writer.writerows(rows)

    def retry(*args, **kwargs):
        if defect == 'timeout':
            raise TimeoutError
        return code, output.getvalue().encode()

    with Image.open(io.BytesIO(payload)) as image:
        revised, warnings = _ocr_axes.refine_axes(image, lines, (792, 612), axes, command,
            run=retry, settings=sailing_pdf.Settings(ocr_languages='eng'), env=env, deadline=time.monotonic() + 30)
    labels = [line.text for line in revised if getattr(line, 'axis_label', False)]
    if defect.startswith('glyph_') or defect == 'line_value':
        assert labels == ['Ozone (ppbv)', 'CO (ppbv)']
    else:
        assert revised is lines and not labels
        assert warnings == (('ocr_axis_timeout',) if defect == 'timeout' else ('ocr_axis_uncertain',))


@pytest.mark.parametrize('limit', ['pixels', 'frames', 'deadline'])
def test_published_axis_checks_limits_before_any_crop(monkeypatch, published_unrefined_sparse_chart,
                                                     published_axis_retry, limit):
    import time
    from PIL import Image
    from sailing_pdf import _ocr_axes
    (command, payload, env), lines = published_unrefined_sparse_chart
    axes, _ = published_axis_retry
    with Image.open(io.BytesIO(payload)) as image:
        monkeypatch.setattr(Image.Image, 'crop', lambda *a, **k: pytest.fail('axis crop allocated past budget'))
        revised, warnings = _ocr_axes.refine_axes(image, lines, (792, 612), axes, command,
            run=lambda *a, **k: pytest.fail('axis OCR started past budget'),
            settings=sailing_pdf.Settings(ocr_languages='eng'), env=env,
            deadline=0 if limit == 'deadline' else time.monotonic() + 30,
            frame_budget=3 if limit == 'frames' else 64, pixel_budget=1 if limit == 'pixels' else 8_000_000)
    assert revised is lines
    assert warnings == (('ocr_axis_timeout',) if limit == 'deadline' else ('ocr_axis_limit_exceeded',))


def test_published_axis_partial_budget_keeps_actual_frame_and_pixel_cost_bounded(
        published_unrefined_sparse_chart, published_axis_retry):
    import time
    from PIL import Image
    from sailing_pdf import _ocr_axes
    (command, payload, env), lines = published_unrefined_sparse_chart
    axes, reply = published_axis_retry
    memo = {}
    with Image.open(io.BytesIO(payload)) as image:
        _revised, warnings = _ocr_axes.refine_axes(image, lines, (792, 612), axes, command,
            run=lambda *a, **k: reply, settings=sailing_pdf.Settings(ocr_languages='eng'), env=env,
            deadline=time.monotonic() + 30, frame_budget=4, pixel_budget=250_000, memo=memo)
    work = memo['ocr_axis_work']
    assert work['frames'] <= 4 and work['pixels'] <= 250_000 and work['probe_pixels'] <= 250_000
    assert work['limited'] and 'ocr_axis_limit_exceeded' in warnings


@pytest.mark.parametrize('angle', [90, 270])
def test_published_axis_label_metadata_and_word_order_survive_geometry_frames(
        published_unrefined_sparse_chart, published_axis_retry, angle):
    import time
    from PIL import Image
    from sailing_pdf import _ocr_axes, _ocr_geometry
    from sailing_pdf.paper_columnfix import TextLine, Word
    (command, payload, env), lines = published_unrefined_sparse_chart
    axes, reply = published_axis_retry
    with Image.open(io.BytesIO(payload)) as image:
        revised, _ = _ocr_axes.refine_axes(image, lines, (792, 612), axes, command,
            run=lambda *a, **k: reply, settings=sailing_pdf.Settings(ocr_languages='eng'), env=env,
            deadline=time.monotonic() + 30)
        rotated, frame = _ocr_geometry.rotate(image, (792, 612), angle, 8_000_000)
        rotated.close()
    labels = [line for line in revised if getattr(line, 'axis_label', False)]
    reading = []
    for line in labels:
        transformed = TextLine(line.text, frame.to_reading(line.bbox))
        transformed.__dict__.update(axis_label=True, words=tuple(
            Word(word.text, frame.to_reading(word.bbox)) for word in line.words))
        reading.append(transformed)
    restored = _ocr_geometry.to_source(reading, frame)
    for original, physical in zip(labels, restored):
        assert physical.axis_label and _ocr_geometry.to_reading(physical, frame).axis_label
        assert original.text == physical.text
        assert [word.text for word in original.words] == [word.text for word in physical.words]
        for first, second in zip(original.words, physical.words):
            for name in ('x0', 'y0', 'x1', 'y1'):
                assert getattr(first.bbox, name) == pytest.approx(getattr(second.bbox, name))


@pytest.mark.parametrize('defect', ['one_variant', 'low_confidence', 'disagreement', 'wrong_digit', 'wrong_prefix', 'timeout'])
def test_published_sparse_code_refuses_unproven_retry_output(published_unrefined_sparse_chart, defect):
    import time
    from PIL import Image
    from sailing_pdf import _ocr, _ocr_regions
    (command, payload, env), lines = published_unrefined_sparse_chart

    def retry(args, pixels, **kwargs):
        if defect == 'timeout':
            raise TimeoutError
        code, output = _ocr.run_bounded(args, pixels, **kwargs)
        rows = list(csv.DictReader(io.StringIO(output.decode('utf-8-sig')), delimiter='\t'))
        for row in rows:
            if row['level'] != '5':
                continue
            if defect == 'one_variant' and row['page_num'] == '2':
                row['level'] = '4'
            elif defect == 'low_confidence':
                row['conf'] = '84'
            elif defect == 'disagreement' and row['page_num'] == '2':
                row['text'] = '_CFv2'
            elif defect == 'wrong_digit':
                row['text'] = '_CFv2'
            elif defect == 'wrong_prefix':
                row['text'] = '_DFv1'
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), delimiter='\t')
        writer.writeheader()
        writer.writerows(rows)
        return code, output.getvalue().encode()

    with Image.open(io.BytesIO(payload)) as image:
        revised, warnings = _ocr_regions.refine_regions(image, lines, (792, 612), [], command,
            run=retry, settings=sailing_pdf.Settings(ocr_languages='eng'), env=env,
            deadline=time.monotonic() + 30, sparse=True)
    assert revised is lines
    assert 'ocr_region_refined' not in warnings
    if defect == 'timeout':
        assert warnings == ('ocr_region_timeout',)


@pytest.mark.parametrize('limit', ['pixels', 'deadline'])
def test_published_sparse_code_checks_budget_before_cropping(monkeypatch, published_unrefined_sparse_chart, limit):
    import time
    from PIL import Image
    from sailing_pdf import _ocr_regions
    (command, payload, env), lines = published_unrefined_sparse_chart
    settings = sailing_pdf.Settings(ocr_languages='eng', max_ocr_pixels=1 if limit == 'pixels' else 8_000_000)
    with Image.open(io.BytesIO(payload)) as image:
        monkeypatch.setattr(Image.Image, 'crop', lambda *a, **k: pytest.fail('crop allocated past budget'))
        revised, warnings = _ocr_regions.refine_regions(image, lines, (792, 612), [], command,
            run=lambda *a, **k: pytest.fail('OCR started past budget'), settings=settings, env=env,
            deadline=0 if limit == 'deadline' else time.monotonic() + 30, sparse=True)
    assert revised is lines
    assert warnings == (('ocr_region_timeout',) if limit == 'deadline' else ('ocr_region_limit_exceeded',))


@pytest.mark.parametrize(('number', 'title'), [(22, 'The Sun-Earth Relationship'),
    (39, 'NASA Observes Solar Eclipses'), (44, 'NASA Key Messages')])
def test_published_white_page_margins_do_not_classify_photographs_as_sparse_charts(monkeypatch, number, title):
    from sailing_pdf import _ocr
    calls, run = [], _ocr.run_bounded

    def traced(command, payload, **kwargs):
        calls.append(command[command.index('--psm') + 1])
        return run(command, payload, **kwargs)

    monkeypatch.setattr(_ocr, 'run_bounded', traced)
    with sailing_pdf.open(real_pdf('nasa-eclipse'), settings=sailing_pdf.Settings(ocr_languages='eng')) as document:
        page = document[number - 1]
        assert title in page.get_text()
        assert calls and calls[0] == '3' and '11' not in calls
        assert not page._memo.get('human_row_containers')


def test_published_korean_assurance_grid_keeps_table_segmentation(monkeypatch):
    from sailing_pdf import _ocr
    calls, run = [], _ocr.run_bounded

    def traced(command, payload, **kwargs):
        calls.append(command[command.index('--psm') + 1])
        return run(command, payload, **kwargs)

    monkeypatch.setattr(_ocr, 'run_bounded', traced)
    with sailing_pdf.open(real_pdf('samsung-korean')) as document:
        page = document[71]
        page.extract()
        assert calls and calls[0] == '6' and '11' not in calls
        assert any(len(group) >= 4 for group in page._memo['ocr_table_groups'])
