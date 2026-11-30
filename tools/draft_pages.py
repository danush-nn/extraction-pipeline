#!/usr/bin/env python3
"""Turn a finished run into draft page files in the ISRO page format, with a worklist for each page.

  python3 tools/draft_pages.py RUN_DIR OUT_DIR --parts 6:770 [--mistral MISTRAL_DIR] [--map page_map.csv]

The page format is `page.schema.json` of ferrock-extended-backend (data/isro-aitf/contract). A run's blocks
are coarser than that format: it has no list items, page numbers, running headers, stamps or signatures.
So what this writes is a DRAFT. A person or an agent then checks every page against its image, corrects
the text and gives it the full structure.

  OUT_DIR/pages/NNNN.json   the draft, valid for the page format (never overwritten when it exists)
  OUT_DIR/work/NNNN.md      what to look at on that page: every value the two readers disagreed on, every
                            word the coverage check could not find, and the Mistral OCR text of the page

--parts gives the source PDFs of the volume in order, as name:pages (Volume 3: 3.0:172,3.1:198,...).
--map is for a test set: a CSV with test_page and original_page; files are then numbered by original page.
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os

KINDS = {"heading": "heading", "text": "paragraph", "recovered": "paragraph", "mark": "stamp"}


def source_of(page: int, parts: list[tuple[str, int]]) -> dict:
    start = 0
    for name, count in parts:
        if page <= start + count:
            return {"volume": name, "volume_page": page - start}
        start += count
    raise SystemExit(f"page {page} is beyond the pages given in --parts")


def draft(run_page: dict, page: int, parts: list[tuple[str, int]]) -> dict:
    blocks = []
    for b in run_page.get("blocks", []):
        if b["type"] == "table":
            rows = [[str(c) if c is not None else None for c in row] for row in b.get("rows", []) if row]
            if rows:
                blocks.append({"type": "table", "header_rows": 0, "rows": rows})
        elif (b.get("text") or "").strip():
            block = {"type": KINDS.get(b["type"], "paragraph"), "text": b["text"].replace("\t", " ").strip()}
            if block["type"] == "heading":
                block["level"] = 2
            blocks.append(block)
    types = {b["type"] for b in blocks}
    kind = "blank" if not blocks else "table" if types == {"table"} else "mixed" if "table" in types else "text"
    return {"pdf_page": page, "source": source_of(page, parts),
            "page_numbers": {"court": None, "document": None, "handwritten": None},
            "running_header": None, "running_footer": None, "kind": kind,
            "languages": ["en"] if blocks else [], "continues_from_previous": False, "continues_to_next": False,
            "blocks": blocks, "unreadable": []}


def worklist(page: int, run_page: dict, flags: list[dict], ocr: dict, mistral: str | None) -> str:
    out = [f"# Worklist, PDF page {page}", "",
           f"Pipeline status of this page: {run_page.get('status')}. Angle found: {ocr.get('angle', 'not known')} "
           "(degrees to turn the image counter-clockwise to make it upright).", ""]
    notes = run_page.get("notes") or []
    if notes:
        out += ["## Notes of the page reader", *[f"- {n}" for n in notes], ""]
    values = [f for f in flags if f.get("type") == "value"]
    out += [f"## Values the two readers did not agree on ({len(values)})"]
    for f in values:
        out.append(f"- {f.get('where')}: page reader `{f.get('page_reader')}`, value reader `{f.get('value_reader')}`, "
                   f"OCR `{f.get('ocr')}`, status {f.get('status')}")
    findings = [f for f in flags if f.get("type") == "finding"]
    out += ["", f"## Findings of the checks ({len(findings)})"]
    out += [f"- {f.get('kind')}: {f.get('detail')} ({f.get('span')})" for f in findings]
    still = ocr.get("still_missing") or []
    differing = ocr.get("differing") or []
    out += ["", f"## Coverage: OCR words not found in the draft ({len(still)})", ", ".join(map(str, still)) or "none",
            "", f"## Coverage: numbers read two ways ({len(differing)})"]
    out += [f"- OCR `{d['ocr']}` against draft `{d['page_text']}` in the line: {d['line']}" for d in differing]
    out += ["", "## Mistral OCR text of the page (a second, independent reading; it also makes mistakes)", "",
            mistral if mistral is not None else "not available", ""]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("out")
    ap.add_argument("--parts", required=True)
    ap.add_argument("--mistral")
    ap.add_argument("--map")
    a = ap.parse_args()
    parts = [(p.split(":")[0], int(p.split(":")[1])) for p in a.parts.split(",")]
    number = {}
    if a.map:
        number = {int(r["test_page"]): int(r["original_page"]) for r in csv.DictReader(open(a.map))}
    flags: dict[int, list[dict]] = collections.defaultdict(list)
    flagged = os.path.join(a.run, "flagged.jsonl")
    for line in open(flagged) if os.path.isfile(flagged) else []:
        if line.strip():
            f = json.loads(line)
            flags[f.get("page")].append(f)
    for sub in ("pages", "work"):
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)
    written = kept = 0
    names = sorted(n for n in os.listdir(os.path.join(a.run, "pages")) if len(n) == 9 and n.endswith(".json"))
    for name in names:
        run_number = int(name[:4])
        page = number.get(run_number, run_number)
        run_page = json.load(open(os.path.join(a.run, "pages", name)))
        ocr_path = os.path.join(a.run, "pages", name[:4] + ".ocr.json")
        ocr = json.load(open(ocr_path)) if os.path.isfile(ocr_path) else {}
        mistral = None
        if a.mistral and os.path.isfile(os.path.join(a.mistral, "pages", name)):
            reply = json.load(open(os.path.join(a.mistral, "pages", name)))
            mistral = "\n".join(p.get("markdown") or "" for p in reply.get("pages", []))
        with open(os.path.join(a.out, "work", f"{page:04d}.md"), "w") as fh:
            fh.write(worklist(page, run_page, flags.get(run_number, []), ocr, mistral))
        target = os.path.join(a.out, "pages", f"{page:04d}.json")
        if os.path.isfile(target):
            kept += 1
            continue
        with open(target, "w") as fh:
            json.dump(draft(run_page, page, parts), fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        written += 1
    print(f"{written} draft page(s) written, {kept} existing page file(s) left as they are, {len(names)} worklist(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
