#!/usr/bin/env python3
"""Read every page of a scanned PDF with Mistral OCR and keep the text of each page.

  python3 tools/mistral_ocr.py FILE.pdf OUT_DIR [--pages 1-5,9] [--dpi 200] [--parallel 4]

Each page becomes a grayscale image (Poppler, with the PDF's own page rotation applied) and is sent as one
request through the pipeline's OCR reader (readers/ocr_reader.py: Mistral's Python SDK, settings in config.py), so a run can stop and start again: a page that already has OUT_DIR/pages/NNNN.json is not sent
twice. The reply of each page is stored unchanged in that file.

When every chosen page is read, OUT_DIR/<name of the PDF>.txt holds the text of all pages read so far, each
under a line `===== [FILE.pdf] PDF page N =====`. That is the layout the page check of
ferrock-extended-backend (`tools/contract_pages.py check --ocr OUT_DIR`) reads.

The key comes from MISTRAL_API_KEY in the environment or in .env beside this repository. It is never
printed. A page that fails after the retries is listed at the end and the command exits with 1.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from extraction_pipeline.config import Settings  # noqa: E402
from extraction_pipeline.coverage import CoverageUnavailable  # noqa: E402
from extraction_pipeline.readers import ocr_reader  # noqa: E402
from extraction_pipeline.readers.ocr_reader import page_text  # noqa: E402


def sdk_client():
    try:
        return ocr_reader.client(Settings())
    except CoverageUnavailable as e:
        raise SystemExit(str(e)) from e


def page_list(spec: str | None, total: int) -> list[int]:
    if not spec:
        return list(range(1, total + 1))
    pages: set[int] = set()
    for part in spec.split(","):
        first, _, last = part.partition("-")
        pages.update(range(int(first), int(last or first) + 1))
    return sorted(p for p in pages if 1 <= p <= total)


def page_count(pdf: str) -> int:
    out = subprocess.run(["pdfinfo", pdf], capture_output=True, text=True, check=True, timeout=60).stdout
    return int(next(line.split()[1] for line in out.splitlines() if line.startswith("Pages:")))


def read_page(pdf: str, page: int, dpi: int, sdk) -> dict:
    """The Mistral reply for one page, rendered by Poppler with the PDF's own rotation applied."""
    with tempfile.TemporaryDirectory() as tmp:
        stem = os.path.join(tmp, "p")
        subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-r", str(dpi), "-gray", "-png",
                        "-singlefile", pdf, stem], check=True, timeout=120)
        return ocr_reader.read(stem + ".png", Settings(), sdk)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("out")
    ap.add_argument("--pages")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--parallel", type=int, default=4)
    a = ap.parse_args()
    sdk = sdk_client()
    total = page_count(a.pdf)
    pages_dir = os.path.join(a.out, "pages")
    os.makedirs(pages_dir, exist_ok=True)
    path = lambda n: os.path.join(pages_dir, f"{n:04d}.json")  # noqa: E731
    todo = [n for n in page_list(a.pages, total) if not os.path.isfile(path(n))]
    failed: dict[int, str] = {}

    def one(n: int) -> None:
        try:
            reply = read_page(a.pdf, n, a.dpi, sdk)
        except Exception as e:  # noqa: BLE001  every failure is listed, none stops the other pages
            failed[n] = str(e)
            return
        with open(path(n) + ".part", "w") as fh:
            json.dump(reply, fh, ensure_ascii=False)
        os.replace(path(n) + ".part", path(n))

    with concurrent.futures.ThreadPoolExecutor(a.parallel) as pool:
        for done, _ in enumerate(pool.map(one, todo), 1):
            if done % 25 == 0 or done == len(todo):
                print(f"{done} of {len(todo)} page(s) sent, {len(failed)} failed", flush=True)

    name = os.path.basename(a.pdf)
    have = [n for n in range(1, total + 1) if os.path.isfile(path(n))]
    with open(os.path.join(a.out, os.path.splitext(name)[0] + ".txt"), "w") as fh:
        for n in have:
            fh.write(f"\n\n===== [{name}] PDF page {n} =====\n\n{page_text(json.load(open(path(n))))}\n")
    empty = [n for n in have if not page_text(json.load(open(path(n)))).strip()]
    print(f"{len(have)} of {total} page(s) read; {len(empty)} with no text: {empty[:40]}")
    for n, why in sorted(failed.items()):
        print(f"FAILED page {n}: {why}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
