# SPDX-License-Identifier: Apache-2.0
"""Bounded re-reading of difficult grid cells and clipped low-resolution words."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
import csv
import io
import math
import re
import time

from .paper_columnfix import Box, Word, median


def _score(words):
    weight = sum(max(1, len(w.text)) for w in words)
    return sum(getattr(w, 'confidence', 100) * max(1, len(w.text)) for w in words) / max(1, weight)


def _one_edit(a, b):
    """One substituted/inserted/deleted letter, with punctuation unchanged."""
    if re.sub('[A-Za-z]', '', a) != re.sub('[A-Za-z]', '', b):
        return False
    a, b = a.casefold(), b.casefold()
    if len(a) > len(b):
        a, b = b, a
    if len(b) - len(a) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), len(a))
    return a[i:] == b[i + 1:]


def _targets(lines, groups, korean, low_resolution):
    from ._ocr_tables import _word_rows
    from .tables import MAX_TABLE_STEPS, TooComplex
    words = [w for line in lines for w in line.words]
    ordered = sorted(words, key=lambda w: w.bbox.center_y)
    ys = [w.bbox.center_y for w in ordered]
    budget = MAX_TABLE_STEPS
    targets, covered = [], set()
    if korean:
        for cells in groups:
            for cell in cells:
                box = Box(*cell)
                first, last = bisect_left(ys, box.y0), bisect_right(ys, box.y1)
                budget -= last - first
                if budget < 0:
                    raise TooComplex
                members = [w for w in ordered[first:last] if box.x0 <= (w.bbox.x0 + w.bbox.x1) / 2 < box.x1
                           and id(w) not in covered]
                if not members or min(getattr(w, 'confidence', 100) for w in members) >= 85:
                    continue
                tall = [w for w in members if w.bbox.height >= median([m.bbox.height for m in members]) * .6]
                if (box.height > median([w.bbox.height for w in members]) * 4
                        and len(_word_rows(tall)) > 1):
                    continue  # PSM 7 must never flatten a multi-line cell.
                members = [w for row in _word_rows(members) for w in row]
                covered.update(id(w) for w in members)
                targets.append(('cell', box, members, None))
    if low_resolution:
        for line in lines:
            for i, word in enumerate(line.words):
                core = word.text.strip('.,:;!?()[]\'"')
                if (id(word) in covered or not re.fullmatch('[A-Za-z]{4,16}', core)
                        or core.isupper() or getattr(word, 'confidence', 100) >= 95):
                    continue
                box = word.bbox
                left, right = box.x0 - box.height, box.x1 + box.height * 1.5
                if i:
                    left = max(left, (line.words[i - 1].bbox.x1 + box.x0) / 2)
                if i + 1 < len(line.words):
                    right = min(right, (line.words[i + 1].bbox.x0 + box.x1) / 2)
                targets.append(('word', Box(left, box.y0, right, box.y1), [word], word))
    return sorted(targets, key=lambda t: _score(t[2]))


def refine_regions(image, lines, dimensions, groups, command, *, run, settings, env, deadline,
                   low_resolution=False):
    """One TIFF batch, <=64 regions, same deadline/pixel budget as initial OCR.

    Cells are recognized independently of rules and adjacent text. Low-resolution
    word crops include unassigned edge ink, bounded by neighboring word midpoints.
    A one-letter repair needs >=93 confidence and a >=3-point gain, or matching
    bicubic/bilinear retries with a >=1-point gain. Cell repairs
    need >=90 confidence and a >=3-point gain. Numeric values retain every digit;
    label-only script repairs have separate, stricter evidence gates.
    No native glyph, dictionary or document-specific answer reaches this code.
    """
    from PIL import Image, ImageOps
    from ._ocr import _parse_tsv, _reconstruct_lines
    from .tables import TooComplex
    korean = 'kor' in settings.ocr_languages.casefold().split('+')
    try:
        targets = _targets(lines, groups, korean, low_resolution)
    except TooComplex:
        return lines, ('ocr_region_limit_exceeded',)
    if not targets:
        return lines, ()
    # Count actual TIFF frames, including both low-resolution word variants.
    selected, count = [], 0
    for target in targets:
        cost = 2 if target[0] == 'word' else 1
        if count + cost > 64:
            break
        selected.append(target)
        count += cost
    limited, targets = len(selected) < len(targets), selected
    frames, owners, transforms, pixels = [], [], [], 0
    sx, sy = image.width / dimensions[0], image.height / dimensions[1]
    try:
        for index, (kind, box, _members, _original) in enumerate(targets):
            inset = .8 if kind == 'cell' else 0
            bounds = (max(0, math.floor((box.x0 + inset) * sx)),
                      max(0, math.floor((box.y0 + inset) * sy) - (kind == 'word')),
                      min(image.width, math.ceil((box.x1 - inset) * sx)),
                      min(image.height, math.ceil((box.y1 - inset) * sy) + (kind == 'word')))
            if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
                return lines, ('ocr_region_limit_exceeded',)
            with image.crop(bounds) as crop:
                if kind == 'word':
                    with crop.point(lambda p: 255 if p < 180 else 0) as ink:
                        content = ink.getbbox()
                    if content:
                        left, right = max(0, content[0] - 1), min(crop.width, content[2] + 1)
                        bounds = (bounds[0] + left, bounds[1], bounds[0] + right, bounds[3])
                factor = min(3, max(1, math.ceil(settings.ocr_dpi / (sx * 72)))) if kind == 'word' else 1
            size = ((bounds[2] - bounds[0]) * factor, (bounds[3] - bounds[1]) * factor)
            modes = (Image.Resampling.BICUBIC, Image.Resampling.BILINEAR) if kind == 'word' else (Image.Resampling.BICUBIC,)
            pixels += (size[0] + 20) * (size[1] + 20) * len(modes)
            if pixels > min(settings.max_ocr_pixels, settings.max_page_pixels):
                return lines, ('ocr_region_limit_exceeded',)
            with image.crop(bounds) as crop:
                for mode in modes:
                    with crop.resize(size, mode) as resized:
                        frames.append(ImageOps.expand(resized, border=10, fill=255))
                        owners.append(index)
            transforms.append((bounds[0], bounds[1], factor))
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return lines, ('ocr_region_timeout',)
        with io.BytesIO() as stream:
            frames[0].save(stream, format='TIFF', save_all=True, append_images=frames[1:], compression='tiff_lzw')
            payload = stream.getvalue()
        retry = list(command)
        retry[retry.index('--psm') + 1] = '7'
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return lines, ('ocr_region_timeout',)
        code, data = run(retry, payload, timeout=remaining,
                        max_bytes=min(settings.max_json_bytes, settings.max_chars_per_page * 256), env=env)
        if code:
            return lines, ('ocr_region_failed',)
        rows = {}
        for row in csv.DictReader(io.StringIO(data.decode('utf-8-sig')), delimiter='\t', quoting=csv.QUOTE_NONE):
            if row.get('level') == '5' and (row.get('text') or '').strip():
                page = int(row['page_num']) - 1
                if 0 <= page < len(frames):
                    rows.setdefault(page, []).append(row)
        alternatives = {}
        for page, raw in rows.items():
            frame = frames[page]
            writer = io.StringIO()
            fields = list(raw[0])
            output = csv.DictWriter(writer, fieldnames=fields, delimiter='\t', quoting=csv.QUOTE_NONE)
            output.writeheader()
            output.writerows(raw)
            parsed, _ = _parse_tsv(writer.getvalue().encode(), frame.size, frame.size, settings)
            words = [w for line in parsed for w in line.words]
            if not words:
                continue
            text = ''.join(w.text for w in words)
            score = _score(words)
            alternatives.setdefault(owners[page], []).append((score, text, words))
        removed, additions, replacements = set(), [], {}
        for index, variants in alternatives.items():
            kind, box, members, original = targets[index]
            score, text, words = max(variants, key=lambda value: value[0])
            if kind == 'word':
                agreement = sum(value[1] == text and value[0] >= 80 for value in variants) >= 2
                gain = 1 if agreement else 3
                if not (_one_edit(original.text, text) and score >= 93 and score >= _score(members) + gain):
                    continue
                revised = Word(text, original.bbox)
                revised.__dict__.update({k: v for k, v in original.__dict__.items() if k not in ('text', 'bbox')})
                revised.__dict__['confidence'] = score
                replacements[id(original)] = revised
                continue
            else:
                height = median([w.bbox.height for w in members])
                substantial = [w for w in members if w.bbox.height >= height * .4 and w.bbox.width >= height * .2]
                digits = lambda values: ''.join(re.findall(r'\d', ''.join(w.text for w in values)))
                # A missed digit in a Hangul label may be recovered only when
                # every non-digit letter agrees. Numerical fields stay exact.
                letters = lambda values: ''.join(re.findall(r'[A-Za-z\uac00-\ud7af]', ''.join(w.text for w in values)))
                label_digit = (not digits(substantial) and len(digits(words)) == 1
                               and letters(substantial) == letters(words)
                               and any('\uac00' <= c <= '\ud7af' for c in letters(words)))
                latin_label = (not digits(substantial) and len(digits(words)) == 1
                               and re.fullmatch('[A-Za-z]{2,6}', letters(substantial))
                               and re.fullmatch('[\uac00-\ud7af]+', letters(words))
                               and _score(members) < 50 and score >= _score(members) + 40)
                script_repair = (not digits(words) and bool(digits(substantial))
                                 and any('\uac00' <= c <= '\ud7af' for c in letters(substantial))
                                 and any('\uac00' <= c <= '\ud7af' for c in letters(words))
                                 and score >= 93 and score >= _score(members) + 8)
                if (score < 90 or score < _score(members) + 3
                        or digits(words) != digits(substantial) and not (label_digit or latin_label or script_repair)):
                    continue
                left, top, factor = transforms[index]
                for word in words:
                    b = word.bbox
                    revised = Word(word.text, Box((left + (b.x0 - 10) / factor) / sx,
                        (top + (b.y0 - 10) / factor) / sy, (left + (b.x1 - 10) / factor) / sx,
                        (top + (b.y1 - 10) / factor) / sy))
                    revised.__dict__['confidence'] = getattr(word, 'confidence', 100)
                    additions.append(revised)
            removed.update(id(w) for w in members)
        if not removed and not replacements:
            return lines, (('ocr_region_limit_exceeded',) if limited else ())
        from ._ocr_tables import _word_rows
        remaining = [[replacements.get(id(w), w) for w in line.words if id(w) not in removed] for line in lines]
        remaining += _word_rows(additions)
        return _reconstruct_lines([row for row in remaining if row]), ('ocr_region_refined', *(('ocr_region_limit_exceeded',) if limited else ()))
    except TimeoutError:
        return lines, ('ocr_region_timeout',)
    except (OSError, ValueError, KeyError, csv.Error, UnicodeError):
        return lines, ('ocr_region_failed',)
    finally:
        for frame in frames:
            frame.close()
