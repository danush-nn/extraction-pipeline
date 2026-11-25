"""Page check: no page is lost. Printed page labels (for example "Page No: 1025") must run in order."""
from __future__ import annotations

import re

from .models import Block, Finding


def text_of(blocks: list[Block] | None) -> str:
    out = []

    def walk(x):
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, dict):
            for k, v in x.items():
                if k not in ("type", "box"):
                    walk(v)
    walk(blocks or [])
    return "\n".join(s for s in out if s)


def page_label(blocks: list[Block] | None, pattern: str) -> int | None:
    m = re.search(pattern, text_of(blocks), re.I)
    return int(m.group(1)) if m else None


def gaps(labels: dict[int, int | None]) -> list[Finding]:
    """Compare each labelled page with the previous labelled page: the label must move by the same
    amount as the PDF page number. A bigger jump means pages are not in the PDF."""
    out, prev = [], None
    for p in sorted(labels):
        lab = labels[p]
        if lab is None:
            continue
        if prev is not None:
            pp, pl = prev
            expected, got = p - pp, lab - pl
            if got > expected:
                out.append(Finding(p, "pages_not_in_pdf",
                                   f"printed page {pl} (PDF page {pp}) is followed by printed page {lab} (PDF page {p}): "
                                   f"{got - expected} printed page(s) are not in the PDF"))
            elif got < expected:
                out.append(Finding(p, "page_order", f"printed page {lab} on PDF page {p} after printed page {pl} on PDF page {pp}"))
        prev = (p, lab)
    return out
