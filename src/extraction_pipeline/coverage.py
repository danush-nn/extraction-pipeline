"""Coverage check: no lost text.

PaddleOCR (PP-OCRv5) first finds the page angle, so that a turned page is made upright before any reader
sees it. It then lists every text line on the upright page with its box. Each OCR word or number that is
not in the page reader's text is "missing": the area around it goes back to the page reader, and if it is
still not there, it is flagged. An OCR number that is one or two digits away from a number in the page
text is "differing": one more reading of that value, with its place on the page. PaddleOCR is an optional dependency (pip install '.[ocr]'); without it
this stage reports that it did not run, and the output says so.
"""
from __future__ import annotations

import collections
import concurrent.futures
import difflib
import logging
import multiprocessing
import os
import re
import threading
import unicodedata
import warnings
from dataclasses import dataclass

from .config import Settings
from .tokens import POLARITY

# single words that change legal meaning: always reported when missing, even alone in a line
MEANING_WORDS = {p for p in POLARITY if " " not in p}

WORD = re.compile(r"[0-9a-zऀ-ॿಀ-೿]+")
NUMBER_RUN = re.compile(r"\d[\d,. /-]*\d|\d")   # a date such as 06-11-2015 is one run


class CoverageUnavailable(RuntimeError):
    pass


@dataclass
class OcrLine:
    text: str
    score: float
    box: tuple[int, int, int, int]      # x0, y0, x1, y1 in pixels of the image that was read


def words(text: str) -> list[str]:
    return WORD.findall(unicodedata.normalize("NFKC", text or "").lower())


def digit_runs(text: str) -> list[str]:
    """Numbers with their separators removed: "29,66,34,374" and "29.663437" both give one run of digits,
    and "06-11-2015" gives "06112015"."""
    return [re.sub(r"\D", "", m) for m in NUMBER_RUN.findall(text or "")]


@dataclass
class Comparison:
    """What the OCR has that the page text does not."""
    missing: list[tuple[str, OcrLine]]            # words and numbers with no match: possibly lost text
    differing: list[tuple[str, str, OcrLine]]     # (OCR number, page-text number, line): the same value read two ways


def _near(a: str, b: str, most: int) -> bool:
    return len(a) == len(b) and 0 < sum(x != y for x, y in zip(a, b)) <= most


def compare_with_page_text(lines: list[OcrLine], page_text: str, s: Settings) -> Comparison:
    """Compare the OCR lines with the page reader's text. Built to find real loss, not OCR noise
    (thresholds in Settings, ocr_*):

    - numbers are compared as runs of digits, so separators do not matter ("29.663437", "29,66,34,37");
    - each occurrence of a number of ocr_number_min_digits or more is counted: when the OCR sees "137" five
      times and the page text has it four times, one is missing;
    - a number that is inside a longer run of the page text, or has a run of the page text inside it, is
      present (the readers group digits differently);
    - an OCR number that is the same length as an unused page-text number and differs in at most
      ocr_number_near_digits digits is the same value read two ways: it is "differing", not missing. It
      gives the place of that value on the page and one more reading of it;
    - a word of letters counts as present when the page text has it, has a similar word (OCR misspells
      "with" as "wlth"), or, when long enough, has it inside the joined text (OCR merges words);
      short words such as "not" never match inside a longer word;
    - letter words are missing only when enough of their line is missing: a dropped line loses most
      of its words, a misread word is one alone;
    - words that change legal meaning ("not", "except", "shall", ...) are always missing when not found.
    """
    have = collections.Counter(words(page_text))
    vocab = [w for w in have if not any(ch.isdigit() for ch in w)]
    joined = "".join(words(page_text))
    runs = collections.Counter(digit_runs(page_text))
    long_runs = [r for r in runs if len(r) >= s.ocr_number_in_run_min]
    missing: list[tuple[str, OcrLine]] = []
    differing: list[tuple[str, str, OcrLine]] = []

    # numbers, pass 1: exact occurrences use up the page text's occurrences
    left = []
    for line in lines:
        if line.score < s.ocr_number_min_confidence:
            continue
        for run in digit_runs(line.text):
            if len(run) < s.ocr_number_min_digits:
                continue
            if runs[run] > 0:
                runs[run] -= 1
            else:
                left.append((run, line))
    # numbers, pass 2: other grouping, then a near number, else missing
    for run, line in left:
        if len(run) >= s.ocr_number_in_run_min and any(run in r or r in run for r in long_runs):
            continue
        near = next((r for r in runs if runs[r] > 0 and len(run) >= s.ocr_number_near_min_digits
                     and _near(run, r, s.ocr_number_near_digits)), None)
        if near:
            runs[near] -= 1
            differing.append((run, near, line))
        else:
            missing.append((run, line))

    for line in lines:
        if line.score < s.ocr_min_confidence:
            continue
        ws = [w for w in words(line.text) if len(w) >= s.ocr_min_word_length and not any(ch.isdigit() for ch in w)]
        letter_missing, always = [], []
        for w in ws:
            if have[w] > 0:
                have[w] -= 1
            elif w in MEANING_WORDS:
                always.append(w)
            elif not ((len(w) >= s.ocr_merged_word_min and w in joined)
                      or difflib.get_close_matches(w, vocab, n=1, cutoff=s.ocr_similar_word)):
                letter_missing.append(w)
        missing += [(w, line) for w in always]
        if letter_missing and len(letter_missing) >= max(2, s.ocr_line_share * len(ws)):
            missing += [(w, line) for w in letter_missing]
    return Comparison(missing, differing)


def checked_words(lines: list[OcrLine], s: Settings) -> int:
    """How many OCR words and numbers the comparison looks at."""
    n = 0
    for line in lines:
        if line.score >= s.ocr_number_min_confidence:
            n += sum(1 for run in digit_runs(line.text) if len(run) >= s.ocr_number_min_digits)
        if line.score >= s.ocr_min_confidence:
            n += sum(1 for w in words(line.text) if len(w) >= s.ocr_min_word_length and not any(ch.isdigit() for ch in w))
    return n


def regions(missing: list[tuple[str, OcrLine]], margin: int, size: tuple[int, int], most: int) -> list[tuple[tuple[int, int, int, int], list[str]]]:
    """Crops (x, y, w, h) to read again: one for each OCR line with missing items, merged when lines overlap.
    When a page has more than `most`, neighbours are merged into `most` strips, so a page costs a fixed
    number of extra reads at most."""
    W, H = size
    by_line: dict[tuple, list[str]] = collections.defaultdict(list)
    for w, line in missing:
        by_line[line.box].append(w)
    boxes: list[tuple[list[int], list[str]]] = []
    for (x0, y0, x1, y1), ws in sorted(by_line.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        b = [max(0, x0 - margin), max(0, y0 - margin), min(W, x1 + margin), min(H, y1 + margin)]
        if boxes and b[1] <= boxes[-1][0][3] and b[0] <= boxes[-1][0][2] and b[2] >= boxes[-1][0][0]:
            pb, pw = boxes[-1]
            boxes[-1] = ([min(pb[0], b[0]), min(pb[1], b[1]), max(pb[2], b[2]), max(pb[3], b[3])], pw + ws)
        else:
            boxes.append((b, list(ws)))
    if len(boxes) > most:
        size_of_group = -(-len(boxes) // most)
        merged = []
        for i in range(0, len(boxes), size_of_group):
            group = boxes[i:i + size_of_group]
            merged.append(([min(g[0][0] for g in group), min(g[0][1] for g in group),
                            max(g[0][2] for g in group), max(g[0][3] for g in group)], [w for g in group for w in g[1]]))
        boxes = merged
    return [((b[0], b[1], b[2] - b[0], b[3] - b[1]), ws) for b, ws in boxes]


class PaddleLines:
    """PP-OCRv5 page-angle model, text detection and recognition, loaded once and reused for every page."""

    def __init__(self, settings: Settings):
        os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
        warnings.filterwarnings("ignore", message="No ccache found")
        try:
            from paddleocr import DocImgOrientationClassification, PaddleOCR  # noqa: optional dependency
            logging.getLogger("paddlex").setLevel(logging.WARNING)
        except ImportError as e:
            raise CoverageUnavailable("paddleocr is not installed: pip install '.[ocr]' (see docs/setup.md)") from e
        self.orientation = DocImgOrientationClassification(model_name=settings.ocr_page_orientation_model,
                                                           device=settings.ocr_device, enable_mkldnn=False)
        self.ocr = PaddleOCR(use_doc_orientation_classify=False, use_doc_unwarping=False,
                             use_textline_orientation=settings.ocr_line_orientation, device=settings.ocr_device,
                             enable_mkldnn=False,
                             textline_orientation_model_name=settings.ocr_line_orientation_model,
                             text_detection_model_name=settings.ocr_detection_model,
                             text_recognition_model_name=settings.ocr_recognition_model,
                             text_det_limit_side_len=settings.ocr_det_max_side,
                             text_det_limit_type=settings.ocr_det_limit_type)

    def angle(self, png_path: str) -> int:
        """0, 90, 180 or 270: turn the image counter-clockwise by this angle to make the page upright."""
        res = self.orientation.predict(png_path)[0]
        j = res.json["res"] if hasattr(res, "json") else dict(res)
        return int(j["label_names"][0])

    def lines(self, png_path: str) -> list[OcrLine]:
        """Text lines with boxes in the pixels of this image."""
        res = self.ocr.predict(png_path)[0]
        j = res.json["res"] if hasattr(res, "json") else dict(res)
        return [OcrLine(str(text), float(score), tuple(int(v) for v in box))
                for text, score, box in zip(j.get("rec_texts", []), j.get("rec_scores", []), j.get("rec_boxes", []))]


# ---------------------------------------------------------------- OCR in several processes
_worker: PaddleLines | None = None


def _start_worker(settings: Settings) -> None:
    global _worker
    _worker = PaddleLines(settings)


def _worker_lines(png_path: str) -> list[OcrLine]:
    return _worker.lines(png_path)


class OcrPool:
    """PaddleOCR in ocr_processes processes, so that the OCR of several pages runs at the same time.
    Each process loads the models one time."""

    def __init__(self, settings: Settings):
        try:
            import paddleocr  # noqa: F401  optional dependency; checked here so that a missing package is reported at once
        except ImportError as e:
            raise CoverageUnavailable("paddleocr is not installed: pip install '.[ocr]' (see docs/setup.md)") from e
        os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
        warnings.filterwarnings("ignore", message="No ccache found")
        logging.getLogger("paddlex").setLevel(logging.WARNING)
        # the page-angle model is small and takes 0.1 s: it runs here, so it never waits behind a page of OCR
        self.orientation = paddleocr.DocImgOrientationClassification(model_name=settings.ocr_page_orientation_model,
                                                                     device=settings.ocr_device, enable_mkldnn=False)
        self.orientation_lock = threading.Lock()
        self.pool = concurrent.futures.ProcessPoolExecutor(max_workers=settings.ocr_processes,
                                                           mp_context=multiprocessing.get_context("spawn"),
                                                           initializer=_start_worker, initargs=(settings,))

    def angle(self, png_path: str) -> int:
        """0, 90, 180 or 270: turn the image counter-clockwise by this angle to make the page upright."""
        with self.orientation_lock:
            res = self.orientation.predict(png_path)[0]
        j = res.json["res"] if hasattr(res, "json") else dict(res)
        return int(j["label_names"][0])

    def submit_lines(self, png_path: str) -> concurrent.futures.Future:
        return self.pool.submit(_worker_lines, png_path)

    def close(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)
