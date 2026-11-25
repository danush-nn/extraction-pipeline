#!/usr/bin/env python3
"""Build a focused test set: chosen pages of a PDF in one smaller PDF, a page map back to the original,
and (optionally) the verified page transcriptions renumbered to match, so `extraction-pipeline score`
can compare the two directly.

  python3 tools/make_test_set.py ORIGINAL.pdf OUT_DIR --groups GROUPS.json [--truth VERIFIED_PAGES_DIR]

GROUPS.json maps a group name (a kind of content) to its pages, either as a list or as {"pages": [...]}:
  {"B_approved_makes": {"pages": [149, 150, 151]}, "T_schedule_f": [405, 407]}

Writes OUT_DIR/test.pdf (pages in original order), OUT_DIR/page_map.csv and page_map.json
(test page -> original page -> group), and OUT_DIR/truth/NNNN.json when --truth is given.
Keep OUT_DIR outside Git when the pages are client documents (data/ is ignored).
"""
import argparse
import csv
import json
import os
import shutil
import subprocess
import tempfile


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("out")
    ap.add_argument("--groups", required=True)
    ap.add_argument("--truth")
    ap.add_argument("--name", default="test.pdf")
    a = ap.parse_args()
    groups = json.load(open(a.groups))
    owner: dict[int, str] = {}
    for name, spec in groups.items():
        for p in (spec["pages"] if isinstance(spec, dict) else spec):
            if p in owner:
                raise SystemExit(f"page {p} is in both {owner[p]} and {name}")
            owner[p] = name
    pages = sorted(owner)
    os.makedirs(a.out, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        parts = []
        for p in pages:
            part = os.path.join(td, f"p{p:05d}.pdf")
            subprocess.run(["pdfseparate", "-f", str(p), "-l", str(p), a.pdf, part], check=True)
            parts.append(part)
        subprocess.run(["pdfunite", *parts, os.path.join(a.out, a.name)], check=True)
    rows = [{"test_page": i, "original_page": p, "group": owner[p]} for i, p in enumerate(pages, start=1)]
    with open(os.path.join(a.out, "page_map.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["test_page", "original_page", "group"])
        w.writeheader()
        w.writerows(rows)
    json.dump(rows, open(os.path.join(a.out, "page_map.json"), "w"), indent=1)
    missing = []
    if a.truth:
        os.makedirs(os.path.join(a.out, "truth"), exist_ok=True)
        for r in rows:
            src = os.path.join(a.truth, f"{r['original_page']:04d}.json")
            if os.path.exists(src):
                shutil.copyfile(src, os.path.join(a.out, "truth", f"{r['test_page']:04d}.json"))
            else:
                missing.append(r["original_page"])
    print(f"{len(pages)} pages in {len(groups)} groups -> {os.path.join(a.out, a.name)}"
          + (f"; verified pages copied: {len(pages) - len(missing)}" if a.truth else "")
          + (f"; no verified page for {missing}" if missing else ""))
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
