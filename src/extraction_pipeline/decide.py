"""Decision step: settle a value whose readings differ. Rules first, then the decision model (Clef).

For each value, the readings are: the page reader (Qwen), the value reader (Clairic), and the digits that
Mistral OCR read at the same place. The step runs when they do not all agree:

  - the value reader gave no answer, and the OCR has the page reader's digits: decided by rule
    (two different readers agree);
  - any other difference: Clef gets an enlarged crop of the value and the readings as options, plus
    "cannot be read". It is asked two times, with the options in the opposite order. If both answers
    choose the same reading with decision_min_probability or more, that reading is the value;
  - if not, the value stays flagged, with its readings.

After all pages are read, a number that is in the document many times with one near variant in one place
goes to the decision model too (the repeated-value check). Every decision is recorded on the value.
"""
from __future__ import annotations

import collections
import concurrent.futures
import os
import re
import string

from . import render
from .cloudflare import QuotaExceeded, WorkersAI, WorkersAIError
from .compare import digits
from .config import Settings
from .coverage import Comparison, OcrLine, below, digit_runs, words
from .models import PageResult, Usage, ValueResult

ROW_LABEL = re.compile(r'row "(.*?)", column')
TEXT_CONTEXT = re.compile(r'^text block \d+: (?:lone number after )?"(.*)"$', re.S)


def main_run(value: str | None) -> str:
    """The longest run of digits in a value: what the OCR and the crop are matched on."""
    runs = digit_runs(value or "")
    return max(runs, key=len) if runs else ""


def replace_digits(value: str, old: str, new: str) -> str:
    """The value with the digits `old` replaced by `new` (the same length); separators stay in place."""
    ds = digits(value)
    i = ds.find(old)
    if i < 0 or len(old) != len(new):
        return value
    out, k = [], 0
    for ch in value:
        if ch.isdigit():
            out.append(new[k - i] if i <= k < i + len(old) else ch)
            k += 1
        else:
            out.append(ch)
    return "".join(out)


def _context_words(v: ValueResult) -> set[str]:
    m = ROW_LABEL.search(v.where) or TEXT_CONTEXT.match(v.where)
    return {w for w in words(m.group(1) if m else "") if len(w) >= 3 and not w.isdigit()}


def reading_in(run: str, ocr_run: str, s: Settings) -> str | None:
    """The OCR's reading of the digits `run` inside one OCR run: the same digits, or, for a run of
    ocr_number_near_min_digits or more, a part of the same length with at most ocr_number_near_digits other
    digits. The OCR often joins numbers ("080 26084155" is one run), so the run is looked for inside."""
    if run == ocr_run or (len(run) >= s.ocr_number_near_min_digits and run in ocr_run):
        return run
    if len(run) < s.ocr_number_near_min_digits:
        return None
    for i in range(len(ocr_run) - len(run) + 1):
        part = ocr_run[i:i + len(run)]
        if sum(a != b for a, b in zip(part, run)) <= s.ocr_number_near_digits:
            return part
    return None


def find_on_page(v: ValueResult, run: str, lines: list[OcrLine], s: Settings, need_context: bool = False):
    """Where the OCR shows this value, and what it reads there: (line, OCR digits) or (None, None).
    Lines that have the same digits come before lines with near digits. When several lines qualify, the
    one whose visual row has most of the words that name the value (row label or sentence) is taken;
    with need_context, a line is taken only when its row has such words."""
    if not run:
        return None, None
    same, near = [], []
    for line in lines:
        if below(line, s.ocr_number_min_confidence):
            continue
        got = [reading_in(run, o, s) for o in digit_runs(line.text)]
        if run in got:
            same.append((line, run))
        elif any(got):
            near.append((line, next(g for g in got if g)))
    ctx = _context_words(v)

    def score(item) -> int:
        line = item[0]
        cy, h = (line.box[1] + line.box[3]) / 2, max(1, line.box[3] - line.box[1])
        row = [l for l in lines if abs((l.box[1] + l.box[3]) / 2 - cy) <= 0.6 * h]
        return len(ctx & {w for l in row for w in words(l.text)})
    for group in (same, near):
        if not group:
            continue
        best = max(group, key=score)
        if score(best) > 0 or (len(group) == 1 and not need_context):
            return best
        return None, None                            # several places and nothing to tell them apart
    return None, None


def _ask(client: WorkersAI, s: Settings, crop: str, candidates: list[str]) -> tuple[list[float], int]:
    keys = string.ascii_lowercase[:len(candidates)]
    criteria = {k: s.decision_option.format(value=c) for k, c in zip(keys, candidates)}
    criteria["unreadable"] = s.decision_unreadable
    reply = client.run_decision(s.decision_model, s.decision_model_name, s.decision_state,
                                {"reading": {"type": "choice", "instructions": s.decision_question, "criteria": criteria}}, crop)
    p = reply.result["answers"]["reading"]["probabilities"]
    return [float(p[k]) for k in keys], int(reply.usage.get("input_tokens") or 0)


def ask_model(client: WorkersAI, s: Settings, crop: str, candidates: list[str]) -> tuple[int | None, list[list[float]], int]:
    """Ask the decision model two times, with the options in opposite orders. Returns the index of the chosen
    candidate (None when not decided), the probabilities of both answers, and the input tokens."""
    first, t1 = _ask(client, s, crop, candidates)
    back, t2 = _ask(client, s, crop, candidates[::-1])
    second = back[::-1]
    best = max(range(len(candidates)), key=lambda i: first[i])
    agreed = best == max(range(len(candidates)), key=lambda i: second[i])
    decided = agreed and min(first[best], second[best]) >= s.decision_min_probability
    return (best if decided else None), [first, second], t1 + t2


def _crop(png: str, box, work_dir: str, name: str, s: Settings) -> str:
    """The place of a value, cut from the page image with a margin and enlarged for the decision model."""
    x0, y0, x1, y1 = box
    m = s.decision_crop_margin_px
    W, H = render.image_size(png)
    area = (max(0, x0 - m), max(0, y0 - m), min(W, x1 + m) - max(0, x0 - m), min(H, y1 + m) - max(0, y0 - m))
    crop = render.crop_png(png, area, os.path.join(work_dir, name + ".png"))
    return render.scale_png(crop, s.decision_crop_scale, crop)


def decide_page(client: WorkersAI, s: Settings, page: int, png: str, work_dir: str, lines: list[OcrLine] | None,
                comparison: Comparison | None, r: PageResult) -> None:
    if not lines or comparison is None:
        return                                       # no OCR: no third reading and no place for a crop
    jobs = []
    for v in r.values:
        run = main_run(v.page_reader)
        if v.status == "illegible" or not run:
            continue
        line, v.ocr = find_on_page(v, run, lines, s)
        v.box = list(line.box) if line else None
        other = v.value_reader if v.status == "different" else None
        if v.status == "no_answer" and v.ocr == run:
            v.status = "decided"
            v.decision = {"method": "Mistral OCR reads the same digits as the page reader", "candidates": [v.page_reader]}
            continue
        candidates = [v.page_reader] + ([other] if other else [])
        if v.ocr and v.ocr != run:
            variant = replace_digits(v.page_reader, run, v.ocr)
            if digits(variant) not in {digits(c) for c in candidates}:
                candidates.append(variant)
        if len(candidates) < 2:
            continue                                 # the readings agree, or there is nothing to compare with
        if line is None and other:                   # the page reader's digits are not on the page for the OCR:
            line, _ = find_on_page(v, main_run(other), lines, s, need_context=True)   # the other reading, in the row that names the value
        if line is None:
            if v.status != "accepted":
                v.decision = {"method": "not decided: Mistral OCR did not find the value on the page", "candidates": candidates}
            continue
        jobs.append((v, candidates, line))

    def settle(job):
        v, candidates, line = job
        try:
            return job, ask_model(client, s, _crop(png, line.box, work_dir, f"p{page:05d}_d_{v.id}", s), candidates)
        except QuotaExceeded:
            raise
        except (WorkersAIError, KeyError, TypeError, ValueError) as e:
            return job, e

    if not jobs:
        return
    with concurrent.futures.ThreadPoolExecutor(min(len(jobs), s.decision_parallel)) as ex:
        results = list(ex.map(settle, jobs))
    for (v, candidates, line), outcome in results:
        if isinstance(outcome, Exception):
            v.decision = {"method": f"not decided: decision model failed ({type(outcome).__name__})", "candidates": candidates}
            if v.status == "accepted":
                v.status = "different"
            continue
        chosen, probabilities, tokens = outcome
        r.usage.add(Usage(decision_in=tokens))
        v.decision = {"method": "decision model " + s.decision_model, "candidates": candidates,
                      "probabilities": [[round(p, 3) for p in row] for row in probabilities],
                      "chosen": None if chosen is None else candidates[chosen]}
        if chosen is None:
            if v.status == "accepted":
                v.status = "different"               # the OCR reads other digits and the model could not confirm
        else:
            v.value = candidates[chosen]
            v.status = "accepted" if v.status == "accepted" and chosen == 0 else "decided"


def repeated_values(client: WorkersAI, s: Settings, results: list[PageResult], images: dict[int, str], work_dir: str) -> int:
    """The repeated-value check, over the whole document. A long number that is in repeated_value_min_count
    places or more, and a near variant of it (the same length, at most ocr_number_near_digits other digits)
    that is in one place only: the variant is possibly a misread. A rule alone must not change it, because
    dates and numbers in a series are near each other by nature. The decision model looks at the crop of the
    variant: it confirms the value, or chooses the common reading, or the value is flagged.
    Returns the number of values that were checked."""
    count: collections.Counter = collections.Counter()
    for r in results:
        for v in r.values:
            if v.final:
                for run in set(digit_runs(v.value)):
                    if len(run) >= s.repeated_value_min_digits:
                        count[run] += 1
    common = [run for run, n in count.items() if n >= s.repeated_value_min_count]
    checked = 0
    for r in results:
        for v in r.values:
            if not v.final:
                continue
            for run in set(digit_runs(v.value)):
                if len(run) < s.repeated_value_min_digits or count[run] != 1:
                    continue
                near = [c for c in common if len(c) == len(run) and 0 < sum(a != b for a, b in zip(c, run)) <= s.ocr_number_near_digits]
                if len(near) != 1:
                    continue
                checked += 1
                candidates = [v.value, replace_digits(v.value, run, near[0])]
                why = f"{near[0]} is in {count[near[0]]} places of the document, {run} in one"
                if not v.box or r.page not in images:
                    v.status, v.decision = "different", {"method": f"not decided: {why}; Mistral OCR did not find the value on the page",
                                                         "candidates": candidates}
                    break
                try:
                    chosen, probabilities, tokens = ask_model(client, s, _crop(images[r.page], v.box, work_dir, f"p{r.page:05d}_r_{v.id}", s), candidates)
                except QuotaExceeded:
                    raise
                except (WorkersAIError, KeyError, TypeError, ValueError) as e:
                    v.status, v.decision = "different", {"method": f"not decided: {why}; decision model failed ({type(e).__name__})",
                                                         "candidates": candidates}
                    break
                r.usage.add(Usage(decision_in=tokens))
                v.decision = {"method": f"repeated value ({why}); decision model {s.decision_model}", "candidates": candidates,
                              "probabilities": [[round(p, 3) for p in row] for row in probabilities],
                              "chosen": None if chosen is None else candidates[chosen]}
                if chosen is None:
                    v.status = "different"
                elif chosen == 1:
                    v.value, v.status = candidates[1], "decided"
                break
    return checked
