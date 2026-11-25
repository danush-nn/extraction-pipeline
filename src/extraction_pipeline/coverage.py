"""Coverage check: no lost text.

PaddleOCR (PP-OCRv5) lists every text line on the page with its box. Each OCR word that is not in
the page reader's text is "missing". The area around it goes back to the page reader; if the word is
still not there, it is flagged. PaddleOCR is an optional dependency (pip install '.[ocr]'); without
it this stage reports that it did not run, and the output says so.
"""
from __future__ import annotations

import collections
import difflib
import logging
import os
import re
import unicodedata
import warnings
from dataclasses import dataclass

from .config import Settings
from .tokens import POLARITY

# single words that change legal meaning: always reported when missing, even alone in a line
MEANING_WORDS = {p for p in POLARITY if " " not in p}

WORD = re.compile(r"[0-9a-zऀ-ॿಀ-೿]+")


class CoverageUnavailable(RuntimeError):
    pass


@dataclass
class OcrLine:
    text: str
    score: float
    box: tuple[int, int, int, int]      # x0, y0, x1, y1 in page pixels


def words(text: str) -> list[str]:
    return WORD.findall(unicodedata.normalize("NFKC", text or "").lower())


def _joined(text: str) -> str:
    return "".join(words(text))


def _digit_runs(text: str) -> list[str]:
    """Numbers with their separators removed: "29,66,34,374" and "29.663437" both give one run of digits."""
    return [re.sub(r"\D", "", m) for m in re.findall(r"\d[\d,. ]*\d|\d", text or "")]


def missing_words(lines: list[OcrLine], page_text: str, s: Settings) -> list[tuple[str, OcrLine]]:
    """OCR words that the page reader's text does not contain, with their line. Built to find real loss,
    not OCR spelling noise (thresholds in Settings, ocr_*):

    - a number must be in the page text, or inside one of its digit runs when it is long enough
      (separators differ: "29.663437" against "29,66,34,37");
    - a word with digits and letters ("30hrs", "75mm") counts by its numbers only;
    - a word of letters counts as present when the page text has it, has a similar word (OCR misspells
      "with" as "wlth"), or, when long enough, has it inside the joined text (OCR merges words);
      short words such as "not" never match inside a longer word;
    - letter words are reported only when enough of their line is missing: a dropped line loses most
      of its words, a misread word is one alone;
    - words that change legal meaning ("not", "except", "shall", ...) are always reported when missing.
    """
    have = collections.Counter(words(page_text))
    vocab = [w for w in have if not any(ch.isdigit() for ch in w)]
    numbers = collections.Counter(n for w in have for n in re.findall(r"\d+", w) for _ in range(have[w]))
    runs = _digit_runs(page_text)
    joined = _joined(page_text)

    def number_present(n: str) -> bool:
        return numbers[n] > 0 or (len(n) >= s.ocr_number_in_run_min and any(n in r for r in runs))

    out = []
    for line in lines:
        if line.score < s.ocr_min_confidence:
            continue
        ws = [w for w in words(line.text) if len(w) >= s.ocr_min_word_length]
        letter_missing, always = [], []
        for w in ws:
            if have[w] > 0:
                have[w] -= 1
                continue
            if any(ch.isdigit() for ch in w):
                if not all(number_present(n) for n in re.findall(r"\d+", w)):
                    always.append(w)
            elif w in MEANING_WORDS:
                always.append(w)
            elif not ((len(w) >= s.ocr_merged_word_min and w in joined)
                      or difflib.get_close_matches(w, vocab, n=1, cutoff=s.ocr_similar_word)):
                letter_missing.append(w)
        out += [(w, line) for w in always]
        if letter_missing and len(letter_missing) >= max(2, s.ocr_line_share * len(ws)):
            out += [(w, line) for w in letter_missing]
    return out


def checked_words(lines: list[OcrLine], s: Settings) -> int:
    """How many OCR words the comparison looks at: confident lines, words of at least ocr_min_word_length."""
    return sum(len([w for w in words(l.text) if len(w) >= s.ocr_min_word_length])
               for l in lines if l.score >= s.ocr_min_confidence)


def regions(missing: list[tuple[str, OcrLine]], margin: int, size: tuple[int, int]) -> list[tuple[tuple[int, int, int, int], list[str]]]:
    """One crop (x, y, w, h) for each OCR line with missing words, merged when lines overlap."""
    W, H = size
    by_line: dict[tuple, list[str]] = collections.defaultdict(list)
    for w, line in missing:
        by_line[line.box].append(w)
    boxes = []
    for (x0, y0, x1, y1), ws in sorted(by_line.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        b = [max(0, x0 - margin), max(0, y0 - margin), min(W, x1 + margin), min(H, y1 + margin)]
        if boxes and b[1] <= boxes[-1][0][3] and b[0] <= boxes[-1][0][2] and b[2] >= boxes[-1][0][0]:
            pb, pw = boxes[-1]
            boxes[-1] = ([min(pb[0], b[0]), min(pb[1], b[1]), max(pb[2], b[2]), max(pb[3], b[3])], pw + ws)
        else:
            boxes.append((b, list(ws)))
    return [((b[0], b[1], b[2] - b[0], b[3] - b[1]), ws) for b, ws in boxes]


def unrotate(box: tuple[int, int, int, int], angle: int | None, size: tuple[int, int]) -> tuple[int, int, int, int]:
    """Map a box from the image that PaddleOCR turned upright back to the original page (size = original W, H).
    270 was checked on a turned page (the "Page No" label lands at the top of the original page);
    90 and 180 follow by symmetry."""
    x0, y0, x1, y1 = box
    W, H = size
    if angle == 270:
        return (y0, H - x1, y1, H - x0)
    if angle == 90:
        return (W - y1, x0, W - y0, x1)
    if angle == 180:
        return (W - x1, H - y1, W - x0, H - y0)
    return box


class PaddleLines:
    """PP-OCRv5 detection and recognition, loaded once and reused for every page."""

    def __init__(self, settings: Settings):
        os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
        warnings.filterwarnings("ignore", message="No ccache found")
        try:
            from paddleocr import PaddleOCR  # noqa: import inside: optional dependency
            logging.getLogger("paddlex").setLevel(logging.WARNING)
        except ImportError as e:
            raise CoverageUnavailable("paddleocr is not installed: pip install '.[ocr]' (see docs/setup.md)") from e
        self.ocr = PaddleOCR(use_doc_orientation_classify=settings.ocr_page_orientation, use_doc_unwarping=False,
                             use_textline_orientation=settings.ocr_line_orientation, device=settings.ocr_device,
                             enable_mkldnn=False,
                             doc_orientation_classify_model_name=settings.ocr_page_orientation_model,
                             textline_orientation_model_name=settings.ocr_line_orientation_model,
                             text_detection_model_name=settings.ocr_detection_model,
                             text_recognition_model_name=settings.ocr_recognition_model,
                             text_det_limit_side_len=settings.ocr_det_max_side,
                             text_det_limit_type=settings.ocr_det_limit_type)

    def lines(self, png_path: str, size: tuple[int, int]) -> tuple[list[OcrLine], int | None]:
        """Text lines with boxes on the original page (size = page W, H in pixels), and the page angle found."""
        res = self.ocr.predict(png_path)[0]
        j = res.json["res"] if hasattr(res, "json") else dict(res)
        angle = (j.get("doc_preprocessor_res") or {}).get("angle")
        out = []
        for text, score, box in zip(j.get("rec_texts", []), j.get("rec_scores", []), j.get("rec_boxes", [])):
            b = unrotate(tuple(int(v) for v in box), angle, size)
            out.append(OcrLine(str(text), float(score), b))
        return out, angle
