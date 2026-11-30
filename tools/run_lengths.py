#!/usr/bin/env python3
"""List pages where two readings of a volume give different lengths for the dash or underscore runs.

  python3 tools/run_lengths.py FIRST_PAGES_DIR SECOND_PAGES_DIR [MIN_PAGE MAX_PAGE]

diff_pages.py strips punctuation before comparing, so a separator line of 78 dashes against one of 79 is
not a difference there. This lists them: for each page the sorted lengths of every run of 4 or more dashes
(and of 3 or more underscores) in the text of each reading, when the two lists differ.
"""
import json
import os
import re
import sys

DASH = re.compile(r"-{4,}")
UNDER = re.compile(r"_{3,}")


def texts(page: dict):
    for b in page.get("blocks", []):
        for k in ("label", "text", "term", "latex"):
            if b.get(k):
                yield b[k]
        for row in b.get("rows", []) or []:
            for c in row:
                if c:
                    yield c
    for k in ("running_header", "running_footer"):
        if page.get(k):
            yield page[k]


def runs(page: dict):
    s = "\n".join(texts(page))
    return sorted(len(m) for m in DASH.findall(s)), sorted(len(m) for m in UNDER.findall(s))


def main() -> int:
    a, b = sys.argv[1], sys.argv[2]
    lo = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    hi = int(sys.argv[4]) if len(sys.argv) > 4 else 10**6
    bad = 0
    for name in sorted(os.listdir(b)):
        if not name.endswith(".json") or not (lo <= int(name[:4]) <= hi):
            continue
        pa = os.path.join(a, name)
        if not os.path.isfile(pa):
            continue
        ra = runs(json.load(open(pa)))
        rb = runs(json.load(open(os.path.join(b, name))))
        if ra != rb:
            bad += 1
            print(f"{name[:4]}: dashes first {ra[0]} blind {rb[0]}; underscores first {ra[1]} blind {rb[1]}")
    print(f"{bad} page(s) with different run lengths", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
