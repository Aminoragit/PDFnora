# SPDX-License-Identifier: Apache-2.0
"""Independent panel/row precedences and bounded fallback on native pages."""
import hashlib
import json
from collections import Counter
from pathlib import Path

import sailing_pdf
from sailing_pdf import _native_regions as regions, paper_columnfix as core
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


def source(name):
    entries = [s for manifest in ('web-real-corpus.json', 'web-real-forms-corpus.json',
                                  'web-real-two-column-corpus.json')
               for s in json.loads((ROOT / 'docs' / manifest).read_text(encoding='utf-8'))['sources']]
    if name == 'dinov2-v2.pdf':
        # Pinned in pdf-objective-evidence-2026-10-30.json (a separate corpus).
        info = {'sha256': '3add205547f3ece5fb1ac7a91720aa9fabf02d9cde29a096643ff022449f3e91'}
    else:
        info = next(s for s in entries if s['filename'] == name)
    path = cached('web-real-corpus', name)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == info['sha256']
    return path


def page(name, number):
    with sailing_pdf.open(source(name), settings=sailing_pdf.Settings(ocr='off')) as doc:
        p = doc[number - 1]
        result, words = p.extract(), p.get_text('words')
    return result, words


def test_report_sidebar_completes_before_body_heading():
    result, _ = page('samsung-korean.pdf', 12)
    text = result.text
    assert text.index('추진체계 및 주요성과') < text.index('추진체계', text.index('추진체계 및 주요성과') + 1)
    assert text.index('Governance and Major Progress') < text.index('삼성전자 최고 의사결정기구')


def test_each_chart_finishes_before_the_next_and_shared_source_follows_both():
    result, _ = page('kdi-outlook.pdf', 19)
    text = result.text
    assert text.index('국내 주요 시장금리') < text.index('국고채(3년)') < text.index('실질구매력과 실질임금 증가율 추이')
    assert text.index('실질임금') < text.index('자료: 한국은행; 통계청; 고용노동부.')


def test_infographic_explanatory_boxes_are_not_interleaved():
    result, _ = page('ipcc-synthesis.pdf', 33)
    text = result.text
    assert text.index('Limited adaptation (failure') < text.index('The SSP1 pathway illustrates')
    assert text.index('investment in health systems)') < text.index('The SSP1 pathway illustrates')


def test_poster_columns_keep_whole_panels_and_nested_numbered_sections():
    result, _ = page('cern-poster.pdf', 1)
    text = result.text
    assert result.diagnostics.kind == 'native_panels'
    assert text.index('Why the ME0 detector?') < text.index('Mechanical design and Construction')
    assert text.index('1)') < text.index('2)') < text.index('3)') < text.index('4)')
    assert text.index('Acknowledgement') < text.index('Bibliography')


def test_form_rows_and_margin_notes_have_separate_ownership():
    result, words = page('irs-1040-2025.pdf', 1)
    text = result.text
    assert text.index('Tax-exempt interest') < text.index('Taxable interest') < text.index('Qualified dividends')
    assert text.index('IRA distributions') < text.index('Pensions and annuities')
    assert any(b.content == 'Attach Form(s) W-2 here. Also attach Forms W-2G and 1099-R if tax was withheld.'
               for b in result.blocks)
    # No glyph disappears through row decomposition or note grouping.
    with sailing_pdf.open(source('irs-1040-2025.pdf'), settings=sailing_pdf.Settings(ocr='off')) as doc:
        p = doc._load(0)
        try:
            glyphs, _ = core._characters(p, doc.settings)
        finally:
            p.close()
    assert Counter(c for g in glyphs for c in g.char if not c.isspace()) == Counter(
        c for w in words for c in w[4] if not c.isspace())


def test_form_instruction_text_precedes_the_field_labels_beside_it():
    # IRS W-9 (Rev. March 2024) p1, part I: wrapped instructions left, SSN/EIN boxes right.
    path = cached('real-docs', 'w9.pdf')
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        '2d420cbb4123dcf1fb82595b2359cfbb5d81f00b9df9d359fcc7af361d093f53')
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr='off')) as doc:
        blocks = [b.content for b in doc[0].extract().blocks]
    tin = next(i for i, b in enumerate(blocks) if b.startswith('Enter your TIN'))
    assert blocks[tin].endswith('see How to get a TIN, later.')
    assert blocks[tin + 1].startswith('Note: If the account is in more than one name')
    assert blocks[tin + 2:tin + 4] == ['Social security number', '–']
    assert 'Employer identification number' in blocks[tin + 2:tin + 8]


def test_contents_label_value_rows_remain_together():
    result, _ = page('boe-stability.pdf', 5)
    assert '4: In focus – Contributing to sustainable growth 44' in result.text


def test_numeric_score_matrix_keeps_row_order_instead_of_becoming_charts():
    result, _ = page('dinov2-v2.pdf', 8)
    text = result.text
    assert text.index('iBOT') < text.index('72.9') < text.index('82.3') < text.index('74.5')


def test_side_by_side_table_runs_keep_their_footnotes_and_cells():
    result, _ = page('samsung-korean.pdf', 56)
    tables = [b for b in result.blocks if b.type == 'table']
    assert len(tables) == 4
    assert all(b.rows and b.cells for b in tables)
    assert '지역별 매출' in tables[2].content
    assert '경제 가치 분배' in tables[3].content
    assert result.text.index('아시아&아프리카에 중국도 합산') < result.text.index('경제 가치 분배')


def test_channel_budget_preserves_the_previous_layout(monkeypatch):
    rows = [[core._PyGlyph(i * 2 + j, 'x', x, i * 12, x + 5, i * 12 + 9, True)
             for j, x in enumerate((0, 100))] for i in range(10)]
    assert regions.channels(rows)
    monkeypatch.setattr(regions, 'MAX_CHANNEL_WORK', 1)
    work = {}
    assert regions.channels(rows, work=work) == []
    assert work['limited']
