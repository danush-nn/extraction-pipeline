"""Score a run against verified page transcriptions in the same block format (one NNNN.json per page).

Numbers are compared as runs of digits, so "8 03 35 200.00" and "8.0335.200.00" are the same number.
For each page:
  - numbers: the share of the verified numbers that the output also has (each occurrence counts);
  - words: the share of the verified words that the output has;
  - critical tokens (numbers, dates, references, units, currency) as a second, stricter measure.

When the run has values.jsonl, every accepted or decided value is checked: its digits must be in the verified page.
An accepted value that is not there is listed in one of two lists:
  - accepted_not_in_truth: a real difference. Check each one on the scan.
  - accepted_marks_not_in_truth: page stamps, folio numbers and other marks. Verified transcriptions
    often leave these out, so they are counted apart.
"""
from __future__ import annotations

import collections
import json
import os
import re

from .coverage import digit_runs, words
from .pagecheck import text_of
from .questions import NUMBER
from .tokens import critical_tokens

MARK_WHERE = re.compile(r"lone number|Page No|Document No", re.I)
BLOCK_INDEX = re.compile(r"^text block (\d+)")


def ctoks(text: str) -> collections.Counter:
    return collections.Counter(t for line in text.split("\n") if "[illegible]" not in line for t in critical_tokens(line))


def numbers(text: str) -> collections.Counter:
    """Runs of at least 2 digits, without separators; lines with [illegible] are left out."""
    return collections.Counter(r for line in text.split("\n") if "[illegible]" not in line
                               for r in digit_runs(line) if len(r) >= 2)


def _is_mark(value: dict, blocks: list) -> bool:
    if MARK_WHERE.search(value["where"]):
        return True
    m = BLOCK_INDEX.match(value["where"])
    return bool(m) and int(m.group(1)) < len(blocks) and isinstance(blocks[int(m.group(1))], dict) \
        and blocks[int(m.group(1))].get("type") == "mark"


def score(out_dir: str, truth_dir: str) -> dict:
    keys = ("truth_numbers", "numbers_found", "truth_critical", "critical_found", "truth_words", "words_found")
    rows, tot = [], collections.Counter({k: 0 for k in keys})
    truth_numbers, page_blocks = {}, {}
    for f in sorted(os.listdir(os.path.join(out_dir, "pages"))):
        if not (f.endswith(".json") and f[:-5].isdigit()):
            continue
        page = int(f[:-5])
        d = json.load(open(os.path.join(out_dir, "pages", f)))
        t = os.path.join(truth_dir, f"{page:04d}.json")
        if d.get("status") != "read" or not os.path.exists(t):
            continue
        blocks = d.get("blocks") or []
        out_text, truth = text_of(blocks), text_of(json.load(open(t)).get("blocks"))
        no, nt = numbers(out_text), numbers(truth)
        co, ct = ctoks(out_text), ctoks(truth)
        wo, wt = collections.Counter(words(out_text)), collections.Counter(words(truth))
        spans = {re.sub(r"\D", "", m.group()) for m in NUMBER.finditer(truth)}     # as the questions cut numbers
        truth_numbers[page], page_blocks[page] = set(nt) | spans, blocks
        row = {"page": page, "truth_numbers": sum(nt.values()), "numbers_found": sum((no & nt).values()),
               "truth_critical": sum(ct.values()), "critical_found": sum((co & ct).values()),
               "truth_words": sum(wt.values()), "words_found": sum((wo & wt).values()),
               "missing_numbers": sorted((nt - no).elements()), "missing_critical": [list(x) for x in (ct - co)]}
        rows.append(row)
        for k in keys:
            tot[k] += row[k]
    accepted, differences, marks = 0, [], []
    values = os.path.join(out_dir, "values.jsonl")
    if os.path.exists(values):
        for line in open(values):
            v = json.loads(line)
            if v["status"] not in ("accepted", "decided") or v["page"] not in truth_numbers:
                continue
            accepted += 1
            have = truth_numbers[v["page"]]
            final = v.get("value") or v["page_reader"]
            runs = [r for r in digit_runs(final) if len(r) >= 2]
            if all(r in have or (len(r) >= 5 and any(r in t for t in have)) for r in runs):
                continue
            item = {"page": v["page"], "value": final, "status": v["status"], "where": v["where"],
                    "method": (v.get("decision") or {}).get("method")}
            (marks if _is_mark(v, page_blocks[v["page"]]) else differences).append(item)
    tot["values_accepted"], tot["accepted_not_in_truth"], tot["accepted_marks_not_in_truth"] = accepted, len(differences), len(marks)
    pct = lambda a, b: round(100 * a / b, 2) if b else None
    total = dict(tot, pages=len(rows), numbers_found_pct=pct(tot["numbers_found"], tot["truth_numbers"]),
                 critical_found_pct=pct(tot["critical_found"], tot["truth_critical"]),
                 words_found_pct=pct(tot["words_found"], tot["truth_words"]))
    json.dump({"pages": rows, "total": total, "accepted_not_in_truth": differences, "accepted_marks_not_in_truth": marks},
              open(os.path.join(out_dir, "score.json"), "w"), ensure_ascii=False, indent=1)
    return total
