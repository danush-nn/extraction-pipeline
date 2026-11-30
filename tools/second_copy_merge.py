#!/usr/bin/env python3
"""Write volumes/<volume>/second_copy.json from the per-page results of the second-copy check.

  python3 tools/second_copy_merge.py RESULTS_DIR CONTRACT_DIR

RESULTS_DIR holds one vol-NN-PPPP.json for each page checked (runs/second-copy/out). A page file is never
changed by this: second_copy.json sits beside the pages and says, for an unreadable spot, what another scan
of the same document shows there and which scan and page that is.
"""
from __future__ import annotations

import collections
import glob
import json
import os
import sys

SCANS = {"plaint": "URC_Plaintiff/plaint_full/com.os.145.2026 urc vs isro.pdf"}
FOLDER = {"vol-06": "vol-06-correspondence", "vol-09": "vol-09-correspondence", "vol-10": "vol-10-correspondence"}
WHAT = ("Where a page of this volume has text that cannot be read on its scan, the same document was looked for "
        "in the plaintiff's filing and in the defendant's other volumes. When the same document was found there, "
        "each unreadable spot was read from that second scan. Nothing here changes a page file: a page file says "
        "only what its own scan shows. basis 'same printout' is a second photocopy of the same sheet; 'different "
        "printout' is the same document printed again (other line breaks or no letterhead), which is weaker "
        "evidence; 'ours undecidable' is a value the page file first stated, which its scan cannot settle and "
        "the second scan shows. A reading can still be wrong: both scans are about 150 ppi.")


def main() -> int:
    results, contract = sys.argv[1:3]
    by_volume = collections.defaultdict(list)
    for path in sorted(glob.glob(os.path.join(results, "vol-*.json"))):
        d = json.load(open(path))
        if not d.get("same_document"):
            continue
        copy = d["second_copy"]
        readings = []
        for r in d.get("readings", []):
            basis = "different printout" if r.get("printout") == "different" else "same printout"
            if r.get("source"):
                basis = "ours undecidable"
            entry = {"where": r["where"], "stored": r["stored"], "reading": r["reading"],
                     "context_on_second_copy": r["context_on_second_copy"], "basis": basis}
            if r.get("partial"):
                entry["partial"] = True
            if r.get("second_copy_pdf_page"):
                entry["second_copy_pdf_page"] = r["second_copy_pdf_page"]
            readings.append(entry)
        blank = d.get("blank_on_second_copy") or []
        if not readings and not blank:
            continue
        page = {"page": d["page"],
                "second_copy": {"scan": copy["scan"], "pdf_page": copy["pdf_page"],
                                "court_page_printed_there": copy.get("court_page_printed_there")},
                "readings": readings}
        if blank:
            page["blank_on_second_copy"] = blank
        by_volume[d["volume"]].append(page)
    for volume, pages in sorted(by_volume.items()):
        pages.sort(key=lambda p: p["page"])
        basis = collections.Counter(r["basis"] for p in pages for r in p["readings"])
        scans = dict(SCANS)
        for p in pages:
            name = p["second_copy"]["scan"]
            scans.setdefault(name, f"ISRO_Defendant/volumes/, the defendant's volume {name[4:].lstrip('0')}")
        out = {"volume": volume, "what_this_is": WHAT,
               "scans": {k: v for k, v in scans.items() if any(p["second_copy"]["scan"] == k for p in pages)},
               "summary": {"pages_with_a_reading": len(pages),
                           "readings": sum(len(p["readings"]) for p in pages), "by_basis": dict(basis),
                           "cells_blank_on_second_copy": sum(len(p.get("blank_on_second_copy", [])) for p in pages)},
               "pages": pages}
        target = os.path.join(contract, "volumes", FOLDER[volume], "second_copy.json")
        with open(target, "w") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print(volume, out["summary"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
