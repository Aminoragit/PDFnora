# SPDX-License-Identifier: Apache-2.0
"""Bounded re-reading of difficult grid cells and clipped low-resolution words."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter
from contextlib import closing
import csv
import io
import math
import re
import time

from .paper_columnfix import Box, Word, median, plain_sum
from ._ocr_frames import release_frames


def _score(words):
    weight = sum(max(1, len(w.text)) for w in words)
    return plain_sum(getattr(w, 'confidence', 100) * max(1, len(w.text)) for w in words) / max(1, weight)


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


def _code_edit(original, revised):
    if len(original) != len(revised) or not revised.isascii() or not revised.isalnum():
        return False
    differences = [(a, b) for a, b in zip(original, revised) if a != b]
    return len(differences) == 1 and ''.join(differences[0]) in ('l1', 'I1', '|1', 't1', 'O0', 'o0', 'S5', 's5', 'B8', 'Z2')


_CODE_EDGES = '.,:;!?()[]\'"—–_-'


def _sparse_code_targets(words, covered):
    """Ambiguous short labels need repeated code shapes and two pixel retries."""
    if len(words) > 10000:
        return []
    families = Counter()
    for word in words:
        if getattr(word, 'confidence', 0) >= 85:
            for shape in re.finditer(r'(?<![A-Za-z0-9])([A-Za-z]{2,8})([0-9]{1,4})(?![A-Za-z0-9])', word.text):
                families[shape[1].casefold(), len(shape[2])] += 1
    targets = []
    for word in words:
        if id(word) in covered or len(word.text) > 24 or getattr(word, 'confidence', 100) >= 90:
            continue
        core = word.text.strip(_CODE_EDGES)
        for digits in range(1, 5):
            prefix = core[:-digits]
            tail = core[-digits:]
            if (not 2 <= len(prefix) <= 8 or not prefix.isascii() or not prefix.isalpha()
                    or families[prefix.casefold(), digits] < 2
                    or sum(char in 'lIi|OoSsBZ' for char in tail) != 1
                    or not all(char.isdigit() or char in 'lIi|OoSsBZ' for char in tail)):
                continue
            covered.add(id(word))
            targets.append(('label_code', word.bbox, [word], (word, core, prefix.casefold(), digits)))
            break
    return targets


def _label_code_edit(original, revised):
    if len(original) != len(revised):
        return False
    changes = [a + b for a, b in zip(original.casefold(), revised.casefold()) if a != b]
    return len(changes) == 1 and changes[0] in ('l1', 'i1', '|1', 'o0', 's5', 'b8', 'z2')


def _trim_label_marker(crop):
    """A thin leading legend rule is separate from the taller code lettering."""
    with crop.point(lambda value: 255 if value < 180 else 0) as ink:
        xs, _ys = ink.getprojection()
        parts, start = [], None
        for x, value in enumerate([*xs, 0]):
            if value and start is None:
                start = x
            elif not value and start is not None:
                with ink.crop((start, 0, x, ink.height)) as part:
                    box = part.getbbox()
                if box:
                    parts.append((start, x, box[3] - box[1]))
                start = None
    tallest = max((part[2] for part in parts), default=0)
    left = 0
    for a, b, height in parts:
        if height > tallest * .3 or b - a < height * 3:
            break
        left = b
    if left:
        for start, _end, height in parts:
            if start >= left and height >= tallest * .6:
                return max(0, start - 1)
    return 0


def _targets(lines, groups, korean, low_resolution, *, sparse=False):
    from ._ocr_tables import _word_rows
    from .tables import MAX_TABLE_STEPS, TooComplex
    words = [w for line in lines for w in line.words]
    if not sparse and not korean and not low_resolution and not any(
            getattr(word, 'confidence', 100) < 70 and re.fullmatch('[A-Za-z|]{2,8}', word.text) for word in words):
        return []
    ordered = sorted(words, key=lambda w: w.bbox.center_y)
    ys = [w.bbox.center_y for w in ordered]
    budget = MAX_TABLE_STEPS
    targets, covered = [], set()
    if groups:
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
                if not korean:
                    if (len(members) != 1 or not re.fullmatch('[A-Za-z|]{2,8}', members[0].text)
                            or getattr(members[0], 'confidence', 100) >= 70):
                        continue
                    budget -= len(words)
                    if budget < 0:
                        raise TooComplex
                    patterns = Counter()
                    for word in words:
                        if box.x0 <= (word.bbox.x0 + word.bbox.x1) / 2 < box.x1 and getattr(word, 'confidence', 0) >= 85:
                            code = re.fullmatch('([A-Za-z]+)([0-9]+)', word.text)
                            if code:
                                patterns[len(code[1]), len(code[2])] += 1
                    patterns = {pattern for pattern, count in patterns.items() if count >= 2}
                    if not patterns:
                        continue
                    word = members[0]
                    margin = word.bbox.height * .08
                    crop = Box(max(box.x0 + 1, word.bbox.x0 - margin), max(box.y0 + 1, word.bbox.y0 - margin),
                               min(box.x1 - 1, word.bbox.x1 + margin), min(box.y1 - 1, word.bbox.y1 + margin))
                    covered.add(id(word))
                    targets.append(('code', crop, members, (word, patterns)))
                    continue
                tall = [w for w in members if w.bbox.height >= median([m.bbox.height for m in members]) * .6]
                if (box.height > median([w.bbox.height for w in members]) * 4
                        and len(_word_rows(tall)) > 1):
                    continue  # PSM 7 must never flatten a multi-line cell.
                members = [w for row in _word_rows(members) for w in row]
                covered.update(id(w) for w in members)
                targets.append(('cell', box, members, None))
    if sparse:
        targets.extend(_sparse_code_targets(words, covered))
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


def _frame_words(data, frames, settings):
    """Parse against ordered image or released-frame geometry, without pixels."""
    from ._ocr import _parse_tsv
    rows, result = {}, {}
    for row in csv.DictReader(io.StringIO(data.decode('utf-8-sig')), delimiter='\t', quoting=csv.QUOTE_NONE):
        if row.get('level') == '5' and (row.get('text') or '').strip():
            page = int(row['page_num']) - 1
            if 0 <= page < len(frames):
                rows.setdefault(page, []).append(row)
    for page, raw in rows.items():
        writer = io.StringIO()
        output = csv.DictWriter(writer, fieldnames=list(raw[0]), delimiter='\t', quoting=csv.QUOTE_NONE)
        output.writeheader()
        output.writerows(raw)
        parsed, _ = _parse_tsv(writer.getvalue().encode(), frames[page].size, frames[page].size, settings)
        result[page] = [word for line in parsed for word in line.words]
    return result


def _context_retries(image, lines, proposals, dimensions, command, *, run, settings, env,
                     deadline, frame_budget, pixel_budget, usage=None):
    """Confirm uncertain word-crop proposals with unchanged neighboring tokens.

    A crop alone can lose the character spacing evidence in a scan. Two line
    crops must independently confirm the same one-letter proposal, without
    changing any other token. These frames share the region batch's budgets.
    """
    from PIL import Image, ImageOps
    frames, contexts, replacements = [], [], {}
    frame_geometry = ()
    try:
        if deadline <= time.monotonic():
            return replacements, ('ocr_region_timeout',)
        sx, sy = image.width / dimensions[0], image.height / dimensions[1]
        factor = min(3, max(1, int(settings.ocr_dpi / (sx * 72))))
        for line in lines:
            if deadline <= time.monotonic():
                return replacements, ('ocr_region_timeout',)
            if not any(id(word) in proposals for word in line.words) or not 2 <= len(line.words) <= 64:
                continue
            if len(frames) + 2 > frame_budget:
                break
            box = line.bbox
            margin = max(2, math.ceil(median([word.bbox.height for word in line.words]) * sy * .2))
            bounds = (max(0, math.floor(box.x0 * sx) - margin), max(0, math.floor(box.y0 * sy) - margin),
                      min(image.width, math.ceil(box.x1 * sx) + margin),
                      min(image.height, math.ceil(box.y1 * sy) + margin))
            if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
                continue
            size = ((bounds[2] - bounds[0]) * factor, (bounds[3] - bounds[1]) * factor)
            cost = (size[0] + 20) * (size[1] + 20) * 2
            if cost > pixel_budget:
                continue
            pixel_budget -= cost
            contexts.append(line.words)
            with closing(image.crop(bounds)) as crop:
                for mode in (Image.Resampling.BICUBIC, Image.Resampling.BILINEAR):
                    with closing(crop.resize(size, mode)) as resized:
                        frames.append(ImageOps.expand(resized, border=10, fill=255))
        if not frames:
            return replacements, ()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return replacements, ('ocr_region_timeout',)
        with io.BytesIO() as stream:
            frames[0].save(stream, format='TIFF', save_all=True, append_images=frames[1:], compression='tiff_lzw')
            payload = stream.getvalue()
        frame_geometry = release_frames(frames)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return replacements, ('ocr_region_timeout',)
        code, data = run(command, payload, timeout=remaining,
                         max_bytes=min(settings.max_json_bytes, settings.max_chars_per_page * 256), env=env)
        if code:
            return replacements, ('ocr_region_failed',)
        alternatives = {}
        for index, words in _frame_words(data, frame_geometry, settings).items():
            members = contexts[index // 2]
            if len(words) != len(members) or any(
                    revised.text != original.text and revised.text != proposals.get(id(original))
                    for original, revised in zip(members, words)):
                continue
            for original, revised in zip(members, words):
                if revised.text == proposals.get(id(original)):
                    alternatives.setdefault(id(original), []).append((original, revised))
        for key, variants in alternatives.items():
            if len(variants) != 2:
                continue
            original = variants[0][0]
            scores = [getattr(word, 'confidence', 0) for _, word in variants]
            if min(scores) < 93 or max(scores) < getattr(original, 'confidence', 100) + 1:
                continue
            revised = Word(proposals[key], original.bbox)
            revised.__dict__.update({k: v for k, v in original.__dict__.items() if k not in ('text', 'bbox')})
            revised.__dict__['confidence'] = max(scores)
            replacements[key] = revised
        return replacements, ()
    except TimeoutError:
        return replacements, ('ocr_region_timeout',)
    except (OSError, ValueError, KeyError, csv.Error, UnicodeError):
        return replacements, ('ocr_region_failed',)
    finally:
        if usage is not None:
            accounted = frame_geometry or frames
            usage.update(frames=len(accounted), pixels=sum(frame.width * frame.height for frame in accounted))
        for frame in frames:
            frame.close()


def refine_regions(image, lines, dimensions, groups, command, *, run, settings, env, deadline,
                   low_resolution=False, sparse=False, usage=None):
    """At most 64 TIFF frames, sharing the initial OCR deadline/pixel budget.

    Cells are recognized independently of rules and adjacent text. Low-resolution
    word crops include unassigned edge ink, bounded by neighboring word midpoints.
    A one-letter repair needs >=93 confidence and a >=3-point gain, or matching
    bicubic/bilinear retries with a >=1-point gain. Cell repairs
    need >=90 confidence and a >=3-point gain. Numeric values retain every digit;
    label-only script repairs have separate, stricter evidence gates.
    Uncertain matching word proposals can use a second batch with unchanged
    line context, two >=93-confidence confirmations and a >=1-point gain.
    Sparse labels require repeated high-confidence code families, exactly one
    confusable letter-to-digit repair and two agreeing >=85-confidence crops,
    with a best score >=90 and >=15 points above the original. Punctuation and
    every unambiguous letter/digit are preserved; no missing value is inferred.
    No native glyph, dictionary or document-specific answer reaches this code.
    """
    from PIL import Image, ImageOps
    from ._ocr import _reconstruct_lines
    from .tables import TooComplex
    if deadline <= time.monotonic():
        return lines, ('ocr_region_timeout',)
    korean = 'kor' in settings.ocr_languages.casefold().split('+')
    try:
        targets = _targets(lines, groups, korean, low_resolution, sparse=sparse)
    except TooComplex:
        return lines, ('ocr_region_limit_exceeded',)
    if not targets:
        return lines, ()
    # Count actual TIFF frames, including both low-resolution word variants.
    selected, count = [], 0
    for target in targets:
        cost = 2 if target[0] in ('word', 'code', 'label_code') else 1
        if count + cost > 64:
            break
        selected.append(target)
        count += cost
    limited, targets = len(selected) < len(targets), selected
    frames, owners, transforms, pixels, context_usage = [], [], [], 0, {}
    frame_geometry = ()
    sx, sy = image.width / dimensions[0], image.height / dimensions[1]
    try:
        for index, (kind, box, _members, _original) in enumerate(targets):
            if deadline <= time.monotonic():
                return lines, ('ocr_region_timeout',)
            inset = .8 if kind == 'cell' else 0
            bounds = (max(0, math.floor((box.x0 + inset) * sx) - (2 if kind == 'label_code' else 0)),
                      max(0, math.floor((box.y0 + inset) * sy) - (2 if kind == 'label_code' else kind == 'word')),
                      min(image.width, math.ceil((box.x1 - inset) * sx) + (2 if kind == 'label_code' else 0)),
                      min(image.height, math.ceil((box.y1 - inset) * sy) + (2 if kind == 'label_code' else kind == 'word')))
            if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
                return lines, ('ocr_region_limit_exceeded',)
            if kind == 'label_code' and pixels + ((bounds[2] - bounds[0]) * 2 + 20) * (
                    (bounds[3] - bounds[1]) * 2 + 20) * 2 > min(settings.max_ocr_pixels, settings.max_page_pixels):
                return lines, ('ocr_region_limit_exceeded',)
            with closing(image.crop(bounds)) as crop:
                if kind == 'label_code' and _members[0].text[:1] in _CODE_EDGES:
                    left = _trim_label_marker(crop)
                    bounds = (bounds[0] + left, bounds[1], bounds[2], bounds[3])
                if kind == 'word':
                    with closing(crop.point(lambda p: 255 if p < 180 else 0)) as ink:
                        content = ink.getbbox()
                    if content:
                        left, right = max(0, content[0] - 1), min(crop.width, content[2] + 1)
                        bounds = (bounds[0] + left, bounds[1], bounds[0] + right, bounds[3])
                factor = (2 if kind == 'label_code' else
                    min(3, max(1, math.ceil(settings.ocr_dpi / (sx * 72)))) if kind == 'word' else
                    min(2, max(1, int(settings.ocr_dpi / (sx * 72)))) if kind == 'code' else 1)
            size = ((bounds[2] - bounds[0]) * factor, (bounds[3] - bounds[1]) * factor)
            modes = (Image.Resampling.BICUBIC, Image.Resampling.BILINEAR) if kind in ('word', 'code', 'label_code') else (Image.Resampling.BICUBIC,)
            pixels += (size[0] + 20) * (size[1] + 20) * len(modes)
            if pixels > min(settings.max_ocr_pixels, settings.max_page_pixels):
                return lines, ('ocr_region_limit_exceeded',)
            with closing(image.crop(bounds)) as crop:
                for mode in modes:
                    with closing(crop.resize(size, mode)) as resized:
                        frames.append(ImageOps.expand(resized, border=10, fill=255))
                        owners.append(index)
            transforms.append((bounds[0], bounds[1], factor))
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return lines, ('ocr_region_timeout',)
        with io.BytesIO() as stream:
            frames[0].save(stream, format='TIFF', save_all=True, append_images=frames[1:], compression='tiff_lzw')
            payload = stream.getvalue()
        frame_geometry = release_frames(frames)
        retry = list(command)
        retry[retry.index('--psm') + 1] = '7'
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return lines, ('ocr_region_timeout',)
        code, data = run(retry, payload, timeout=remaining,
                        max_bytes=min(settings.max_json_bytes, settings.max_chars_per_page * 256), env=env)
        if code:
            return lines, ('ocr_region_failed',)
        alternatives = {}
        for page, words in _frame_words(data, frame_geometry, settings).items():
            if not words:
                continue
            text = ''.join(w.text for w in words)
            score = _score(words)
            alternatives.setdefault(owners[page], []).append((score, text, words))
        removed, additions, replacements, proposals = set(), [], {}, {}
        for index, variants in alternatives.items():
            kind, box, members, original = targets[index]
            score, text, words = max(variants, key=lambda value: value[0])
            if kind == 'label_code':
                original, core, prefix, digits = original
                choices = [(value[0], value[1].strip(_CODE_EDGES)) for value in variants]
                score, revised_core = max(choices)
                shape = re.fullmatch(r'([A-Za-z]{2,8})([0-9]{1,4})', revised_core)
                if (len(choices) != 2 or any(value != revised_core or confidence < 85 for confidence, value in choices)
                        or not shape or shape[1].casefold() != prefix or len(shape[2]) != digits
                        or not _label_code_edit(core, revised_core)
                        or score < max(90, _score(members) + 15)):
                    continue
                start = original.text.index(core)
                text = original.text[:start] + revised_core + original.text[start + len(core):]
                revised = Word(text, original.bbox)
                revised.__dict__.update({k: v for k, v in original.__dict__.items() if k not in ('text', 'bbox')})
                revised.__dict__['confidence'] = score
                replacements[id(original)] = revised
                continue
            if kind in ('word', 'code'):
                agreement = sum(value[1] == text and value[0] >= (75 if kind == 'code' else 80)
                                for value in variants) >= 2
                gain = 1 if agreement else 3
                if kind == 'code':
                    original, patterns = original
                    shape = re.fullmatch('([A-Za-z]+)([0-9]+)', text)
                    if not (agreement and shape and (len(shape[1]), len(shape[2])) in patterns
                            and _code_edit(original.text, text) and score >= 85 and score >= _score(members) + 20):
                        continue
                elif not (_one_edit(original.text, text) and score >= 93 and score >= _score(members) + gain):
                    if (_one_edit(original.text, text) and len(variants) == 2
                            and all(value[1] == text for value in variants)):
                        proposals[id(original)] = text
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
        context_warnings = ()
        if proposals:
            contextual, context_warnings = _context_retries(image, lines, proposals, dimensions, retry,
                run=run, settings=settings, env=env, deadline=deadline,
                frame_budget=64 - len(frame_geometry),
                pixel_budget=min(settings.max_ocr_pixels, settings.max_page_pixels) - pixels, usage=context_usage)
            replacements.update(contextual)
        if not removed and not replacements:
            return lines, (*context_warnings, *(('ocr_region_limit_exceeded',) if limited else ()))
        from ._ocr_tables import _word_rows
        remaining = [[replacements.get(id(w), w) for w in line.words if id(w) not in removed] for line in lines]
        remaining += _word_rows(additions)
        return _reconstruct_lines([row for row in remaining if row]), ('ocr_region_refined', *context_warnings,
            *(('ocr_region_limit_exceeded',) if limited else ()))
    except TimeoutError:
        return lines, ('ocr_region_timeout',)
    except (OSError, ValueError, KeyError, csv.Error, UnicodeError):
        return lines, ('ocr_region_failed',)
    finally:
        if usage is not None:
            accounted = frame_geometry or frames
            usage.update(frames=len(accounted) + context_usage.get('frames', 0),
                pixels=sum(frame.width * frame.height for frame in accounted) + context_usage.get('pixels', 0))
        for frame in frames:
            frame.close()
