# SPDX-License-Identifier: Apache-2.0
"""Recheck cached, hash-pinned public PDFs against the existing manual references.

python benchmarks/adversarial_real.py --output docs/adversarial-real-regression.json

No downloads. Selected pages only; reference checks do not certify whole PDFs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=ROOT / '.venv/real-docs')
    parser.add_argument('--output', type=Path, default=ROOT / 'docs/adversarial-real-regression.json')
    parser.add_argument('--case')
    parser.add_argument('--package-root', type=Path)
    args = parser.parse_args()
    manifest = json.loads((ROOT / 'docs/real-document-cases.json').read_text(encoding='utf-8'))
    if args.case:
        if args.package_root:
            sys.path.insert(0, str(args.package_root.resolve()))
        import sailing_pdf
        case = next(c for c in manifest['cases'] if c['id'] == args.case)
        settings = sailing_pdf.Settings(ocr=case['ocr'], ocr_languages=case['languages'])
        with sailing_pdf.open(args.cache / manifest['sources'][case['source']]['filename'], settings=settings) as doc:
            print(json.dumps(doc[case['page'] - 1].extract().to_dict(), ensure_ascii=True))
        return
    from sailing_pdf._process import run_bounded
    from tools.real_document_examples import issue_checks, residual_checks, selected
    for source in manifest['sources'].values():
        if hashlib.sha256((args.cache / source['filename']).read_bytes()).hexdigest() != source['sha256']:
            raise ValueError('source_hash_changed')
    examples, commands = [], []
    for case in manifest['cases']:
        command = [sys.executable, str(Path(__file__).resolve()), '--case', case['id'], '--cache', str(args.cache)]
        if args.package_root:
            command.extend(['--package-root', str(args.package_root.resolve())])
        code, output = run_bounded(command, b'', timeout=30, max_bytes=8 * 1024 * 1024, memory_mb=384)
        if code:
            raise RuntimeError('real_regression_process_failed: ' + case['id'])
        page = json.loads(output)
        blocks = [block for _, block in selected(page, case['crop'])]
        examples.append(dict(case, page_result=page, displayed_text='\n\n'.join(b['content'] for b in blocks)))
        commands.append(command)
    collapse = lambda value: ' '.join(value.split())
    cases = {case['id']: case for case in examples}
    tables = [block for _, block in selected(cases['korean-table']['page_result'], cases['korean-table']['crop'])
              if block['type'] == 'table']
    manual = {
        'korean_native_excerpt_exact': collapse(cases['korean-native']['displayed_text']) == manifest['checks']['korean_native_excerpt'],
        'korean_table_exact': len(tables) == 1 and tables[0]['rows'] == manifest['checks']['korean_table_rows'],
        'archive_excerpt_exact': collapse(cases['archive-scan']['displayed_text']) == manifest['checks']['archive_excerpt'],
    }
    issues, residual = issue_checks(examples, manifest), residual_checks(examples, manifest)
    checks = {**manual, **issues, **residual}
    booleans = {name: value for name, value in checks.items() if type(value) is bool}
    package_root = args.package_root.resolve() if args.package_root else ROOT
    report = {
        'method': 'Existing manually specified excerpts/table cells/order checks, 3 hash-pinned public PDFs, '
                  '10 selected-page cases, one run each. pip OCR runtime and packaged models; no downloads. '
                  'Each case has a 30s/384MiB process-tree limit on Windows. No whole-document accuracy claim.',
        'sources': manifest['sources'], 'commands': commands, 'examples': examples,
        'source_sha256': {str(path.relative_to(package_root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted((package_root / 'sailing_pdf').glob('*')) if path.suffix in ('.py', '.c')},
        'checks': checks, 'summary': {'cases': len(examples), 'reference_checks': len(booleans),
            'passed': sum(booleans.values()), 'failed': [key for key, value in booleans.items() if not value]},
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report['summary']))


if __name__ == '__main__':
    main()
