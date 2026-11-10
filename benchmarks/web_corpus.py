# SPDX-License-Identifier: Apache-2.0
"""Download and audit real web-published documents; never generate test PDFs."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import signal
import subprocess
import sys
import time
import urllib.request
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MANIFEST = ROOT / 'docs/web-real-corpus.json'
MAX_DOWNLOAD_BYTES = 160 * 1024 * 1024


def runtime_hashes():
    return {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (ROOT / 'sailing_pdf').glob('*') if path.suffix in ('.py', '.c')}


def download(source, directory):
    path = directory / source['filename']
    temporary = path.with_suffix(path.suffix + '.part')
    started = time.monotonic()
    try:
        if not path.exists():
            request = urllib.request.Request(source['url'], headers={'User-Agent': 'Mozilla/5.0 PDF research audit'})
            with urllib.request.urlopen(request, timeout=45) as response, temporary.open('wb') as stream:
                size = 0
                while chunk := response.read(256 * 1024):
                    size += len(chunk)
                    if size > MAX_DOWNLOAD_BYTES or time.monotonic() - started > 90:
                        raise ValueError('download_budget_exceeded')
                    stream.write(chunk)
            with temporary.open('rb') as stream:
                prefix = stream.read(1024)
            if path.suffix == '.pdf' and b'%PDF-' not in prefix:
                raise ValueError('not_a_pdf_response')
            if path.suffix == '.pptx' and not prefix.startswith(b'PK'):
                raise ValueError('not_an_ooxml_response')
            temporary.replace(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if source.get('sha256') and digest != source['sha256']:
            raise ValueError('source_hash_changed')
        return dict(id=source['id'], status='downloaded', path=str(path.resolve()),
                    bytes=path.stat().st_size, sha256=digest)
    except Exception as error:
        return dict(id=source['id'], status='unavailable', error=f'{type(error).__name__}: {error}')
    finally:
        temporary.unlink(missing_ok=True)


def inspect_document(path):
    if path.suffix == '.pptx':
        from xml.etree import ElementTree as ET
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if sum(item.file_size for item in entries) > 256 * 1024 * 1024:
                raise ValueError('ooxml_inventory_budget_exceeded')
            app = ET.fromstring(archive.read('docProps/app.xml'))
            properties = {node.tag.split('}')[-1]: node.text for node in app}
            slides = []
            for name in sorted((item.filename for item in entries if re.fullmatch(r'ppt/slides/slide\d+\.xml', item.filename)),
                               key=lambda name: int(re.search(r'(\d+)\.xml', name).group(1))):
                info = archive.getinfo(name)
                if info.file_size > 8 * 1024 * 1024:
                    raise ValueError('ooxml_slide_budget_exceeded')
                root = ET.fromstring(archive.read(name))
                tags = Counter(node.tag.split('}')[-1] for node in root.iter())
                text = '\n'.join(node.text or '' for node in root.iter() if node.tag.endswith('}t'))
                slides.append(dict(slide=len(slides) + 1, hidden=root.get('show') == '0',
                    objects={key:tags[key] for key in ('sp','grpSp','pic','graphicFrame','tbl','chart','oleObj','relIds','oMath','timing')},
                    text_chars=len(text), text_sha256=hashlib.sha256(text.encode()).hexdigest()))
            return dict(format='pptx', application=properties.get('Application'), app_version=properties.get('AppVersion'),
                slides=slides, media_files=sum(item.filename.startswith('ppt/media/') for item in entries),
                media_bytes=sum(item.file_size for item in entries if item.filename.startswith('ppt/media/')))
    from pypdf import PdfReader
    import sailing_pdf
    from sailing_pdf._engine import pdfium_raw as raw
    reader = PdfReader(path, strict=False)
    metadata = {key: str((reader.metadata or {}).get('/' + key, ''))[:500] for key in ('Creator','Producer','Title')}
    tagged = bool(reader.trailer['/Root'].get('/StructTreeRoot'))
    layered = bool(reader.trailer['/Root'].get('/OCProperties'))
    del reader
    types = {1:'text', 2:'path', 3:'image', 4:'shading', 5:'form'}
    pages = []
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr='off')) as document:
        for number in range(len(document)):
            page = document._load(number)
            try:
                textpage = page.get_textpage()
                try:
                    chars = textpage.count_chars()
                finally:
                    textpage.close()
                pending = [(raw.FPDFPage_GetObject(page.raw, i), 0)
                           for i in range(min(20000, raw.FPDFPage_CountObjects(page.raw)))]
                objects, segments, transparent, clipped, unknown_clip, depth, visited = Counter(), 0, 0, 0, 0, 0, 0
                limited = raw.FPDFPage_CountObjects(page.raw) > 20000
                while pending and visited < 20000:
                    handle, level = pending.pop()
                    if not handle:
                        continue
                    visited += 1
                    depth = max(depth, level)
                    kind = raw.FPDFPageObj_GetType(handle)
                    objects[types.get(kind, str(kind))] += 1
                    if kind == raw.FPDF_PAGEOBJ_PATH:
                        segments += max(0, raw.FPDFPath_CountSegments(handle))
                    if hasattr(raw, 'FPDFPageObj_HasTransparency'):
                        transparent += bool(raw.FPDFPageObj_HasTransparency(handle))
                    if hasattr(raw, 'FPDFPageObj_GetClipPath'):
                        clip = raw.FPDFPageObj_GetClipPath(handle)
                        count_paths = raw.FPDFClipPath_CountPaths(clip) if clip else 0
                        clipped += count_paths > 0
                        unknown_clip += count_paths < 0
                    if kind == raw.FPDF_PAGEOBJ_FORM:
                        count = raw.FPDFFormObj_CountObjects(handle)
                        if level >= 15:
                            limited |= count > 0
                        else:
                            remaining = max(0, 20000 - visited - len(pending))
                            limited |= count > remaining
                            pending.extend((raw.FPDFFormObj_GetObject(handle, i), level + 1)
                                           for i in range(min(count, remaining)))
                limited |= bool(pending)
                pages.append(dict(page=number + 1, size=list(page.get_size()), rotation=page.get_rotation(),
                    native_chars=chars, objects=dict(objects), path_segments=segments,
                    transparent_objects=transparent, clipped_objects=clipped, form_depth=depth,
                    clipping_query_failures=unknown_clip,
                    inventory_limited=limited))
            finally:
                page.close()
    return dict(format='pdf', metadata=metadata, tagged=tagged, layers=layered, pages=pages)


def evaluate_document(job):
    import psutil
    import sailing_pdf
    from sailing_pdf._process import child_limits
    child_limits(job['memory_mb'], job['timeout'])
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    hashes = runtime_hashes()
    if job.get('runtime_sha256', hashes) != hashes:
        raise RuntimeError('runtime_changed_before_audit')
    if job.get('input_sha256') and hashlib.sha256(Path(job['path']).read_bytes()).hexdigest() != job['input_sha256']:
        raise ValueError('source_hash_changed')
    if os.name != 'nt':
        os.environ['_SAILING_PDF_GROUP'] = str(os.getpgrp())
    settings = sailing_pdf.Settings(ocr=job.get('ocr', 'auto'), ocr_languages=job['languages'])
    from sailing_pdf import extraction, _native_mapping, _native_visibility, _ocr
    extract_page, repair, visibility = extraction.extract_page, _native_mapping.repair, _native_visibility.filter_glyphs
    run = _ocr.run_bounded
    active_page, mapping_events, visibility_events, ocr_calls = [None], [], [], []
    def traced_page(document, index, *args, **kwargs):
        active_page[0] = index + 1
        return extract_page(document, index, *args, **kwargs)
    def traced_repair(page, prepared, settings, memo):
        started = time.perf_counter()
        corrected = repair(page, prepared, settings, memo)
        if 'native_mapping_warnings' in memo:
            original = {glyph.index: glyph for glyph in prepared[0]}
            edits = [dict(index=glyph.index, old=original[glyph.index].char, new=glyph.char,
                          box=[glyph.x0,glyph.y0,glyph.x1,glyph.y1])
                     for glyph in corrected[0] if glyph.char != original[glyph.index].char]
            mapping_events.append(dict(page=active_page[0], seconds=time.perf_counter() - started,
                warnings=memo['native_mapping_warnings'], work=memo.get('native_mapping_work'), edits=edits))
        return corrected
    def traced_visibility(page, prepared, settings, memo):
        started = time.perf_counter()
        visible = visibility(page, prepared, settings, memo)
        if 'native_visibility_warnings' in memo:
            removed = memo.get('native_occluded_indices', ())
            visibility_events.append(dict(page=active_page[0], seconds=time.perf_counter() - started,
                warnings=memo['native_visibility_warnings'], work=memo.get('native_visibility_work'),
                overprint_work=memo.get('native_overprint_work'),
                removed=[dict(index=glyph.index, text=glyph.char, box=[glyph.x0,glyph.y0,glyph.x1,glyph.y1])
                         for glyph in prepared[0] if glyph.index in removed]))
        return visible
    def traced_ocr(command, payload, **kwargs):
        started = time.perf_counter()
        result = run(command, payload, **kwargs)
        ocr_calls.append(dict(page=active_page[0], psm=int(command[command.index('--psm') + 1]),
                             seconds=time.perf_counter() - started, payload_bytes=len(payload), code=result[0]))
        return result
    extraction.extract_page, _native_mapping.repair, _native_visibility.filter_glyphs = traced_page, traced_repair, traced_visibility
    _ocr.run_bounded = traced_ocr
    started = time.perf_counter()
    try:
        result = sailing_pdf.extract(job['path'], settings=settings)
    finally:
        extraction.extract_page, _native_mapping.repair, _native_visibility.filter_glyphs = extract_page, repair, visibility
        _ocr.run_bounded = run
    seconds = time.perf_counter() - started
    pages = []
    for page in result.pages:
        invalid, outside = 0, 0
        for block in page.blocks:
            box = block.rect
            if box is None or not all(math.isfinite(v) for v in (box.x0, box.y0, box.x1, box.y1)):
                invalid += 1
            elif box.width <= 0 or box.height <= 0:
                invalid += 1
            elif box.x0 < -1 or box.y0 < -1 or box.x1 > page.width + 1 or box.y1 > page.height + 1:
                outside += 1
        text = page.text
        pages.append(dict(page=page.number, text_chars=len(text), text_sha256=hashlib.sha256(text.encode()).hexdigest(),
            blocks=dict(Counter(block.type for block in page.blocks)), warnings=list(page.diagnostics.warnings),
            strategy=page.diagnostics.reading_order_strategy, kind=page.diagnostics.kind,
            invalid_boxes=invalid, out_of_page_boxes=outside))
    if hashes != runtime_hashes():
        raise RuntimeError('runtime_changed_during_audit')
    return dict(seconds=seconds, pages=pages, text_chars=sum(page['text_chars'] for page in pages),
                engine=sailing_pdf.engine_info(), single_core=True, native_mapping_events=mapping_events,
                native_visibility_events=visibility_events, ocr_calls=ocr_calls, runtime_sha256=hashes)


def measure(job):
    """Bounded worker tree; no complete document text is sent to the parent."""
    import psutil
    from sailing_pdf._process import _WindowsJob
    command = [sys.executable, str(Path(__file__).resolve()), '--child-evaluate']
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        start_new_session=os.name != 'nt', creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    handle = _WindowsJob(process, job['memory_mb']) if os.name == 'nt' else None
    monitor, peak, cpu = psutil.Process(process.pid), 0, {}
    deadline = time.monotonic() + job['timeout'] + 5
    next_progress = time.monotonic() + 20
    def stop():
        if handle is not None:
            handle.close()
        elif process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
    def exchange():
        with process.stdin:
            process.stdin.write(json.dumps(job).encode())
        chunks, size = [], 0
        while chunk := process.stdout.read1(65536):
            size += len(chunk)
            if size > 8 * 1024 * 1024:
                stop()
                raise ValueError('benchmark_output_limit')
            chunks.append(chunk)
        return b''.join(chunks)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(exchange)
            while process.poll() is None:
                if time.monotonic() > deadline:
                    stop()
                    raise TimeoutError('benchmark_timeout')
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
                if time.monotonic() > next_progress:
                    print(json.dumps(dict(running=job['id'], peak_tree_rss_mib=round(peak / 1048576, 2))), flush=True)
                    next_progress += 20
                time.sleep(.01)
            output = pending.result(timeout=5)
        if process.returncode:
            raise RuntimeError(f'worker_exit_{process.returncode}')
        value = json.loads(output)
    except Exception as error:
        value = dict(error=f'{type(error).__name__}: {error}')
    finally:
        stop()
        process.wait()
        process.stdout.close()
    value.update(peak_tree_rss_mib=round(peak / 1048576, 2), sampled_tree_cpu_seconds=round(sum(cpu.values()), 4))
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=ROOT / '.venv/web-real-corpus')
    parser.add_argument('--manifest', type=Path, default=MANIFEST)
    parser.add_argument('--download', action='store_true')
    parser.add_argument('--inspect', action='store_true')
    parser.add_argument('--benchmark', action='store_true')
    parser.add_argument('--repeats', type=int, default=1)
    parser.add_argument('--timeout', type=float, default=180)
    parser.add_argument('--memory-mb', type=int, default=512)
    parser.add_argument('--only', action='append')
    parser.add_argument('--child-evaluate', action='store_true')
    parser.add_argument('--child-inspect', type=Path)
    parser.add_argument('--output', type=Path, default=ROOT / 'docs/web-real-downloads.json')
    args = parser.parse_args()
    if args.child_evaluate:
        try:
            job = json.loads(sys.stdin.buffer.read(65536))
            value = evaluate_document(job)
        except Exception as error:
            value = dict(error=f'{type(error).__name__}: {error}')
        print(json.dumps(value, ensure_ascii=True))
        return
    if args.child_inspect:
        import psutil
        from sailing_pdf._process import child_limits
        child_limits(512, 90)
        process = psutil.Process()
        process.cpu_affinity([process.cpu_affinity()[0]])
        print(json.dumps(inspect_document(args.child_inspect), ensure_ascii=True))
        return
    sources = json.loads(args.manifest.read_text(encoding='utf-8'))['sources']
    if args.download:
        args.cache.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(max_workers=4) as pool:
            reports = list(pool.map(lambda source: download(source, args.cache), sources))
        by_id = {item['id']: item for item in reports}
        for source in sources:
            item = by_id[source['id']]
            if item['status'] == 'downloaded':
                source['sha256'], source['bytes'] = item['sha256'], item['bytes']
            print(json.dumps(item, ensure_ascii=False), flush=True)
        manifest = json.loads(args.manifest.read_text(encoding='utf-8'))
        manifest['sources'] = sources
        args.manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        args.output.write_text(json.dumps(dict(date=datetime.now(timezone.utc).isoformat(), sources=reports),
                                         ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if args.benchmark:
        inventory = json.loads((ROOT / 'docs/web-real-inventory.json').read_text(encoding='utf-8'))
        counts = {entry['id']:len(entry['pages']) for entry in inventory['sources'] if entry.get('format') == 'pdf'}
        counts.update({source['id']:source['pages'] for source in sources
                       if isinstance(source.get('pages'), int) and source['pages'] > 0})
        reports = []
        hashes = runtime_hashes()
        for source in sources:
            if source['id'] not in counts or (args.only and source['id'] not in args.only):
                continue
            path = args.cache / source['filename']
            if hashlib.sha256(path.read_bytes()).hexdigest() != source['sha256']:
                raise ValueError('source_hash_changed')
            job = dict(id=source['id'], path=str(path.resolve()), timeout=args.timeout, memory_mb=args.memory_mb,
                       languages='kor+eng' if source['id'] in ('samsung-korean','kdi-outlook') else 'eng',
                       input_sha256=source['sha256'], runtime_sha256=hashes)
            runs = [measure(job) for _ in range(args.repeats)]
            if hashes != runtime_hashes():
                raise RuntimeError('runtime_changed_during_audit')
            report = dict(id=source['id'], source_sha256=source['sha256'], expected_pages=counts[source['id']], runs=runs,
                completed=all('error' not in run and len(run['pages']) == counts[source['id']] for run in runs))
            reports.append(report)
            print(json.dumps(dict(id=source['id'], completed=report['completed'],
                seconds=[run.get('seconds') for run in runs], peak_tree_rss_mib=max(run['peak_tree_rss_mib'] for run in runs))), flush=True)
            args.output.write_text(json.dumps(dict(date=datetime.now(timezone.utc).isoformat(), sources=reports,
                source_sha256=hashes, memory_mb=args.memory_mb, timeout=args.timeout,
                method='Whole original PDFs; fresh CPU-affined worker; 10ms aggregate tree RSS sampling; no generated input. '
                       'Completion and box checks do not establish text accuracy or reading order.'),
                ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if args.inspect:
        from sailing_pdf._process import run_bounded
        reports = []
        for source in sources:
            path = args.cache / source['filename']
            if not path.exists():
                reports.append(dict(id=source['id'], status='unavailable'))
                continue
            if hashlib.sha256(path.read_bytes()).hexdigest() != source['sha256']:
                raise ValueError('source_hash_changed')
            try:
                code, output = run_bounded([sys.executable, str(Path(__file__).resolve()), '--child-inspect', str(path)],
                    b'', timeout=95, memory_mb=512, max_bytes=8 * 1024 * 1024)
                if code:
                    raise RuntimeError(f'inventory_process_failed_{code}')
                report = dict(id=source['id'], status='inspected', sha256=source['sha256'], **json.loads(output))
            except Exception as error:
                report = dict(id=source['id'], status='failed', error=str(error))
            reports.append(report)
            print(json.dumps({k: report[k] for k in ('id','status')}, ensure_ascii=False), flush=True)
        args.output.write_text(json.dumps(dict(date=datetime.now(timezone.utc).isoformat(), sources=reports),
                                         ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
