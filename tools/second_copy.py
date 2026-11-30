#!/usr/bin/env python3
"""Find a second scanned copy of each page that has unreadable text.

  python3 tools/second_copy.py CONTRACT_DIR SOURCE_DIR OUT.json

CONTRACT_DIR is data/isro-aitf/contract of ferrock-extended-backend. SOURCE_DIR is the folder
"ISRO AITF - Project Documents/COMOS_145-2026". Every page of volumes 6, 9 and 10 whose page file holds
"[illegible]" is compared, by its rarer words, with the OCR text of every page of the plaintiff's filing
(URC_Plaintiff/plaint_full) and of every defendant volume (ISRO_Defendant/volumes). A candidate is a page
of another scan that holds most of the same words. The match is only a lead: a person or an agent must
look at both images before anything is taken from the second copy.
"""
from __future__ import annotations

import collections
import glob
import json
import math
import os
import re
import sys

WORD = re.compile(r"[A-Za-z0-9ऀ-ॿ]{4,}")
MARK = re.compile(r"=====\s*(?:\[(.+?)\]\s*)?PDF page (\d+)\s*=====")
MIN_WORDS, MIN_SCORE = 25, 0.55


def words(text: str) -> set[str]:
    return {w.lower() for w in WORD.findall(text)}


def ocr_pages(path: str, label: str) -> dict[tuple[str, int], set[str]]:
    out, page, buf = {}, None, []
    for line in open(path, errors="replace"):
        m = MARK.search(line)
        if m:
            if page is not None:
                out[(label, page)] = words(" ".join(buf))
            page, buf = int(m.group(2)), []
        else:
            buf.append(line)
    if page is not None:
        out[(label, page)] = words(" ".join(buf))
    return out


def main() -> int:
    contract, source, target = sys.argv[1:4]
    pool: dict[tuple[str, int], set[str]] = {}
    for path in glob.glob(os.path.join(source, "URC_Plaintiff/plaint_full/*.txt")):
        pool.update(ocr_pages(path, "plaint"))
    for path in sorted(glob.glob(os.path.join(source, "ISRO_Defendant/volumes/*.txt"))):
        name = os.path.basename(path)
        pool.update(ocr_pages(path, re.match(r"Vol_?(\d+(?:\.\d)?)", name).group(0) if re.match(r"Vol_?\d", name) else name))
    df = collections.Counter(w for ws in pool.values() for w in ws)
    index = collections.defaultdict(list)
    for key, ws in pool.items():
        for w in ws:
            if df[w] <= 300:
                index[w].append(key)
    n = len(pool)
    idf = lambda w: math.log(n / (1 + df[w]))  # noqa: E731
    result = []
    for vol_dir, own in (("vol-06-correspondence", "Vol_06"), ("vol-09-correspondence", "Vol_09"),
                         ("vol-10-correspondence", "Vol_10")):
        for path in sorted(glob.glob(os.path.join(contract, "volumes", vol_dir, "pages", "*.json"))):
            raw = open(path).read()
            marks = raw.count("[illegible]")
            if not marks:
                continue
            page = int(os.path.basename(path)[:4])
            mine = words(open(path[:-5] + ".txt").read()) - {"illegible"}
            entry = {"volume": vol_dir[:6], "page": page, "illegible": marks, "words": len(mine), "candidates": []}
            if len(mine) >= MIN_WORDS:
                total = sum(idf(w) for w in mine if w in df) or 1.0
                hits = collections.Counter()
                for w in mine:
                    for key in index.get(w, ()):
                        hits[key] += idf(w)
                for key, score in hits.most_common(8):
                    if key == (own, page):
                        continue
                    if score / total >= MIN_SCORE:
                        entry["candidates"].append({"scan": key[0], "pdf_page": key[1], "score": round(score / total, 3)})
            result.append(entry)
    json.dump(result, open(target, "w"), indent=1)
    with_copy = [e for e in result if e["candidates"]]
    print(f"{len(result)} page(s) with unreadable text; {len(with_copy)} have a candidate second copy; "
          f"{sum(e['illegible'] for e in result)} mark(s) in all, {sum(e['illegible'] for e in with_copy)} on pages with a candidate")
    print(collections.Counter(e["candidates"][0]["scan"] for e in with_copy))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
