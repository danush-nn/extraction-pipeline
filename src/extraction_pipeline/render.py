"""PDF pages to images, with Poppler (pdfinfo, pdftoppm)."""
from __future__ import annotations

import os
import re
import subprocess


class UnreadablePdf(ValueError):
    """The file is not a PDF that Poppler can open: damaged, password-protected, or another format."""


def page_count(pdf: str) -> int:
    r = subprocess.run(["pdfinfo", pdf], capture_output=True, text=True)
    m = re.search(r"^Pages:\s+(\d+)", r.stdout, re.M)
    if r.returncode != 0 or not m:
        raise UnreadablePdf(f"cannot open {pdf}: {(r.stderr or r.stdout).strip()[:300] or 'not a PDF'}")
    return int(m.group(1))


def page_size_px(pdf: str, page: int, dpi: int) -> tuple[int, int]:
    out = subprocess.run(["pdfinfo", "-f", str(page), "-l", str(page), pdf], capture_output=True, text=True, check=True).stdout
    m = re.search(r"Page\s+\d+\s+size:\s+([\d.]+)\s+x\s+([\d.]+)", out) or re.search(r"Page size:\s+([\d.]+)\s+x\s+([\d.]+)", out)
    w, h = float(m.group(1)), float(m.group(2))
    rot = re.search(r"Page\s+\d+\s+rot:\s+(\d+)", out)
    if rot and int(rot.group(1)) % 180 == 90:
        w, h = h, w
    return round(w * dpi / 72), round(h * dpi / 72)


def dpi_for_max_side(page_px: tuple[int, int], dpi: int, max_side: int) -> int:
    """The highest dpi, at most `dpi`, at which the page's longer side fits in max_side pixels."""
    longest = max(page_px)
    return dpi if longest <= max_side else int(dpi * max_side / longest)


def render_png(pdf: str, page: int, dpi: int, out_base: str, crop: tuple[int, int, int, int] | None = None) -> str:
    """Grayscale PNG of one page. crop = (x, y, width, height) in pixels at this dpi."""
    cmd = ["pdftoppm", "-f", str(page), "-l", str(page), "-r", str(dpi), "-gray", "-png", "-singlefile"]
    if crop:
        x, y, w, h = crop
        cmd += ["-x", str(x), "-y", str(y), "-W", str(w), "-H", str(h)]
    subprocess.run(cmd + [pdf, out_base], check=True)
    return out_base + ".png"


def ink_share(pdf: str, page: int, work_dir: str, dpi: int, dark_below: int) -> float:
    """Share of pixels darker than dark_below on a small grayscale render at dpi. Used to find blank pages."""
    base = os.path.join(work_dir, f"ink_{page:05d}")
    subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-r", str(dpi), "-gray", "-singlefile", pdf, base], check=True)
    data = open(base + ".pgm", "rb").read()
    os.remove(base + ".pgm")
    # binary PGM: "P5\n<w> <h>\n<max>\n" then one byte per pixel
    parts, pos = [], 0
    while len(parts) < 4:
        while data[pos:pos + 1].isspace():
            pos += 1
        if data[pos:pos + 1] == b"#":
            pos = data.index(b"\n", pos) + 1
            continue
        end = pos
        while not data[end:end + 1].isspace():
            end += 1
        parts.append(data[pos:end])
        pos = end
    pixels = data[pos + 1:]
    return sum(1 for b in pixels if b < dark_below) / max(1, len(pixels))
