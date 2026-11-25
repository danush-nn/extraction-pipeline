"""Score a run against verified page transcriptions in the same block format (one NNNN.json per page).

For each page: the share of the verified critical tokens (numbers, dates, amounts, references) that
the output also has, the share of verified words it has, and the critical tokens the output has that
the verified text does not. Stamps and page marks are left out of the last count, because verified
transcriptions often leave them out.
"""
from __future__ import annotations

import collections
import json
import os

from .coverage import words
from .pagecheck import text_of
from .tokens import critical_tokens


def ctoks(text: str) -> collections.Counter:
    return collections.Counter(t for line in text.split("\n") if "[illegible]" not in line for t in critical_tokens(line))


def score(out_dir: str, truth_dir: str) -> dict:
    rows, tot = [], collections.Counter()
    for f in sorted(os.listdir(os.path.join(out_dir, "pages"))):
        if not (f.endswith(".json") and f[:-5].isdigit()):
            continue
        page = int(f[:-5])
        d = json.load(open(os.path.join(out_dir, "pages", f)))
        t = os.path.join(truth_dir, f"{page:04d}.json")
        if d.get("status") != "read" or not os.path.exists(t):
            continue
        blocks = d.get("blocks") or []
        body = [b for b in blocks if isinstance(b, dict) and b.get("type") != "mark"]
        truth = text_of(json.load(open(t)).get("blocks"))
        co, cb, ct = ctoks(text_of(blocks)), ctoks(text_of(body)), ctoks(truth)
        wo, wt = collections.Counter(words(text_of(blocks))), collections.Counter(words(truth))
        row = {"page": page, "truth_critical": sum(ct.values()), "critical_found": sum((co & ct).values()),
               "critical_not_in_truth": sum((cb - ct).values()), "truth_words": sum(wt.values()),
               "words_found": sum((wo & wt).values()),
               "missing_critical": [list(x) for x in (ct - co)], "extra_critical": [list(x) for x in (cb - ct)]}
        rows.append(row)
        for k in ("truth_critical", "critical_found", "critical_not_in_truth", "truth_words", "words_found"):
            tot[k] += row[k]
    pct = lambda a, b: round(100 * a / b, 2) if b else None
    total = dict(tot, pages=len(rows), critical_found_pct=pct(tot["critical_found"], tot["truth_critical"]),
                 words_found_pct=pct(tot["words_found"], tot["truth_words"]))
    json.dump({"pages": rows, "total": total}, open(os.path.join(out_dir, "score.json"), "w"), ensure_ascii=False, indent=1)
    return total
