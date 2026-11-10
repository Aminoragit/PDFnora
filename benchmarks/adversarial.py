# SPDX-License-Identifier: Apache-2.0
"""Independent PDF/OCR stress corpus with explicit text and resource measurements.

python benchmarks/adversarial.py --output docs/adversarial-after.json --repeats 3 --single-core

Test-only dependencies: reportlab, pypdf, Pillow, psutil. Every extraction runs in
a bounded disposable process tree. Failed recognition remains in the report.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import random
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from importlib.metadata import version as package_version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def fixtures(directory):
    from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    from benchmarks.self_audit import _font

    directory.mkdir(parents=True, exist_ok=True)
    cases = []

    def add(name, path, expected, **options):
        cases.append(dict(name=name, path=str(path), expected=expected, **options))

    def scan(name, image, text, *, tiles=1, native="", nested=0):
        path = directory / (name + '.pdf')
        pdf = canvas.Canvas(str(path), pagesize=(600, 800))
        for level in range(nested):
            pdf.beginForm('form' + str(level))
        for index in range(tiles):
            top, bottom = image.height * index // tiles, image.height * (index + 1) // tiles
            with image.crop((0, top, image.width, bottom)) as tile:
                pdf.drawImage(ImageReader(tile), 0, 800 - bottom * 800 / image.height,
                              width=600, height=(bottom - top) * 800 / image.height)
        for level in reversed(range(nested)):
            pdf.endForm()
            pdf.doForm('form' + str(level))
        if native:
            pdf.setFont('Helvetica', 12)
            pdf.drawString(35, 770, native)
        pdf.save()
        add(name, path, (native + '\n' if native else '') + text, category='ocr')
        return path

    english = '\n'.join(f'Record {i:03d}: balance {i * 17}.25 units.' for i in range(1, 13))
    image = Image.new('L', (1200, 1600), 255)
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(english.splitlines()):
        draw.text((70, 180 + i * 100), line, font=_font(32), fill=0)
    scan('scan_clean', image, english)
    for tiles in (6, 12, 24):
        scan(f'scan_tiled_{tiles}', image, english, tiles=tiles)
    scan('scan_nested_10', image, english, nested=10)
    scan('scan_hybrid', image, english, native='Native heading for a scanned document')
    for angle in (90, 180, 270):
        with image.rotate(angle, expand=False, fillcolor=255) as rotated:
            # 90/270 clip some source ink: use a square inset to avoid clipping.
            if angle in (90, 270):
                with image.resize((900, 1200)) as inset:
                    with Image.new('L', image.size, 255) as padded:
                        padded.paste(inset, (150, 200))
                        with padded.rotate(angle, fillcolor=255) as safe:
                            scan(f'scan_sideways_{angle}', safe, english)
            else:
                scan('scan_upside_down', rotated, english)
    for angle in (7, 15):
        with image.rotate(angle, expand=True, fillcolor=255) as tilted:
            with ImageOps.pad(tilted, image.size, color=255) as padded:
                scan(f'scan_skew_{angle}', padded, english)
    with ImageOps.invert(image) as negative:
        scan('scan_inverted', negative, english)
    with image.point(lambda p: 205 + p * 45 // 255) as faded:
        scan('scan_low_contrast', faded, english)
    with image.filter(ImageFilter.GaussianBlur(1.4)) as blurred:
        scan('scan_blurred', blurred, english)
    with image.resize((450, 600)) as low:
        scan('scan_54dpi', low, english)
    rng = random.Random(82731)
    noisy = image.copy()
    noise = ImageDraw.Draw(noisy)
    for _ in range(18000):
        noise.point((rng.randrange(noisy.width), rng.randrange(noisy.height)), fill=rng.randrange(80, 220))
    scan('scan_speckled', noisy, english)
    noisy.close()
    # No ink: must not hallucinate words, even when a raster covers the page.
    with Image.new('L', image.size, 255) as blank:
        scan('scan_blank', blank, '')
    korean_font = Path('C:/Windows/Fonts/malgun.ttf')
    if korean_font.is_file():
        korean = '\n'.join(f'문서 {i:03d}: 정확한 금액 {i * 17}.25원 확인.' for i in range(1, 9))
        with Image.new('L', image.size, 255) as kor:
            kd = ImageDraw.Draw(kor)
            for i, line in enumerate(korean.splitlines()):
                kd.text((70, 200 + i * 135), line, font=ImageFont.truetype(str(korean_font), 34), fill=0)
            scan('scan_korean_unseen', kor, korean)
            cases[-1]['languages'] = 'kor+eng'
    image.close()

    for name, pages, rows, graphics in (('native_200_pages', 200, 40, 0),
                                       ('native_dense', 1, 400, 0),
                                       ('native_30000_paths', 1, 20, 30000)):
        path = directory / (name + '.pdf')
        pdf = canvas.Canvas(str(path), pagesize=(600, 800))
        expected = []
        for page in range(pages):
            pdf.setFont('Helvetica', 1 if rows > 100 else 9)
            for row in range(rows):
                text = f'Page {page:03d} row {row:03d} preserves 123.45 and punctuation.'
                expected.append(text)
                pdf.drawString(35, 760 - row * (1.8 if rows > 100 else 17), text)
            for index in range(graphics):
                pdf.line(index % 500, index % 700, index % 500 + 2, index % 700 + 2)
            pdf.showPage()
        pdf.save()
        add(name, path, '\n'.join(expected), category='native', tables=False)

    seed = Path(cases[-3]['path'])
    for rotation in (90, 180, 270):
        writer = PdfWriter()
        writer.add_page(PdfReader(seed).pages[0].rotate(rotation))
        path = directory / f'native_rotate_{rotation}.pdf'
        writer.write(str(path))
        add(f'native_rotate_{rotation}', path,
            '\n'.join(f'Page 000 row {row:03d} preserves 123.45 and punctuation.' for row in range(40)),
            category='native')

    writer = PdfWriter()
    writer.add_page(PdfReader(seed).pages[0])
    writer.encrypt('correct-password')
    encrypted = directory / 'encrypted.pdf'
    writer.write(str(encrypted))
    add('encrypted_correct', encrypted, '\n'.join(f'Page 000 row {r:03d} preserves 123.45 and punctuation.' for r in range(40)),
        password='correct-password', category='native')
    add('encrypted_wrong', encrypted, '', password='wrong', error='pdf_password_invalid', category='rejection')
    add('page_limit', seed, '', settings={'max_pages': 3}, error='page_limit_exceeded', category='rejection')
    add('character_limit', seed, '', settings={'max_chars_per_page': 100}, error='char_limit_exceeded', category='rejection')
    add('output_limit', seed, '', settings={'max_output_chars': 100}, error='output_limit_exceeded', category='rejection')
    add('ocr_pixel_limit', directory / 'scan_clean.pdf', '', settings={'max_ocr_pixels': 1000},
        warning='ocr_pixel_limit_exceeded', category='rejection')
    # Mutations are deterministic and must finish or fail inside the outer deadline.
    data = (directory / 'scan_clean.pdf').read_bytes()
    for index in range(32):
        mutated = bytearray(data)
        if index < 8:
            mutated = mutated[:max(1, len(data) * (index + 1) // 9)]
        else:
            for _ in range(1 + index * 2):
                mutated[rng.randrange(len(mutated))] = rng.randrange(256)
        path = directory / f'mutation_{index:02d}.pdf'
        path.write_bytes(mutated)
        add(f'mutation_{index:02d}', path, '', category='mutation', settings={'ocr': 'off'}, tables=False)
    # Shuffled source order makes quarter-turn tests measure column recovery,
    # rather than merely retaining text already stored in the desired sequence.
    for columns in (2, 3):
        for heading, suffix in (('Native column heading', ''), ('Summary', '_short')):
            buffer = io.BytesIO()
            pdf = canvas.Canvas(buffer, pagesize=(600, 800))
            pdf.setFont('Helvetica-Bold', 14)
            pdf.drawCentredString(300, 765, heading)
            pdf.setFont('Helvetica', 7.8)
            for row in range(10):
                for column in reversed(range(columns)):
                    pdf.drawString(30 + column * (550 / columns), 725 - row * 19,
                        f'Article {column * 10 + row + 1:03d}. Every item keeps its order.')
            pdf.save()
            expected = heading + '\n' + '\n'.join(
                f'Article {number:03d}. Every item keeps its order.' for number in range(1, columns * 10 + 1))
            for rotation in (90, 180, 270):
                for flatten in (False, True):
                    writer = PdfWriter()
                    page = writer.add_page(PdfReader(buffer).pages[0])
                    page.rotate(rotation)
                    if flatten:
                        page.transfer_rotation_to_content()
                    name = f'native_columns_{columns}_{rotation}_{"content" if flatten else "metadata"}{suffix}'
                    path = directory / f'{name}.pdf'
                    writer.write(str(path))
                    add(name, path, expected, category='native', settings={'ocr': 'off'}, tables=False)
    # Independent payloads exercise equivalent layouts in very different PDF units.
    for scale in (.001, .01, .1, 1000.):
        buffer = io.BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=(600 * scale, 800 * scale), invariant=True)
        pdf.scale(scale, scale)
        pdf.setFont('Helvetica-Bold', 16)
        pdf.drawCentredString(300, 765, 'Manifest')
        pdf.setFont('Helvetica', 8.2)
        for row in range(12):
            for column in (1, 0):
                pdf.drawString(30 + column * 275, 725 - row * 19,
                    f'Parcel {column * 12 + row + 1:03d}. Keep this column in its own reading sequence.')
        pdf.save()
        expected = 'Manifest\n' + '\n'.join(
            f'Parcel {number:03d}. Keep this column in its own reading sequence.' for number in range(1, 25))
        for rotation in (0, 90, 180, 270):
            writer = PdfWriter()
            writer.add_page(PdfReader(buffer).pages[0]).rotate(rotation)
            name = f'geometry_units_{scale}_{rotation}'
            path = directory / f'{name}.pdf'
            writer.write(str(path))
            add(name, path, expected, category='native', settings={'ocr': 'off'})
    from pypdf.generic import RectangleObject
    table_rows = (('Item', 'Amount'), ('D4', '470.80'), ('E5', '520.40'), ('F6', '630.90'))
    for scale in (.01, 1.):
        buffer = io.BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=(600 * scale, 800 * scale), invariant=True)
        pdf.scale(scale, scale)
        pdf.setFont('Helvetica', 12)
        pdf.drawString(40, 760, 'Inventory totals')
        for x in (40, 280, 540):
            pdf.line(x, 500, x, 620)
        for y in (500, 530, 560, 590, 620):
            pdf.line(40, y, 540, y)
        for row, values in enumerate(table_rows):
            for column, value in enumerate(values):
                pdf.drawString(55 + column * 240, 600 - row * 30, value)
        pdf.drawString(40, 450, 'Approved for filing')
        pdf.save()
        expected = 'Inventory totals\n' + '\n'.join(' | '.join(row) for row in table_rows) + '\nApproved for filing'
        for rotation in (0, 90, 180, 270):
            for crop in (False, True):
                writer = PdfWriter()
                page = writer.add_page(PdfReader(buffer).pages[0])
                if crop:
                    page.cropbox = RectangleObject((10 * scale, 100 * scale, 590 * scale, 790 * scale))
                page.rotate(rotation)
                name = f'geometry_table_{scale}_{rotation}_{"crop" if crop else "full"}'
                path = directory / f'{name}.pdf'
                writer.write(str(path))
                add(name, path, expected, category='native', settings={'ocr': 'off'})
    for width in (10000000, 1000000000):
        name = f'geometry_wide_{width}'
        path = directory / f'{name}.pdf'
        pdf = canvas.Canvas(str(path), pagesize=(width, 800), invariant=True)
        for row in range(8):
            for column in (2, 1, 0):
                text = pdf.beginText(width * .05 + column * width * .3, 740 - row * 20)
                text.setFont('Helvetica', 9)
                text.setHorizScale(width * .1)
                text.textLine(f'Entry {column * 8 + row + 1:03d}. Native words stay in their own column.')
                pdf.drawText(text)
        pdf.save()
        expected = '\n'.join(f'Entry {number:03d}. Native words stay in their own column.' for number in range(1, 25))
        add(name, path, expected, category='native', settings={'ocr': 'off'}, tables=False)
    return cases


def child(job, single_core):
    if single_core:
        import psutil
        process = psutil.Process()
        process.cpu_affinity([process.cpu_affinity()[0]])
    if job.get('package_root'):
        sys.path.insert(0, job['package_root'])
    import sailing_pdf
    if job.get('sweep_probe'):
        import tracemalloc
        from sailing_pdf import paper_columnfix as core
        lines = [core.TextLine('The original sentence contains enough prose words.',
                    core.Box(50000 + column * 300000, row * 20,
                             200000 + column * 300000, row * 20 + 10))
                 for column in range(3) for row in range(12)]
        tracemalloc.start()
        started = time.perf_counter()
        columns = core._prose_columns(lines, 1000000, core.Settings())
        seconds = time.perf_counter() - started
        _current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        assert columns == [(50000, 200000), (350000, 500000), (650000, 800000)]
        print(json.dumps({'seconds': seconds, 'peak_traced_bytes': peak, 'columns': columns,
            'package_file': str(core.__file__), 'source_sha256': hashlib.sha256(Path(core.__file__).read_bytes()).hexdigest()}))
        return
    if job.get('median_probe'):
        from sailing_pdf import paper_columnfix as core
        count = 200000
        glyphs = [core.Glyph(i, 'M', i % 100, i // 100 * 20,
                             i % 100 + .5, i // 100 * 20 + 10) for i in range(count)]
        started = time.perf_counter()
        rows = core._text_rows(glyphs)
        print(json.dumps({'seconds': time.perf_counter() - started, 'glyphs': count,
            'rows': len(rows), 'native_core': core._native is not None,
            'package_file': str(core.__file__)}))
        return
    if job.get('queue_probe'):
        import ast
        import subprocess
        import tempfile
        from PIL import Image
        from sailing_pdf import extraction
        asset_class = extraction._Assets
        if job['queue_probe'] == 'head':
            source = subprocess.check_output(['git', 'show', 'HEAD:sailing_pdf/extraction.py'], cwd=ROOT)
            node = next(n for n in ast.parse(source).body if isinstance(n, ast.ClassDef) and n.name == '_Assets')
            namespace = vars(extraction).copy()
            exec(compile(ast.Module(body=[node], type_ignores=[]), '<HEAD _Assets>', 'exec'), namespace)
            asset_class = namespace['_Assets']
        started = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix='sailing-queue-') as directory:
            assets = asset_class(Path(directory), sailing_pdf.Settings())
            def slow_encoder(image, _name):
                try:
                    time.sleep(.2)  # A slow encoder/disk makes queue residency observable.
                finally:
                    image.close()
            assets._encode_png = slow_encoder
            try:
                for index in range(12):
                    assets.png(Image.new('RGB', (2400, 2400), (index, 50, 100)), f'page-{index:04d}.png')
            finally:
                assets.finish()
        print(json.dumps({'seconds': time.perf_counter() - started, 'queue_probe': job['queue_probe']}))
        return
    options = dict(ocr_languages=job.get('languages', 'eng'), isolation_timeout=15, isolation_memory_mb=384)
    options.update(job.get('settings', {}))
    started = time.perf_counter()
    try:
        result = sailing_pdf.extract(job['path'], password=job.get('password', ''),
            settings=sailing_pdf.Settings(**options), tables=job.get('tables', True), isolated=True)
        value = {'text': result.text, 'pages': len(result.pages), 'warnings': sorted({
            warning for page in result.pages for warning in page.diagnostics.warnings})}
    except Exception as error:
        value = {'error': str(error), 'error_type': type(error).__name__}
    value['seconds'] = time.perf_counter() - started
    print(json.dumps(value, ensure_ascii=True))


def measure(job, single_core):
    import psutil
    import subprocess
    from sailing_pdf._process import _WindowsJob
    child_job = {key: value for key, value in job.items() if key not in ('expected',)}
    command = [sys.executable, str(Path(__file__).resolve()), '--child', json.dumps(child_job)]
    if single_core:
        command.append('--single-core')
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        start_new_session=os.name != 'nt', creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    job_handle = _WindowsJob(process, 512) if os.name == 'nt' else None
    monitor, peak, cpu = psutil.Process(process.pid), 0, {}
    deadline = time.monotonic() + 25
    timed_out = False
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(process.communicate)
            while process.poll() is None:
                if time.monotonic() > deadline:
                    timed_out = True
                    if job_handle:
                        job_handle.close()
                    else:
                        import signal
                        os.killpg(process.pid, signal.SIGKILL)
                    break
                try:
                    rss = 0
                    for item in [monitor, *monitor.children(recursive=True)]:
                        try:
                            rss += item.memory_info().rss
                            times = item.cpu_times()
                            cpu[item.pid] = max(cpu.get(item.pid, 0), times.user + times.system)
                        except psutil.Error:
                            pass
                    peak = max(peak, rss)
                except psutil.Error:
                    pass
                time.sleep(.01)
            stdout, stderr = pending.result(timeout=5)
        if timed_out:
            value = {'error': 'audit_timeout'}
        elif process.returncode:
            value = {'error': 'audit_process_failed', 'returncode': process.returncode,
                     'stderr': stderr.decode(errors='replace')[-1000:]}
        else:
            value = json.loads(stdout)
        return dict(value, peak_tree_rss_mib=round(peak / 2**20, 2), sampled_tree_cpu_seconds=round(sum(cpu.values()), 4))
    finally:
        if job_handle:
            job_handle.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'docs/adversarial.json')
    parser.add_argument('--keep', type=Path, default=ROOT / '.venv/adversarial')
    parser.add_argument('--repeats', type=int, default=1)
    parser.add_argument('--single-core', action='store_true')
    parser.add_argument('--case-prefix', help='Run only matching fixture names')
    parser.add_argument('--child')
    parser.add_argument('--package-root', type=Path, help='Measure an independently built baseline checkout')
    parser.add_argument('--baseline-root', type=Path, help='Also compare native median performance against this checkout')
    parser.add_argument('--sweep-baseline-root', type=Path, help='Compare width-independent prose-column work against this checkout')
    args = parser.parse_args()
    if args.child:
        child(json.loads(args.child), args.single_core)
        return
    if args.repeats < 1:
        parser.error('--repeats must be positive')
    from benchmarks.resilience import _cer
    import sailing_pdf
    results = []
    cases = [case for case in fixtures(args.keep)
             if args.case_prefix is None or case['name'].startswith(args.case_prefix)]
    if not cases:
        parser.error('no matching cases')
    for case in cases:
        if args.package_root:
            case['package_root'] = str(args.package_root.resolve())
        measurements = [measure(case, args.single_core) for _ in range(
            1 if case['category'] in ('mutation', 'rejection') else args.repeats)]
        last = measurements[-1]
        text = last.get('text', '')
        normalize = lambda value: ' '.join(value.split())
        expected = case['expected']
        exact = normalize(expected) == normalize(text) and 'error' not in last
        recall = sum(line in normalize(text) for line in expected.splitlines()) / max(1, len(expected.splitlines()))
        if case.get('order_required') is False:
            exact = sorted(expected.split()) == sorted(text.split()) and 'error' not in last
        def passes(measurement):
            if 'error' in case:
                return measurement.get('error') == case['error']
            if 'warning' in case:
                return case['warning'] in measurement.get('warnings', [])
            if case['category'] == 'mutation':
                return measurement.get('error') not in ('audit_timeout', 'audit_process_failed',
                    'isolation_timeout', 'isolated_process_failed')
            if 'error' in measurement:
                return False
            if case.get('order_required') is False:
                return sorted(expected.split()) == sorted(measurement.get('text', '').split())
            return normalize(expected) == normalize(measurement.get('text', ''))
        run_passes = [passes(measurement) for measurement in measurements]
        result = dict(name=case['name'], category=case['category'], passed=all(run_passes),
            all_runs_passed=all(run_passes), run_passes=run_passes,
            fixture_sha256=hashlib.sha256(Path(case['path']).read_bytes()).hexdigest(),
            text_exact=exact, line_recall=recall,
            cer_ignore_whitespace_case=(0.0 if normalize(expected).casefold() == normalize(text).casefold()
                else _cer(expected, text) if len(expected) < 20000 else None) if expected else None,
            median_seconds=round(statistics.median(m.get('seconds', 25) for m in measurements), 4),
            max_tree_rss_mib=max(m['peak_tree_rss_mib'] for m in measurements),
            recognition_stable=all((m.get('text'), m.get('error')) ==
                                   (last.get('text'), last.get('error')) for m in measurements), runs=measurements)
        for measurement in measurements:
            if len(measurement.get('text', '')) > 20000:
                full_text = measurement.pop('text')
                measurement.update(text_chars=len(full_text), text_preview=full_text[:1000],
                                   text_sha256=hashlib.sha256(full_text.encode('utf-8')).hexdigest())
        results.append(result)
        print(json.dumps({k: result[k] for k in ('name', 'passed', 'median_seconds', 'max_tree_rss_mib')}), flush=True)
    queue_comparison = {} if args.package_root or args.case_prefix else {version: [measure({'queue_probe': version}, args.single_core)
        for _ in range(args.repeats)] for version in ('head', 'current')}
    median_comparison = {}
    if args.baseline_root:
        for version in ('head', 'current'):
            job = {'median_probe': True}
            if version == 'head':
                job['package_root'] = str(args.baseline_root.resolve())
            median_comparison[version] = [measure(job, args.single_core) for _ in range(args.repeats)]
    sweep_comparison = {}
    if args.sweep_baseline_root:
        for version in ('head', 'current'):
            job = {'sweep_probe': True}
            if version == 'head':
                job['package_root'] = str(args.sweep_baseline_root.resolve())
            sweep_comparison[version] = [measure(job, args.single_core) for _ in range(args.repeats)]
    package_root = args.package_root.resolve() if args.package_root else ROOT
    sources = {str(path.relative_to(package_root)): hashlib.sha256(path.read_bytes()).hexdigest()
               for path in sorted((package_root / 'sailing_pdf').glob('*')) if path.suffix in ('.py', '.c')}
    models = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
              for path in sorted((package_root / 'sailing_pdf/tessdata').glob('*.traineddata'))}
    report = dict(date=datetime.now(timezone(timedelta(hours=9))).date().isoformat(),
        python=platform.python_version(), platform=platform.platform(), model_sha256=models,
        runtime_versions={name: package_version(name) for name in ('Pillow', 'reportlab', 'pypdf', 'psutil', 'tesserocr')},
        cpu=platform.processor(), logical_cpus=os.cpu_count(), single_core=args.single_core,
        engine=sailing_pdf.engine_info(), repeats=args.repeats, source_sha256=sources,
        case_prefix=args.case_prefix,
        method='Cold child per run; isolated extraction 384MiB/15s; outer process tree 512MiB/25s. '
               '10ms RSS/CPU sampling includes wrapper, parser and OCR processes; shared RSS may be counted twice. '
               'Text exact collapses whitespace but preserves case and punctuation; CER ignores whitespace and case. '
               'A case passes only when every repeat satisfies its contract. '
               'Mutation pass means bounded completion or explicit rejection, not successful recovery. '
               'Native rotation requires exact text in logical reading order. '
               'Synthetic corpus, no universal accuracy claim.',
        queue_comparison=queue_comparison, median_comparison=median_comparison, sweep_comparison=sweep_comparison,
        cases=results, summary=dict(total=len(results), passed=sum(r['passed'] for r in results),
            failed=[r['name'] for r in results if not r['passed']]))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report['summary']))


if __name__ == '__main__':
    main()
