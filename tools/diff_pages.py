#!/usr/bin/env python3
"""Write one difference list per page between two readings of the same pages in the ISRO page format.

  python3 tools/diff_pages.py FIRST_PAGES_DIR SECOND_PAGES_DIR OUT_DIR

FIRST is the version to keep and fix ("repo" in the lists); SECOND is the other reading ("blind").
Stamps, signatures and handwriting are left out. The same words in another order, and text that sits in
another block on the other side, are layout and are not listed. The last lines printed count the pages
with no difference and the differences that have a digit on either side.
"""
import difflib, json, re, sys
from pathlib import Path

REPO = Path(sys.argv[1])
BLIND = Path(sys.argv[2])
OUT = Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
for old in OUT.glob("*.txt"):
    old.unlink()
numeric = unreadable = 0
MARKS = {"stamp", "signature", "handwriting"}
GAP = re.compile(r"(?<=\d)[ ,](?=\d{2,3}(?:[ ,.]\d|(?!\d)))")


def seq(d):
    parts = [d.get("running_header") or "", d.get("running_footer") or ""]
    for b in d["blocks"]:
        if b.get("type") in MARKS:
            continue
        parts += [b.get("label", ""), b.get("text", ""), b.get("term", ""), b.get("latex", "")]
        for r in b.get("rows", []):
            parts += [c or "" for c in r]
    t = GAP.sub("", " ".join(parts)).replace("₹", " ")
    return [w for w in re.split(r"\s+", t) if w]


EQUIV = str.maketrans({"⁰": "°", "º": "°", "–": "-", "—": "-", "’": "'", "‘": "'", "“": '"', "”": '"'})


def norm(w):
    return re.sub(r"[^\w°]", "", w.translate(EQUIV)).lower()


summary = []
for bf in sorted(BLIND.glob("*.json")):
    rf = REPO / bf.name
    if not rf.exists():
        continue
    a, b = json.loads(rf.read_text()), json.loads(bf.read_text())
    sa, sb = seq(a), seq(b)
    na, nb = [norm(w) for w in sa], [norm(w) for w in sb]
    from collections import Counter
    ca0, cb0 = Counter(na), Counter(nb)
    diffs = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, na, nb, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        ra, rb = " ".join(sa[i1:i2]), " ".join(sb[j1:j2])
        # same words in a different order (layout) are not reported here
        if sorted(na[i1:i2]) == sorted(nb[j1:j2]):
            continue
        # text that sits elsewhere on the other side (moved block) is layout, not reading
        if not (Counter(x for x in na[i1:i2] if x) - cb0) and not (Counter(x for x in nb[j1:j2] if x) - ca0):
            continue
        if "illegible" in (ra + rb):
            unreadable += 1
        elif re.search(r"\d", ra + rb):
            numeric += 1
        ctx = " ".join(sa[max(0, i1 - 6):i1])
        diffs.append(f"- after '...{ctx[-70:]}'\n    repo : {ra[:300]!r}\n    blind: {rb[:300]!r}")
    # moved text: words present on one side only, regardless of order
    from collections import Counter
    ca, cb = Counter(w for w in na if w), Counter(w for w in nb if w)
    only_a, only_b = ca - cb, cb - ca
    pn = (a["page_numbers"], b["page_numbers"])
    if pn[0] != pn[1]:
        diffs.append(f"- page_numbers: repo {pn[0]} | blind {pn[1]}")
    for k in ("continues_from_previous", "continues_to_next", "kind"):
        if a.get(k) != b.get(k):
            diffs.append(f"- {k}: repo {a.get(k)} | blind {b.get(k)}")
    if diffs:
        (OUT / f"{bf.stem}.txt").write_text(
            f"PDF page {int(bf.stem)}: {len(diffs)} differences\n"
            f"words only in repo: {' '.join(sorted(only_a.elements()))[:600]}\n"
            f"words only in blind: {' '.join(sorted(only_b.elements()))[:600]}\n\n" + "\n".join(diffs) + "\n")
    summary.append((int(bf.stem), len(diffs), sum(only_a.values()) + sum(only_b.values())))
same = [p for p, n, _ in summary if n == 0]
print(f"{len(summary)} pages compared; {len(same)} identical in printed text and metadata; {len(summary) - len(same)} with differences")
for p, n, w in sorted(summary, key=lambda x: -x[1])[:30]:
    print(f"  {p:4}: {n} difference blocks, {w} unmatched words")
print(f"text differences with a digit on either side: {numeric}; with [illegible] on either side: {unreadable}")
