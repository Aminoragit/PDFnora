# SPDX-License-Identifier: Apache-2.0
"""Compare an actual published PowerPoint/PDF pair without generating inputs.

The visible grid on slide 7 ends above its final unbordered note; that note is
checked in page text. Other tables follow the original OOXML cell matrices.
Shape-text presence is diagnostic: hidden/off-slide shapes require visual review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
import zipfile
import time
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
NS = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
      'p': 'http://schemas.openxmlformats.org/presentationml/2006/main'}


def normalized(text):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', text))


def paragraph_text(node):
    return ''.join(item.text or '' for item in node.findall('.//a:t', NS))


def main():
    import sailing_pdf
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=ROOT / '.venv/web-real-corpus')
    parser.add_argument('--manifest', type=Path, default=ROOT / 'docs/web-real-corpus.json')
    parser.add_argument('--references', type=Path, default=ROOT / 'docs/web-real-reference-cases.json')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--case', help=argparse.SUPPRESS)
    parser.add_argument('--manual', action='store_true', help='Check independently transcribed PDF references')
    parser.add_argument('--ocr', choices=['off','auto'], default='off', help='Recognition for the original PowerPoint/PDF pair')
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding='utf-8'))
    sources = {entry['id']:entry for entry in manifest['sources']}
    if args.case:
        cases = json.loads(args.references.read_text(encoding='utf-8'))['cases']
        case = next(case for case in cases if case['id'] == args.case)
        source = sources[case['source']]
        path = args.cache / source['filename']
        if hashlib.sha256(path.read_bytes()).hexdigest() != source['sha256']:
            raise ValueError('source_hash_changed')
        started = time.perf_counter()
        with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr=case['ocr'], ocr_languages=(
                'kor+eng' if case['source'] in ('samsung-korean','kdi-outlook') else 'eng'))) as document:
            page = document[case['page'] - 1]
            result = page.extract()
            text = normalized(result.text)
            checks = {}
            anchors = [normalized(value) for value in case.get('anchors', [])]
            positions = [text.find(anchor) for anchor in anchors]
            if anchors:
                checks['anchors_present'] = all(position >= 0 for position in positions)
                checks['anchors_ordered'] = all(position >= 0 for position in positions) and positions == sorted(positions)
            available_positions = [position for position in positions if position >= 0]
            if 'contains' in case:
                checks['specified_text_present'] = all(normalized(value) in text for value in case['contains'])
            if 'not_contains' in case:
                checks['covered_text_excluded'] = all(normalized(value) not in text for value in case['not_contains'])
            if any(key in case for key in ('absent_words', 'absent_word_regions', 'present_word_regions')):
                words = page.get_text('words')
                if 'absent_words' in case:
                    values = {normalized(word[4]) for word in words}
                    checks['covered_words_excluded'] = all(normalized(value) not in values for value in case['absent_words'])
                if 'absent_word_regions' in case:
                    checks['covered_region_words_excluded'] = all(not any(
                        normalized(word[4]) in {normalized(value) for value in region['words']}
                        and region['box'][0] <= (word[0] + word[2]) / 2 <= region['box'][2]
                        and region['box'][1] <= (word[1] + word[3]) / 2 <= region['box'][3]
                        for word in words) for region in case['absent_word_regions'])
                if 'present_word_regions' in case:
                    checks['visible_region_words_complete'] = all(all(any(
                        normalized(word[4]) == normalized(value)
                        and region['box'][0] <= (word[0] + word[2]) / 2 <= region['box'][2]
                        and region['box'][1] <= (word[1] + word[3]) / 2 <= region['box'][3]
                        for word in words) for value in region['words']) for region in case['present_word_regions'])
            tables = page.find_tables()
            if 'present_text_regions' in case:
                checks['visible_region_text_blocks_complete'] = all(any(
                    block.type == 'text' and normalized(block.content) == normalized(region['text'])
                    and region['box'][0] <= (block.rect.x0 + block.rect.x1) / 2 <= region['box'][2]
                    and region['box'][1] <= block.rect.center_y <= region['box'][3]
                    for block in result.blocks) for region in case['present_text_regions'])
            if 'table_shape' in case:
                checks['table_shape'] = any([len(table.rows),len(table.rows[0])] == case['table_shape'] for table in tables)
            if 'no_table_regions' in case:
                checks['figures_not_tables'] = all(not any(
                    min(table.bbox.x1, box[2]) - max(table.bbox.x0, box[0]) > 1
                    and min(table.bbox.y1, box[3]) - max(table.bbox.y0, box[1]) > 1
                    for table in tables) for box in case['no_table_regions'])
            if 'table_row' in case:
                checks['table_row_exact'] = any([normalized(cell) for cell in row] == [normalized(cell) for cell in case['table_row']]
                                                for table in tables for row in table.rows)
            if 'max_chars' in case:
                checks['no_large_photo_texture_transcript'] = len(result.text) <= case['max_chars']
            print(json.dumps(dict(id=case['id'], source=case['source'], page=case['page'], ocr=case['ocr'],
                seconds=time.perf_counter() - started, checks=checks, passed=all(checks.values()),
                anchor_positions=positions, missing_anchor_indices=[i for i,pos in enumerate(positions) if pos < 0],
                present_anchors_ordered=available_positions == sorted(available_positions),
                warnings=list(result.diagnostics.warnings), text_chars=len(result.text)), ensure_ascii=True))
        return
    if args.manual:
        from sailing_pdf._process import run_bounded
        cases = json.loads(args.references.read_text(encoding='utf-8'))['cases']
        reports = []
        for case in cases:
            try:
                code, data = run_bounded([sys.executable,str(Path(__file__).resolve()),'--output',str(args.output),
                    '--case',case['id'],'--cache',str(args.cache), '--manifest', str(args.manifest),
                    '--references', str(args.references)], b'',timeout=45,memory_mb=512,max_bytes=100000)
                if code:
                    raise RuntimeError('manual_reference_worker_failed')
                report = json.loads(data)
            except Exception as error:
                report = dict(id=case['id'], error=str(error), passed=False)
            reports.append(report)
            print(json.dumps(report,ensure_ascii=False),flush=True)
        hashes = {str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in (ROOT / 'sailing_pdf').glob('*') if path.suffix in ('.py','.c')}
        args.output.write_text(json.dumps(dict(method='Rendered real-page anchors and visible cell references; '
            'one bounded subprocess per selected original page; not complete-document accuracy.',
            cases=reports,source_sha256=hashes,
            reference_sha256=hashlib.sha256(args.references.read_bytes()).hexdigest(),
            input_sha256={case['source']:sources[case['source']]['sha256'] for case in cases},
            summary=dict(total=len(reports),passed=sum(c['passed'] for c in reports))),
            ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        return
    for key in ('tempo-paired-pdf', 'tempo-paired-pptx'):
        path = args.cache / sources[key]['filename']
        if hashlib.sha256(path.read_bytes()).hexdigest() != sources[key]['sha256']:
            raise ValueError('source_hash_changed')
    shape_checks, table_checks = [], []
    with zipfile.ZipFile(args.cache / 'tempo-paired.pptx') as archive, sailing_pdf.open(
            args.cache / 'tempo-paired.pdf', settings=sailing_pdf.Settings(ocr=args.ocr,ocr_languages='eng')) as document:
        for number in range(1, len(document) + 1):
            root = ET.fromstring(archive.read(f'ppt/slides/slide{number}.xml'))
            page = document[number - 1]
            result = page.extract()
            body = normalized(result.text)
            expected = [paragraph_text(paragraph) for shape in root.findall('.//p:sp', NS)
                        for paragraph in shape.findall('.//a:p', NS)]
            expected = [text for text in expected if len(normalized(text)) >= 4]
            shape_checks.append(dict(page=number, paragraphs=len(expected),
                found=sum(normalized(text) in body for text in expected),
                missing=[dict(chars=len(text), sha256=hashlib.sha256(text.encode()).hexdigest())
                         for text in expected if normalized(text) not in body]))
            tables = page.find_tables()
            for source_table in root.findall('.//a:tbl', NS):
                rows = [[' '.join(paragraph_text(paragraph) for paragraph in cell.findall('.//a:p', NS))
                         for cell in row.findall('a:tc', NS)] for row in source_table.findall('a:tr', NS)]
                note = rows[-1][0] if number == 7 else None
                grid = rows[:-1] if note else rows
                target = [[normalized(cell) for cell in row] for row in grid]
                exact = any([[normalized(cell) for cell in row] for row in table.rows] == target for table in tables)
                same_shape = [table for table in tables if len(table.rows)==len(grid) and len(table.rows[0])==len(grid[0])]
                matching_cells = max((sum(normalized(actual)==expected for row, desired in zip(table.rows,target)
                                         for actual, expected in zip(row,desired)) for table in same_shape),default=0)
                check = dict(page=number, expected_grid=[len(grid),len(grid[0])],
                    parsed_grids=[[len(table.rows),len(table.rows[0])] for table in tables],
                    grid_exact=exact, structure_exact=bool(same_shape),
                    matching_cells=matching_cells, expected_cells=sum(map(len,grid)), warnings=list(tables.warnings))
                if note:
                    check['unbordered_note_retained'] = normalized(note) in body
                if number == 19:
                    title = normalized('TEMPO science team')
                    check['slide_title_outside_table'] = title in body and all(title not in normalized(table.content) for table in tables)
                table_checks.append(check)
    hashes = {str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest()
              for path in (ROOT / 'sailing_pdf').glob('*') if path.suffix in ('.py','.c')}
    report = dict(method=__doc__, ocr=args.ocr, source_sha256=hashes,
        input_sha256={key:sources[key]['sha256'] for key in ('tempo-paired-pdf','tempo-paired-pptx')},
        shapes=shape_checks, tables=table_checks,
        summary=dict(shape_paragraphs=sum(item['paragraphs'] for item in shape_checks),
                     shape_paragraphs_found=sum(item['found'] for item in shape_checks),
                     tables=len(table_checks), exact_tables=sum(item['grid_exact'] for item in table_checks),
                     exact_structures=sum(item['structure_exact'] for item in table_checks),
                     matching_cells=sum(item['matching_cells'] for item in table_checks),
                     expected_cells=sum(item['expected_cells'] for item in table_checks)))
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report['summary']))
    print(json.dumps(table_checks))


if __name__ == '__main__':
    main()
