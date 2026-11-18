# SPDX-License-Identifier: Apache-2.0
"""Bounded, image-grounded OCR refinement; no dictionaries or generated text."""
from __future__ import annotations

import csv
import io
import math
import re
import time
from contextlib import closing
from dataclasses import replace

from .paper_columnfix import Word, plain_sum
from ._ocr_frames import release_frames


def _hangul(text):
    return any("\uac00" <= char <= "\ud7af" for char in text)


def _replace_words(lines, replacements):
    from ._ocr import _word_text
    result = []
    for line_index, line in enumerate(lines):
        words = tuple(replacements.get((line_index, i), word) for i, word in enumerate(line.words))
        if any(word is not old for word, old in zip(words, line.words)):
            rebuilt = replace(line, text=_word_text(words))
            rebuilt.__dict__["words"] = words
            result.append(rebuilt)
        else:
            result.append(line)
    return result


def refine_spacing(image, lines, dimensions):
    """Measure blank columns between Hangul fragments, not OCR's word labels.

    Loose word boxes sometimes start after a missed syllable. Ink inside such a
    box gap is evidence to join it; a true word space is a wider empty interval.
    No language dictionary or predicted sentence is used.
    """
    from .paper_columnfix import median
    sx, sy = image.width / dimensions[0], image.height / dimensions[1]
    replacements = {}
    for line_index, line in enumerate(lines):
        if getattr(line, 'axis_label', False):
            continue
        typical = median([word.bbox.height for word in line.words])
        for word_index, (previous, word) in enumerate(zip(line.words, line.words[1:]), 1):
            numeric = (re.fullmatch(r'\d+(?:[.,]\d*)?', previous.text)
                       and re.fullmatch(r'\d+(?:[.,]\d+)?[:;.,]?', word.text))
            numeric_hangul = previous.text[-1:].isdigit() and _hangul(word.text[:1])
            if not numeric and not numeric_hangul and not (_hangul(previous.text[-1:]) and _hangul(word.text[:1])):
                continue
            left, right = math.floor(previous.bbox.x1 * sx), math.ceil(word.bbox.x0 * sx)
            if numeric:
                # OCR/font bounds can include blank side bearings. Inspect the
                # inner edges as well as the gap before joining number fragments.
                padding = max(2, math.ceil(min(previous.bbox.height, word.bbox.height) * sx * .4))
                left, right = max(0, left - padding), min(image.width, right + padding)
            top = max(0, math.floor(min(previous.bbox.y0, word.bbox.y0) * sy) - 1)
            bottom = min(image.height, math.ceil(max(previous.bbox.y1, word.bbox.y1) * sy) + 1)
            longest = 0
            if right > left and bottom > top:
                with image.crop((max(0, left), top, min(image.width, right), bottom)) as crop:
                    with crop.point(lambda p: 255 if p < 180 else 0) as ink:
                        xs, _ys = ink.getprojection()
                run = 0
                for value in xs:
                    run = 0 if value else run + 1
                    longest = max(longest, run)
            refined = Word(word.text, word.bbox)
            refined.__dict__.update(word.__dict__)
            trusted_words = (not numeric and not numeric_hangul and min(len(previous.text), len(word.text)) >= 2
                             and min(getattr(previous, 'confidence', 100), getattr(word, 'confidence', 100)) >= 90)
            threshold = .40 if trusted_words else .50
            refined.__dict__["space_before"] = longest + 1e-6 >= typical * sx * threshold
            replacements[line_index, word_index] = refined
    return _replace_words(lines, replacements)


def _dot_from_pixels(image, word, sx, sy):
    """A compact terminal component at the baseline is a dot, not a comma.

    Use the actual letter components to estimate this word's baseline. A comma
    with a descending tail, a connected mark, or ambiguous geometry is retained.
    """
    # A connected descender can lower the inferred baseline as far as a comma
    # tail. In that case a terminal mark is genuinely ambiguous; keep the OCR
    # output rather than converting a real comma (e.g. 'dog,') into a period.
    if any(char in "gjpqy" for char in word.text[:-1]):
        return False
    box = word.bbox
    bounds = (max(0, math.floor(box.x0 * sx) - 2), max(0, math.floor(box.y0 * sy) - 2),
              min(image.width, math.ceil(box.x1 * sx) + 2),
              min(image.height, math.ceil(box.y1 * sy) + 2))
    if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
        return False
    with image.crop(bounds) as crop:
        with crop.point(lambda pixel: 255 if pixel < 180 else 0) as ink:
            xs, _ys = ink.getprojection()
            parts, start = [], None
            for x, value in enumerate([*xs, 0]):
                if value and start is None:
                    start = x
                elif not value and start is not None:
                    with ink.crop((start, 0, x, ink.height)) as component:
                        part = component.getbbox()
                    if part:
                        parts.append((part[2] - part[0], part[3] - part[1], part[3]))
                    start = None
    if len(parts) < 2:
        return False
    from .paper_columnfix import median
    body = parts[:-1]
    typical = median([part[1] for part in body])
    tall = [part for part in body if part[1] >= typical * 0.6]
    if not tall or typical < 6:
        return False
    baseline = median([part[2] for part in tall])
    width, height, bottom = parts[-1]
    tolerance = 1 if word.text[:-1].isdigit() else 0
    return (width <= typical * 0.40 and height <= typical * 0.30
            and height <= width * 1.5 and bottom <= baseline + tolerance)


def refine_punctuation(image, lines, dimensions, *, low_resolution):
    if not low_resolution:
        return lines, 0
    sx, sy = image.width / dimensions[0], image.height / dimensions[1]
    replacements = {}
    inspected = 0
    for line_index, line in enumerate(lines):
        for word_index, word in enumerate(line.words):
            numeric = (re.fullmatch(r"[0-9.,]+", word.text)
                       and word.text.count(",") + word.text.count(".") >= 2)
            if not numeric and (not word.text.endswith(",") or len(word.text) < 2):
                continue
            inspected += 1
            if inspected > 256:
                return _replace_words(lines, replacements), len(replacements)
            if numeric:
                text = _numeric_marks_from_pixels(image, word, sx, sy)
                if text != word.text:
                    replacements[line_index, word_index] = Word(text, word.bbox)
            elif _dot_from_pixels(image, word, sx, sy):
                replacements[line_index, word_index] = Word(word.text[:-1] + ".", word.bbox)
    return _replace_words(lines, replacements), len(replacements)


def _numeric_marks_from_pixels(image, word, sx, sy):
    """Align all isolated marks in a number; never infer a decimal convention.

    Thousands separators and decimal separators can coexist. Change a comma
    only when its pixel component is a compact dot at the numeric baseline.
    If the counts do not match, the number is left untouched.
    """
    from .paper_columnfix import median
    box = word.bbox
    bounds = (max(0, math.floor(box.x0 * sx) - 2), max(0, math.floor(box.y0 * sy) - 2),
              min(image.width, math.ceil(box.x1 * sx) + 2),
              min(image.height, math.ceil(box.y1 * sy) + 2))
    if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
        return word.text
    with image.crop(bounds) as crop:
        with crop.point(lambda p: 255 if p < 180 else 0) as ink:
            xs, _ys = ink.getprojection()
            parts, start = [], None
            for x, value in enumerate([*xs, 0]):
                if value and start is None:
                    start = x
                elif not value and start is not None:
                    with ink.crop((start, 0, x, ink.height)) as component:
                        part = component.getbbox()
                    if part:
                        parts.append((part[2] - part[0], part[3] - part[1], part[3]))
                    start = None
    if len(parts) < 4:
        return word.text
    height = max(part[1] for part in parts)
    marks = [part for part in parts if part[1] <= height * 0.35 and part[0] <= height * 0.40]
    bodies = [part for part in parts if part[1] >= height * 0.60]
    indices = [i for i, char in enumerate(word.text) if char in ",."]
    if len(marks) != len(indices) or len(bodies) < 2:
        return word.text
    baseline = median([part[2] for part in bodies])
    text = list(word.text)
    for i, (width, mark_height, bottom) in zip(indices, marks):
        if text[i] == "," and mark_height <= width * 1.5 and bottom <= baseline:
            text[i] = "."
    return "".join(text)


def refine_words(image, lines, dimensions, command, *, run, settings, env, deadline,
                 low_resolution=False):
    """Re-read low-confidence word crops in one call, with a confidence-gain gate.

    True Latin abbreviations are included as negative controls. A script repair
    needs the same crop to yield >=85 confidence and a >=10-point gain. ASCII
    repairs require a one-letter difference, or a strong numeric-to-word gain.
    On any page, a short ASCII code alone on its line (a table cell or label) that
    starts with a capital or holds a digit and is read below 60 confidence is
    re-read at twice the size; only a single letter/digit swap with >=85
    confidence and a >=30-point gain replaces it ("A1" read as "At").
    Original word boxes are preserved; nothing is filled from a dictionary.
    """
    korean = "kor" in settings.ocr_languages.casefold().split("+")
    if deadline <= time.monotonic():
        return lines, ("ocr_refinement_timeout",)
    targets = []
    sx, sy = image.width / dimensions[0], image.height / dimensions[1]
    for line_index, line in enumerate(lines):
        words = line.words
        for word_index, word in enumerate(words):
            if deadline <= time.monotonic():
                return lines, ("ocr_refinement_timeout",)
            core = word.text.strip("()[]{}<>《》.,:;!?'\"“”‘’")
            damaged_parenthetical = (korean and re.fullmatch(r'[0-9]+[《》][0-9]+', core)
                and word_index + 1 < len(words)
                and re.fullmatch(r'[A-Za-z]{3,24}\)', words[word_index + 1].text))
            candidate = (re.fullmatch(r"[A-Za-z0-9|]{2,16}", core) and
                         (any(char.isalpha() for char in core) or len(core) >= 4 or "|" in core)) or damaged_parenthetical
            if (not candidate or getattr(word, "confidence", 100) >= (85 if korean else 80)):
                continue
            before = any(_hangul(w.text) for w in words[max(0, word_index - 2):word_index])
            after = any(_hangul(w.text) for w in words[word_index + 1:word_index + 3])
            if damaged_parenthetical and before:
                targets.append((line_index, word_index, word, 'parenthetical'))
            elif korean and word_index > 0 and (before or after):
                targets.append((line_index, word_index, word, "script"))
            elif low_resolution:
                targets.append((line_index, word_index, word, "small"))
            elif (len(words) == 1 and core.isascii() and len(core) <= 8
                  and (core[0].isupper() or any(char.isdigit() for char in core))
                  and getattr(word, "confidence", 100) < 60):
                targets.append((line_index, word_index, word, "code"))
    if not targets:
        return lines, ()
    limited = len(targets) > 64
    if limited:
        targets = sorted(targets, key=lambda target: getattr(target[2], "confidence", 100))[:64]
    from PIL import Image, ImageOps
    crops, pixels = [], 0
    try:
        for _line, _word, word, kind in targets:
            if deadline <= time.monotonic():
                return lines, ("ocr_refinement_timeout",)
            box = word.bbox
            margin = 1 if kind == "small" else 2
            bounds = (max(0, math.floor(box.x0 * sx) - margin), max(0, math.floor(box.y0 * sy) - margin),
                      min(image.width, math.ceil(box.x1 * sx) + margin),
                      min(image.height, math.ceil(box.y1 * sy) + margin))
            factor = (min(3, int(settings.ocr_dpi / max(1, sx * 72))) if kind == "small"
                      else 2 if kind == "code" else 1)
            factor = max(1, factor)
            pixels += ((bounds[2] - bounds[0]) * factor + 20) * ((bounds[3] - bounds[1]) * factor + 20)
            if pixels > min(settings.max_ocr_pixels, settings.max_page_pixels):
                return lines, ("ocr_refinement_limit_exceeded",)
            with closing(image.crop(bounds)) as crop:
                if factor > 1:
                    with closing(crop.resize((crop.width * factor, crop.height * factor), Image.Resampling.BICUBIC)) as high:
                        crops.append(ImageOps.expand(high, border=10, fill=255))
                else:
                    crops.append(ImageOps.expand(crop, border=10, fill=255))
        if deadline <= time.monotonic():
            return lines, ("ocr_refinement_timeout",)
        with io.BytesIO() as buffer:
            crops[0].save(buffer, format="TIFF", save_all=True, append_images=crops[1:],
                          compression="tiff_lzw")
            payload = buffer.getvalue()
        release_frames(crops)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return lines, ("ocr_refinement_timeout",)
        retry = list(command)
        retry[retry.index("--psm") + 1] = "7"
        try:
            code, data = run(retry, payload, timeout=remaining,
                max_bytes=min(settings.max_json_bytes, settings.max_chars_per_page * 256), env=env)
        except TimeoutError:
            return lines, ("ocr_refinement_timeout",)
        if code:
            return lines, ("ocr_refinement_failed",)
        groups = {}
        for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig")), delimiter="\t", quoting=csv.QUOTE_NONE):
            if row.get("level") != "5" or not (row.get("text") or "").strip():
                continue
            page = int(row["page_num"]) - 1
            score = float(row["conf"])
            if not 0 <= page < len(targets) or not math.isfinite(score) or not 0 <= score <= 100:
                continue
            groups.setdefault(page, []).append((row["text"].strip(), score))
        replacements = {}
        for page, fragments in groups.items():
            text = "".join(text for text, _score in fragments)
            score = plain_sum(score * len(text) for text, score in fragments) / max(1, len(text))
            line_index, word_index, original, kind = targets[page]
            core = original.text.strip("()[]{}<>《》.,:;!?'\"“”‘’")
            retry_core = text.strip("()[]{}<>《》.,:;!?'\"“”‘’")
            valid_script = (kind == "script" and text and len(text) <= 16
                            and all("\uac00" <= char <= "\ud7af" for char in text))
            valid_word = (text.isascii() and text.isalpha()
                          and len(text) == len(original.text)
                          and sum(a.casefold() != b.casefold() for a, b in zip(text, original.text)) <= 1)
            numeric_word = (kind == "script" and
                            (core.isdigit() and len(core) >= 4
                             or "|" in core and re.fullmatch(r"[0-9|]{2,16}", core))
                            and retry_core.isascii() and retry_core.isalpha() and 2 <= len(retry_core) <= 16
                            and score >= (90 if "|" in core else 95)
                            and score >= getattr(original, "confidence", 100) + 20)
            numeric_marks = (core.isdigit() and re.fullmatch(r"\d+(?:[.,]\d+)+", text)
                             and re.sub(r"[.,]", "", text) == core and score >= 90)
            parenthetical = (kind == 'parenthetical' and re.fullmatch(r'\([A-Za-z]{2,16}', text)
                             and score >= 95 and score >= getattr(original, 'confidence', 100) + 30)
            swaps = [(a, b) for a, b in zip(core, retry_core) if a != b]
            code = (kind == "code" and retry_core.isascii() and retry_core.isalnum()
                    and len(retry_core) == len(core) and len(swaps) == 1
                    and swaps[0][0].isdigit() != swaps[0][1].isdigit()
                    and score >= getattr(original, "confidence", 100) + 30)
            if code:
                text = original.text.replace(core, retry_core, 1)
            elif kind == "code":
                continue
            if ((valid_script or valid_word or numeric_word or numeric_marks or parenthetical or code)
                    and score >= (85 if kind in ("script", "code") else 90)
                    and score >= getattr(original, "confidence", 100) + 10):
                if text == original.text:
                    continue
                refined = Word(text, original.bbox)
                refined.__dict__["confidence"] = score
                replacements[line_index, word_index] = refined
        changed = [kind for li, wi, _word, kind in targets if (li, wi) in replacements]
        warnings = ["ocr_refinement_limit_exceeded"] if limited else []
        if "script" in changed:
            warnings.append("ocr_script_refined")
        if "small" in changed or "code" in changed:
            warnings.append("ocr_word_refined")
        if 'parenthetical' in changed:
            warnings.append('ocr_parenthetical_refined')
        return _replace_words(lines, replacements), tuple(warnings)
    except (OSError, ValueError, KeyError, csv.Error, UnicodeError):
        return lines, ("ocr_refinement_failed",)
    finally:
        for crop in crops:
            crop.close()
