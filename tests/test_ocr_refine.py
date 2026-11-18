# SPDX-License-Identifier: Apache-2.0
"""Negative controls, hard budgets and coordinates for image-grounded refinement."""
from __future__ import annotations

import io
import time

import pytest
from PIL import Image, ImageDraw

from sailing_pdf import Box, Settings, TextLine, Word
from sailing_pdf._ocr_refine import refine_punctuation, refine_spacing, refine_words
from test_ocr import scan_font


def _line(words):
    line = TextLine(" ".join(word.text for word in words), Box(0, 0, 200, 30))
    line.__dict__["words"] = tuple(words)
    return line


def _script_line(text="WSS", confidence=60):
    word = Word(text, Box(40, 5, 70, 25))
    word.__dict__["confidence"] = confidence
    return _line([Word("한글", Box(5, 5, 30, 25)), word, Word("본문", Box(80, 5, 110, 25))])


@pytest.mark.parametrize("source,expected", [
    ("order.", "order."), ("order,", "order,"), ("Letters,", "Letters,"),
    ("101.", "101."), ("117,", "117,"), ("dog,", "dog,"), ("A dog,", "A dog,"),
])
def test_punctuation_uses_pixels_and_preserves_real_commas(source, expected):
    with Image.new("L", (600, 180), 255) as high:
        draw, font = ImageDraw.Draw(high), scan_font(25)
        # This classifier requires an isolated mark. Font-dependent kerning can
        # join 'r.' after downsampling, which is intentionally left ambiguous.
        draw.text((30, 30), source[:-1], font=font, fill=0)
        draw.text((34 + draw.textlength(source[:-1], font=font), 30), source[-1:], font=font, fill=0)
        with high.resize((200, 60), Image.Resampling.LANCZOS) as low:
            with low.resize((400, 120), Image.Resampling.BICUBIC) as image:
                with image.point(lambda p: 255 if p < 180 else 0) as ink:
                    bounds = ink.getbbox()
                box = Box(*(value / 2 for value in bounds))
                # Even deliberately incorrect comma labels must not corrupt
                # real commas. None of the expected strings reaches refinement.
                line = _line([Word(source.replace(".", ","), box)])
                result, _count = refine_punctuation(image, [line], (200, 60), low_resolution=True)
                assert result[0].text == expected
                assert result[0].words[0].bbox == box


@pytest.mark.parametrize("source", ["1,250.75", "1,250,750", "1.250,75", "12,345.67"])
def test_numeric_separator_repair_preserves_decimal_conventions(source):
    with Image.new("L", (600, 180), 255) as high:
        ImageDraw.Draw(high).text((30, 30), source, font=scan_font(25), fill=0)
        with high.resize((200, 60), Image.Resampling.LANCZOS) as low:
            with low.resize((400, 120), Image.Resampling.BICUBIC) as image:
                with image.point(lambda p: 255 if p < 180 else 0) as ink:
                    box = Box(*(v / 2 for v in ink.getbbox()))
                line = _line([Word(source.replace(".", ","), box)])
                result, _count = refine_punctuation(image, [line], (200, 60), low_resolution=True)
                assert result[0].text == source


@pytest.mark.parametrize("recognized,confidence,expected", [
    ("내용을", 95, "한글 내용을 본문"),
    ("내용을", 80, "한글 WSS 본문"),
    ("CPU", 99, "한글 WSS 본문"),
    ("내용CPU", 99, "한글 WSS 본문"),
])
def test_script_retry_requires_matching_crop_hangul_and_confidence_gain(recognized, confidence, expected):
    calls = []

    def recognition(command, payload, **kwargs):
        calls.append((command, kwargs))
        with Image.open(io.BytesIO(payload)) as tiff:
            assert tiff.n_frames == 1
        text = ("level\tpage_num\tconf\ttext\n5\t1\t" + str(confidence) + "\t" + recognized + "\n")
        return 0, text.encode("utf-8")

    with Image.new("L", (200, 100), 255) as image:
        original = _script_line()
        result, warnings = refine_words(image, [original], (200, 100), ["tesseract", "--psm", "6"],
            run=recognition, settings=Settings(ocr_languages="kor+eng"), env={}, deadline=time.monotonic() + 2)
        assert result[0].text == expected
        assert result[0].words[1].bbox == original.words[1].bbox
        assert original.words[1].text == "WSS"
        assert len(calls) == 1 and calls[0][0][-1] == "7"
        assert 0 < calls[0][1]["timeout"] <= 2
        assert bool(warnings) == ("내용을" in expected)


def test_native_abbreviations_and_high_confidence_text_are_preserved():
    lines = [_script_line("CPU", 98), _script_line("API", 96), _script_line("WSS", 90)]
    with Image.new("L", (200, 100), 255) as image:
        result, warnings = refine_words(image, lines, (200, 100), ["tesseract", "--psm", "6"],
            run=lambda *a, **k: pytest.fail("unexpected retry"), settings=Settings(ocr_languages="kor+eng"),
            env={}, deadline=time.monotonic() + 2)
    assert result == lines and not warnings


@pytest.mark.parametrize('recognized,score,expected', [
    ('(Example', 97, '추출 (Example Reference)'),
    ('(Example', 94, '추출 0《12345 Reference)'),
    ('Example', 99, '추출 0《12345 Reference)'),
    ('(012345', 99, '추출 0《12345 Reference)'),
])
def test_damaged_parenthetical_requires_crop_evidence_and_confidence(recognized, score, expected):
    damaged = Word('0《12345', Box(50, 10, 100, 30))
    damaged.__dict__['confidence'] = 32
    line = _line([Word('추출', Box(5, 10, 40, 30)), damaged, Word('Reference)', Box(105, 10, 180, 30))])
    def recognition(*_args, **_kwargs):
        return 0, f'level\tpage_num\tconf\ttext\n5\t1\t{score}\t{recognized}\n'.encode()
    with Image.new('L', (200, 100), 255) as image:
        result, _warnings = refine_words(image, [line], (200, 100), ['tesseract', '--psm', '6'],
            run=recognition, settings=Settings(ocr_languages='kor+eng'), env={}, deadline=time.monotonic() + 2)
    assert result[0].text == expected
    assert damaged.text == '0《12345'


@pytest.mark.parametrize('font_size', [10, 25, 42])
@pytest.mark.parametrize('separator', ['', ' '])
def test_digit_fragment_spacing_uses_actual_pixels(font_size, separator):
    with Image.new('L', (600, 180), 255) as image:
        draw, font = ImageDraw.Draw(image), scan_font(font_size)
        draw.text((20, 30), '01', font=font, fill=0)
        second_x = 20 + draw.textlength('01' + separator, font=font)
        draw.text((second_x, 30), '1:', font=font, fill=0)
        first_box = Box(*draw.textbbox((20, 30), '01', font=font))
        second_box = Box(*draw.textbbox((second_x, 30), '1:', font=font))
        result = refine_spacing(image, [_line([Word('01', first_box), Word('1:', second_box)])], image.size)
        assert result[0].text == '01' + separator + '1:'


@pytest.mark.parametrize("reason", ["timeout", "pixels", "process"])
def test_refinement_is_bounded_and_keeps_original_on_failure(reason):
    settings = Settings(ocr_languages="kor+eng", max_ocr_pixels=1 if reason == "pixels" else 8_000_000)
    lines = [_script_line()]

    def run(*args, **kwargs):
        if reason == "process":
            raise TimeoutError("process_timeout")
        pytest.fail("retry ran despite an exhausted budget")

    with Image.new("L", (200, 100), 255) as image:
        result, warnings = refine_words(image, lines, (200, 100), ["tesseract", "--psm", "6"],
            run=run, settings=settings, env={}, deadline=time.monotonic() + (-1 if reason == "timeout" else 2))
    assert result == lines
    assert warnings == (("ocr_refinement_timeout",) if reason in ("timeout", "process") else
                        ("ocr_refinement_limit_exceeded",))


def test_large_refinement_request_retries_only_64_lowest_confidence_crops():
    frames = []
    def run(command, payload, **kwargs):
        with Image.open(io.BytesIO(payload)) as tiff:
            frames.append(tiff.n_frames)
        return 0, b"level\tpage_num\tconf\ttext\n"
    with Image.new("L", (200, 100), 255) as image:
        lines = [_script_line(confidence=60)] * 70
        result, warnings = refine_words(image, lines, (200, 100), ["tesseract", "--psm", "6"],
            run=run, settings=Settings(ocr_languages="kor+eng"), env={}, deadline=time.monotonic() + 5)
    assert result == lines and frames == [64]
    assert warnings == ("ocr_refinement_limit_exceeded",)


@pytest.mark.parametrize("original,retry,score,expected", [
    ("2338", "2,338", 96, "2,338"),
    ("2338", "2,339", 99, "2338"),
    ("2338", "2,338", 80, "2338"),
    ("《600001", "(Random", 96, "(Random"),
    ("CPU", "(Random", 99, "CPU"),
    ("40|", "API", 96, "API"),
    ("40|", "API", 91, "API"),
    ("40|", "API", 89, "40|"),
    ("200", "ZOO", 99, "200"),
])
def test_pixel_retry_can_restore_numeric_marks_and_punctuated_script_errors(original, retry, score, expected):
    def run(*args, **kwargs):
        return 0, f"level\tpage_num\tconf\ttext\n5\t1\t{score}\t{retry}\n".encode()
    with Image.new("L", (200, 100), 255) as image:
        result, _ = refine_words(image, [_script_line(original, 60)], (200, 100),
            ["tesseract", "--psm", "6"], run=run, settings=Settings(ocr_languages="kor+eng"),
            env={}, deadline=time.monotonic() + 2)
    assert result[0].words[1].text == expected


@pytest.mark.parametrize("original,confidence,retry,score,expected,calls", [
    ("At", 40, "A1", 89, "A1", 1),     # a cell code: one letter/digit swap, large gain
    ("At", 40, "Ab", 95, "At", 1),     # letter for letter is not a code repair
    ("At", 40, "A12", 95, "At", 1),    # length must stay
    ("At", 40, "A1", 65, "At", 1),     # gain below 30 points
    ("At", 70, "A1", 99, "At", 0),     # confident words are not re-read
    ("ee", 30, "e1", 99, "ee", 0),     # lower-case noise is not a code
])
def test_lone_low_confidence_code_needs_a_digit_swap_and_a_large_gain(
        original, confidence, retry, score, expected, calls):
    sent = []

    def run(*args, **kwargs):
        sent.append(args)
        return 0, f"level\tpage_num\tconf\ttext\n5\t1\t{score}\t{retry}\n".encode()
    word = Word(original, Box(40, 5, 70, 25))
    word.__dict__["confidence"] = confidence
    with Image.new("L", (200, 100), 255) as image:
        result, warnings = refine_words(image, [_line([word])], (200, 100),
            ["tesseract", "--psm", "6"], run=run, settings=Settings(ocr_languages="eng"),
            env={}, deadline=time.monotonic() + 2)
    assert result[0].words[0].text == expected and len(sent) == calls
    assert ("ocr_word_refined" in warnings) == (expected != original)


def test_spacing_requires_visible_blank_columns():
    with Image.new("L", (200, 50), 255) as image:
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 5, 20, 25), fill=0)
        draw.rectangle((24, 5, 44, 25), fill=0)
        draw.rectangle((65, 5, 85, 25), fill=0)
        original = _line([Word("문서", Box(0, 5, 20, 25)), Word("의", Box(24, 5, 44, 25)),
                          Word("본문", Box(65, 5, 85, 25))])
        result = refine_spacing(image, [original], (200, 50))
    assert result[0].text == "문서의 본문"
    assert [w.bbox for w in result[0].words] == [w.bbox for w in original.words]


def test_cached_page_and_words_share_one_batched_retry(pdf, monkeypatch):
    import sailing_pdf
    from sailing_pdf import _ocr, _ocr_runtime
    from test_ocr import scanned
    scanned(pdf)
    calls = []
    monkeypatch.setattr(_ocr_runtime.shutil, "which", lambda _: "tesseract")
    # A controllable clock: page preparation takes no time, the first recognition
    # takes 0.5 s. With the wall clock, preparation time on a loaded machine (and the
    # 15.6 ms Windows tick) decided whether the first call saw exactly 3 s.
    clock = [1000.0]
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])

    def recognition(command, payload, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            clock[0] += 0.5
            rows = ("level\tpage_num\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext\n"
                    "5\t1\t1\t1\t1\t50\t100\t50\t24\t95\t한글\n"
                    "5\t1\t1\t1\t1\t110\t100\t60\t24\t60\tWSS\n"
                    "5\t1\t1\t1\t1\t180\t100\t50\t24\t95\t본문\n")
        else:
            assert len(calls) == 2
            rows = "level\tpage_num\tconf\ttext\n5\t1\t95\t내용을\n"
        return 0, rows.encode("utf-8")

    monkeypatch.setattr(_ocr, "run_bounded", recognition)
    with sailing_pdf.open(pdf, settings=Settings(ocr_languages="kor+eng", ocr_timeout=3)) as document:
        page = document[0]
        first = page.extract()
        words = page.get_text("words")
        assert "내용을" in first.text and "WSS" not in first.text
        assert any(word[4] == "내용을" for word in words)
        assert page.extract(dpi=144).text == first.text
    assert len(calls) == 2
    # The first call gets the whole page budget; the batched retry gets what the first
    # call left of that same deadline, not a fresh budget.
    assert calls[0]["timeout"] == 3
    assert calls[1]["timeout"] == 2.5
