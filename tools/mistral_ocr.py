#!/usr/bin/env python3
"""Read every page of a scanned PDF with Mistral OCR and keep the text of each page.

  python3 tools/mistral_ocr.py FILE.pdf OUT_DIR [--pages 1-5,9] [--dpi 200] [--parallel 4]

Each page becomes a grayscale image (Poppler, with the PDF's own page rotation applied) and is sent as one
request, so a run can stop and start again: a page that already has OUT_DIR/pages/NNNN.json is not sent
twice. The reply of each page is stored unchanged in that file.

When every chosen page is read, OUT_DIR/<name of the PDF>.txt holds the text of all pages read so far, each
under a line `===== [FILE.pdf] PDF page N =====`. That is the layout the page check of
ferrock-extended-backend (`tools/contract_pages.py check --ocr OUT_DIR`) reads.

The key comes from MISTRAL_API_KEY in the environment or in .env beside this repository. It is never
printed. A page that fails after the retries is listed at the end and the command exits with 1.
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

API = "https://api.mistral.ai/v1/ocr"
MODEL = "mistral-ocr-4-1"
RETRIES = 4
TIMEOUT_S = 180
# Not on the page: links where Mistral cut out a picture, and the closing tags it adds after an
# address printed in angle brackets (<name@site.in> becomes <name@site.in></name@site.in>).
IMAGE_LINK = re.compile(r"!\[[^\]]*\]\([^)]*\)|</[^>\s]+>")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def api_key() -> str:
    key = os.environ.get("MISTRAL_API_KEY", "")
    env = os.path.join(HERE, ".env")
    if not key and os.path.isfile(env):
        for line in open(env):
            if line.startswith("MISTRAL_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("'\"")
    if not key:
        raise SystemExit("MISTRAL_API_KEY is not set (environment or .env)")
    return key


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


def read_page(pdf: str, page: int, dpi: int, key: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        stem = os.path.join(tmp, "p")
        subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-r", str(dpi), "-gray", "-png",
                        "-singlefile", pdf, stem], check=True, timeout=120)
        image = base64.b64encode(open(stem + ".png", "rb").read()).decode()
    body = json.dumps({"model": MODEL, "include_image_base64": False,
                       "document": {"type": "image_url", "image_url": "data:image/png;base64," + image}}).encode()
    last = ""
    for attempt in range(RETRIES):
        request = urllib.request.Request(API, data=body, headers={
            "Authorization": "Bearer " + key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.read()[:300].decode(errors='replace')}"
            if e.code not in (408, 429) and e.code < 500:
                break
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = f"{type(e).__name__}: {e}"
        time.sleep(5 * 2 ** attempt)
    raise RuntimeError(last)


def page_text(reply: dict) -> str:
    """The text of a page without what Mistral adds to it (see IMAGE_LINK)."""
    return IMAGE_LINK.sub(" ", "\n".join(p.get("markdown") or "" for p in reply.get("pages", [])))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("out")
    ap.add_argument("--pages")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--parallel", type=int, default=4)
    a = ap.parse_args()
    key = api_key()
    total = page_count(a.pdf)
    pages_dir = os.path.join(a.out, "pages")
    os.makedirs(pages_dir, exist_ok=True)
    path = lambda n: os.path.join(pages_dir, f"{n:04d}.json")  # noqa: E731
    todo = [n for n in page_list(a.pages, total) if not os.path.isfile(path(n))]
    failed: dict[int, str] = {}

    def one(n: int) -> None:
        try:
            reply = read_page(a.pdf, n, a.dpi, key)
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
