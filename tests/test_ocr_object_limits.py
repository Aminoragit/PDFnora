# SPDX-License-Identifier: Apache-2.0
"""Bounded image probes on a pinned published form; metadata faults only."""
from __future__ import annotations

import pytest
import sailing_pdf
from sailing_pdf import _ocr
from test_web_real import real_pdf


@pytest.mark.parametrize('api', ['probe', 'scale'])
@pytest.mark.parametrize('defect', ['top_count', 'negative_top', 'negative_nested', 'cycle', 'shared', 'matrix'])
def test_published_ocr_object_walk_rejects_limits_before_fetch(monkeypatch, api, defect):
    raw = _ocr.pdfium_raw
    with sailing_pdf.open(real_pdf('irs-1040-2025'), settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document._load(0)
        try:
            count = raw.FPDFPage_CountObjects(page.raw)
            form = next(obj for i in range(count) if (obj := raw.FPDFPage_GetObject(page.raw, i))
                and raw.FPDFPageObj_GetType(obj) == raw.FPDF_PAGEOBJ_FORM)
            calls = dict(page_get=0, form_count=0, form_get=0)
            monkeypatch.setattr(raw, 'FPDFPage_CountObjects', lambda *_:
                2_000_000_000 if defect == 'top_count' else -1 if defect == 'negative_top'
                else 2 if defect == 'shared' else 1)

            def page_get(*_):
                calls['page_get'] += 1
                if defect in ('top_count', 'negative_top'):
                    pytest.fail('over-budget/failed count fetched a child')
                return form

            def form_count(*_):
                calls['form_count'] += 1
                return -1 if defect == 'negative_nested' else 1

            def form_get(*_):
                calls['form_get'] += 1
                if defect == 'negative_nested':
                    pytest.fail('failed nested count fetched a child')
                return None if defect == 'shared' else form

            monkeypatch.setattr(raw, 'FPDFPage_GetObject', page_get)
            monkeypatch.setattr(raw, 'FPDFFormObj_CountObjects', form_count)
            monkeypatch.setattr(raw, 'FPDFFormObj_GetObject', form_get)
            if defect == 'matrix':
                monkeypatch.setattr(raw, 'FPDFPageObj_GetMatrix', lambda *_: False)
            if defect == 'shared':
                from sailing_pdf import _ocr_objects
                monkeypatch.setattr(_ocr_objects, 'MAX_OBJECTS', 3)
            memo = {}
            if api == 'probe':
                assert not _ocr.needs_full_page(page, sailing_pdf.Settings(), memo)
            else:
                assert _ocr._scan_scale(page, 300/72, memo=memo) == 300/72
            expected = ('ocr_object_scan_failed' if defect.startswith('negative') or defect == 'matrix'
                        else 'ocr_object_limit_exceeded')
            assert memo['ocr_probe_warning'] == expected
            if defect in ('top_count', 'negative_top'):
                assert calls == dict(page_get=0, form_count=0, form_get=0)
            elif defect == 'negative_nested':
                assert calls == dict(page_get=1, form_count=1, form_get=0)
            elif defect == 'cycle':
                assert calls == dict(page_get=1, form_count=14, form_get=14)
            elif defect == 'matrix':
                assert calls == dict(page_get=1, form_count=0, form_get=0)
            else:
                assert calls == dict(page_get=2, form_count=2, form_get=1)
        finally:
            page.close()


def test_published_ocr_probe_warning_reaches_public_tables_and_strict_mode(monkeypatch):
    from sailing_pdf import _process
    monkeypatch.setattr(_process, 'run_bounded', lambda *_a, **_k: pytest.fail('limited probe started OCR'))
    monkeypatch.setattr(_ocr, 'run_bounded', _process.run_bounded)
    with sailing_pdf.open(real_pdf('irs-1040-2025'), settings=sailing_pdf.Settings(ocr_refine=False)) as document:
        page = document[0]
        page._memo.update(ocr_has_images=False, ocr_probe_warning='ocr_object_limit_exceeded')
        tables = page.find_tables()
        assert tables and 'ocr_object_limit_exceeded' in tables.warnings
        # Isolate the probe-only strict contract from this original's existing
        # table-background diagnostic, which otherwise remains the first warning.
        found, _warnings, used = page._memo['tables']
        page._memo['tables'] = (found, [], used)
        with pytest.raises(ValueError, match='ocr_object_limit_exceeded'):
            page.find_tables(strict=True)
        result = page.extract()
        assert result.text and 'ocr_object_limit_exceeded' in result.diagnostics.warnings
