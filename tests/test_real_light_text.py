# SPDX-License-Identifier: Apache-2.0
"""White prose on the original paired TEMPO poster, without answer injection."""

from contextlib import closing
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path

from PIL import Image
import pytest
import sailing_pdf
from sailing_pdf import _ocr, _ocr_light_text as light
from sailing_pdf._ocr_runtime import external_command
from sailing_pdf import Box, Word
from test_real_color_text import _lines
from test_real_color_text import original_page as original_page
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


def _read(name):
    return json.loads((ROOT / "docs" / name).read_text(encoding="utf-8"))


@pytest.fixture
def actual_proposals():
    primary = _read("web-real-poster-white-achromatic.json")
    context = _read("web-real-poster-white-min-channel-valid.json")
    variants = []
    for data, frame in ((primary, "1"), (primary, "2"), (context, "1"), (context, "2")):
        words = []
        for row in data["words"]:
            if row["page_num"] != frame:
                continue
            x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
            word = Word(row["text"], Box(x, y, x + w, y + h))
            word.__dict__["confidence"] = float(row["conf"])
            words.append(word)
        variants.append(words)
    return variants


def test_actual_two_signal_proposals_match_independent_white_reference(actual_proposals):
    words = light.agreed_words(*actual_proposals)
    assert words is not None
    expected = " ".join(_read("web-real-poster-white-reference.json")["lines"])
    assert " ".join(w.text for w in words) == expected
    assert [w.bbox for w in words] == [w.bbox for w in actual_proposals[0]]


@pytest.mark.parametrize("fault", ["letter_disagreement", "case_context_disagreement", "low_primary_score", "weak_quadruple"])
def test_actual_two_signal_proposals_reject_uncertain_changes(actual_proposals, fault):
    frames = deepcopy(actual_proposals)
    if fault == "letter_disagreement":
        index = next(i for i, w in enumerate(frames[1]) if w.text == "resolution")
        object.__setattr__(frames[1][index], "text", "resqlution")
    elif fault == "case_context_disagreement":
        object.__setattr__(frames[3][0], "text", "TEMPO’S")
    elif fault == "low_primary_score":
        index = next(i for i, w in enumerate(frames[0]) if w.text == "resolution")
        frames[0][index].__dict__["confidence"] = 79
    else:
        for frame, score in zip(frames, (40, 45, 75, 80)):
            object.__setattr__(frame[0], "text", "TEMPO’s")
            frame[0].__dict__["confidence"] = score
    assert light.agreed_words(*frames) is None


def test_original_poster_white_body_is_recovered_with_native_records_preserved(monkeypatch):
    import psutil

    before = _read("web-real-tempo-bullets-before.json")
    reference = _read("web-real-poster-white-reference.json")
    path = cached("web-real-corpus/tempo-paired.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before["input_sha256"]
    prefix = external_command()
    assert prefix, "existing external OCR runtime required for actual inference"
    batches = []
    replay_path = os.environ.get("SAILING_PDF_LIGHT_TEXT_REPLAY")
    replay = json.loads(Path(replay_path).read_text(encoding="utf-8"))["calls"] if replay_path else None
    fresh_call = os.environ.get("SAILING_PDF_LIGHT_TEXT_FRESH_CALL")
    fresh_frames = 0
    run = _ocr.run_bounded
    aligned = light.render_aligned
    aligned_pixels = []

    def checked_aligned(page, box, size):
        bitmap = aligned(page, box, size)
        try:
            with closing(bitmap.to_pil()) as view:
                with closing(view.convert("RGB")) as pixels:
                    digest = hashlib.sha256(pixels.tobytes()).hexdigest()
                    assert digest == "97a7a1a72b290834f8fe10e5bad7546e34cc78926d0c3c0ad756ebd8bcc08076"
                    aligned_pixels.append(digest)
            return bitmap
        except BaseException:
            bitmap.close()
            raise

    monkeypatch.setattr(light, "render_aligned", checked_aligned)

    def recognize(command, payload, **kwargs):
        nonlocal fresh_frames
        with closing(Image.open(io.BytesIO(payload))) as image:
            count = image.n_frames
            sizes, pixel_hashes = [], []
            for index in range(count):
                image.seek(index)
                sizes.append(image.size)
                pixel_hashes.append(hashlib.sha256(image.tobytes()).hexdigest())
        assert sum(b["frames"] for b in batches) + count <= 12
        replayed = replay is not None and str(len(batches)) != fresh_call
        if replayed:
            previous = replay[len(batches)]
            if "pixel_sha256" in previous:
                assert pixel_hashes == previous["pixel_sha256"]
            else:
                assert hashlib.sha256(payload).hexdigest() == previous["payload_sha256"]
            assert [list(size) for size in sizes] == previous["sizes"]
            code, data = previous["code"], previous["tsv"].encode("utf-8")
        else:
            if replay is not None:
                assert fresh_frames + count <= 4
            fresh_frames += count
            code, data = run(command, payload, **dict(kwargs, memory_mb=256))
        batches.append(dict(frames=count, sizes=sizes, code=code, payload_sha256=hashlib.sha256(payload).hexdigest(),
                            pixel_sha256=pixel_hashes, replayed=replayed,
                            tsv=data.decode("utf-8-sig")))
        return code, data

    monkeypatch.setattr(_ocr, "run_bounded", recognize)
    process = psutil.Process()
    affinity = process.cpu_affinity()
    process.cpu_affinity(affinity[:1])
    try:
        with sailing_pdf.open(path, settings=sailing_pdf.Settings(
            ocr="auto", ocr_languages="eng", ocr_timeout=10,
            tesseract_command=prefix[0],
        )) as document:
            page = document[1]
            result = page.extract()
            words = page.get_text("words")
            snapshot = dict(source="tempo-paired-pdf", page=2, input_sha256=before["input_sha256"],
                            text=result.text, warnings=result.diagnostics.warnings,
                            work=page._memo.get("ocr_light_text_work"), calls=batches,
                            words=words, aligned_pixels=aligned_pixels,
                            recognition_mode="sha256_checked_replay_with_selected_actual" if fresh_call else "sha256_checked_replay" if replay else "actual_model",
                            ocr_lines=[l.text for l in page._memo["ocr_lines"][0]])
            if target := os.environ.get("SAILING_PDF_LIGHT_TEXT_EVIDENCE"):
                Path(target).write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            assert " ".join(reference["lines"]) in " ".join(result.text.split())
            keys = {tuple(w[:5]) for w in before["words"]}
            assert [list(w[:5]) for w in words if tuple(w[:5]) in keys] == [w[:5] for w in before["words"]]
            glyphs, chars = page._memo["prepared"]
            assert [[g.index, g.char, g.x0, g.y0, g.x1, g.y1, g.upright] for g in glyphs] == before["glyphs"]
            assert chars == before["raw_chars"]
            assert "ocr_light_text_restored" in result.diagnostics.warnings
            assert len(aligned_pixels) == 1
            assert "ocr_graphic_fragment_removed" in result.diagnostics.warnings
            assert page._memo["ocr_lines"][0][0].text == "TEMPO"
            assert not any("§" in line.text or "\\" in line.text for line in page._memo["ocr_lines"][0])
    finally:
        process.cpu_affinity(affinity)


@pytest.mark.parametrize("guard", ["four_frames_required", "pixel_budget"])
def test_white_refinement_reserves_resources_before_rendering(monkeypatch, original_page, guard):
    import time

    page, glyphs, baseline = original_page
    lines = _lines(baseline["ocr_lines"])

    def forbidden(*_args, **_kwargs):
        raise AssertionError("resource refusal reached rendering or OCR")

    monkeypatch.setattr(page, "render", forbidden)
    monkeypatch.setattr(light, "render_aligned", forbidden)
    out, warnings = light.refine_light_text(
        page, lines, (792, 612), glyphs, baseline["source_dpi"] / 72,
        ["unused", "--psm", "3"], run=forbidden, settings=sailing_pdf.Settings(),
        env={}, deadline=time.monotonic() + 5,
        frame_budget=3 if guard == "four_frames_required" else 4,
        pixel_budget=100 if guard == "pixel_budget" else 2_000_000,
    )
    assert out is lines and warnings == ("ocr_light_text_limit_exceeded",)


def test_white_refinement_closes_all_signal_and_frame_images_before_recognition(monkeypatch, original_page):
    import time
    from PIL import ImageOps

    page, glyphs, _baseline = original_page
    saved = _read("web-real-light-text-public-ordered-final.json")
    before = _read("web-real-color-text-after.json")
    lines = _lines(before["ocr_lines"])
    frames, signals = [], []
    expand = ImageOps.expand
    white_signal, minimum_signal = light.white_signal, light.minimum_signal

    def expanded(*args, **kwargs):
        frame = expand(*args, **kwargs)
        frames.append(frame)
        return frame

    def signal(function):
        def collect(image):
            result = function(image)
            signals.append(result)
            return result
        return collect

    monkeypatch.setattr(ImageOps, "expand", expanded)
    monkeypatch.setattr(light, "white_signal", signal(white_signal))
    monkeypatch.setattr(light, "minimum_signal", signal(minimum_signal))

    def recognize(_command, payload, **_kwargs):
        assert len(frames) == 4
        for image in (*frames, *signals):
            with pytest.raises(ValueError, match="closed"):
                image.getpixel((0, 0))
        with closing(Image.open(io.BytesIO(payload))) as decoded:
            hashes = []
            for index in range(decoded.n_frames):
                decoded.seek(index)
                hashes.append(hashlib.sha256(decoded.tobytes()).hexdigest())
        assert hashes == saved["calls"][-1]["pixel_sha256"]
        return 0, saved["calls"][-1]["tsv"].encode("utf-8")

    usage = {}
    out, warnings = light.refine_light_text(
        page, lines, (792, 612), glyphs, before["source_dpi"] / 72,
        ["unused", "--psm", "3"], run=recognize, settings=sailing_pdf.Settings(),
        env={}, deadline=time.monotonic() + 5, frame_budget=4,
        pixel_budget=2_000_000, usage=usage,
    )
    additions = out[len(lines):]
    assert [line.text for line in additions] == _read("web-real-poster-white-reference.json")["lines"]
    assert len({line.raster_prose_group for line in additions}) == 1
    assert usage == dict(frames=4, pixels=1_428_251)
    assert warnings == ("ocr_light_text_restored", "ocr_light_text_low_confidence", "ocr_graphic_fragment_removed")


def test_actual_white_word_does_not_match_a_continuing_rule():
    import time

    with closing(Image.open(ROOT / "docs/assets/tempo-poster-pdf-original.png")) as image:
        assert not light.graphic_fragment(
            image, (24, 154, 66, 162), deadline=time.monotonic() + 2,
            work={"graphic_probe_pixels": 0}, pixel_budget=65536,
        )


def test_high_confidence_graphic_token_is_left_unchanged(monkeypatch):
    from sailing_pdf import TextLine

    row = _read("web-real-light-text-public-ordered-final.json")["words"]
    raw = next(w for w in row if "§" in w[4])
    symbol = Word(raw[4], Box(278.3887208332395, 57.21794352436555, 290.3896965774968, 73.20932681996905))
    symbol.__dict__["confidence"] = 99
    title = Word("TEMPO", Box(24, 40, 210, 60))
    line = TextLine("TEMPO " + symbol.text, Box(24, 40, 291, 74))
    line.__dict__["words"] = (title, symbol)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("high-confidence symbol reached a graphic probe")

    monkeypatch.setattr(light, "graphic_fragment", forbidden)
    with closing(Image.open(ROOT / "docs/assets/tempo-poster-pdf-original.png")) as image:
        assert light.graphic_candidates(
            image, [line], left=0, top=0, sx=1, sy=1, deadline=0,
            work={"graphic_probe_pixels": 0, "graphic_probes": 0}, pixel_budget=65536,
        ) == set()


def test_failed_white_recognition_keeps_existing_symbol_and_words(original_page):
    import time

    page, glyphs, _baseline = original_page
    before = _read("web-real-color-text-after.json")
    lines = _lines(before["ocr_lines"])
    out, warnings = light.refine_light_text(
        page, lines, (792, 612), glyphs, before["source_dpi"] / 72,
        ["unused", "--psm", "3"], run=lambda *_a, **_k: (1, b""),
        settings=sailing_pdf.Settings(), env={}, deadline=time.monotonic() + 5,
        frame_budget=4, pixel_budget=2_000_000,
    )
    assert out is lines and warnings == ("ocr_light_text_failed",)
    assert "\\" in out[0].text
