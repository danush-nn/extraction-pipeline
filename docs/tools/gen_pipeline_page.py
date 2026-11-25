#!/usr/bin/env python3
"""Builds docs/pipeline.html (the pipeline flow as inline SVG and its explanation) and docs/figures/pipeline-flow.svg.

Every box, edge and label has explicit coordinates. A geometric gate refuses to write the page if a box
overlaps a box, a text does not fit its box, an edge crosses a box other than its own two ends, a label
touches a box, an edge or another label, or anything leaves the canvas.

    python3 -I docs/tools/gen_pipeline_page.py
"""
import collections, html, json, os, sys

DOCS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(DOCS, 'pipeline.html')
SVG_OUT = os.path.join(DOCS, 'figures', 'pipeline-flow.svg')
TEMPLATE = os.path.join(DOCS, 'tools', 'pipeline_template.html')
W, H, FS, LH, PAD = 960, 944, 12, 16, 10
esc = lambda s: html.escape(s, quote=False)
tw = lambda s, bold=False: len(s) * FS * (0.60 if bold else 0.54)

# ----------------------------------------------------------------------------------------------- boxes
# kind: code (grey), model (blue), todo (amber dashed), attention (amber), io (plain)
BOX = {
    'pdf':       dict(x=280, y=12,  w=200, h=40, kind='io',        t=['Scanned PDF, any layout']),
    'image':     dict(x=150, y=84,  w=460, h=56, kind='code',      t=['1  Page images', 'every PDF page to a 300 dpi PNG · pdftoppm · pages counted']),
    'pagecheck': dict(x=680, y=84,  w=260, h=88, kind='code',      t=['Page check', 'blank pages logged, not dropped;', 'printed page numbers in order;', 'any gap is reported']),
    'qwen':      dict(x=150, y=176, w=460, h=72, kind='model',     t=['2  Qwen3.8-27B writes out the whole page', 'Cloudflare · @cf/qwen/qwen3.8-27b · about $0.008 a page', 'reply cut off → that page is read again in two halves']),
    'coverage':  dict(x=150, y=284, w=460, h=88, kind='code',      t=['3  Coverage check: no lost text', 'PaddleOCR (PP-OCRv5) lists every word and where it is;', "a word missing from Qwen's text → Qwen reads that area again;", 'still missing → flagged']),
    'questions': dict(x=150, y=408, w=460, h=56, kind='code',      t=['4  Questions', "one for each number, date and amount; Qwen's value hidden"]),
    'clairic':   dict(x=150, y=500, w=460, h=72, kind='model',     t=['5  Clairic re-reads each value', "from the page image; it never sees Qwen's answer", 'Cloudflare · @cf/cloudflare/clairic · about $0.002 a page']),
    'compare':   dict(x=150, y=608, w=460, h=56, kind='code',      t=['6  Compare Qwen and Clairic', 'numbers, dates, amounts, ₹, units, %']),
    'zoom':      dict(x=680, y=608, w=260, h=72, kind='modeltodo', t=['7  Zoom  (to build)', 'cut the spot at 600 dpi;', 'Qwen and Clairic read it again']),
    'checks':    dict(x=150, y=716, w=460, h=88, kind='code',      t=['9  Code checks every accepted value', 'amount in figures = amount in words · valid dates', 'PAN and TAN format · totals, repeated values (to build)']),
    'vote':      dict(x=680, y=716, w=260, h=72, kind='modeltodo', t=['8  Third vote  (to build)', 'a third Cloudflare model reads', 'the spot; 2 of 3 wins']),
    'certain':   dict(x=150, y=856, w=460, h=72, kind='io',        t=['10  Output', 'full page text (JSON and Markdown) and every value', 'with the checks it passed']),
    'flagged':   dict(x=680, y=856, w=260, h=72, kind='attention', t=['Flagged', 'zoomed image attached;', 'never guessed; a person decides']),
}
EDGE = [
    dict(frm='pdf', to='image', pts=[(380, 52), (380, 84)]),
    dict(frm='image', to='pagecheck', pts=[(610, 112), (680, 112)]),
    dict(frm='image', to='qwen', pts=[(380, 140), (380, 176)]),
    dict(frm='qwen', to='coverage', pts=[(380, 248), (380, 284)]),
    dict(frm='coverage', to='questions', pts=[(380, 372), (380, 408)]),
    dict(frm='questions', to='clairic', pts=[(380, 464), (380, 500)]),
    dict(frm='clairic', to='compare', pts=[(380, 572), (380, 608)]),
    dict(frm='compare', to='zoom', pts=[(610, 636), (680, 636)]),
    dict(frm='compare', to='checks', pts=[(380, 664), (380, 716)]),
    dict(frm='zoom', to='vote', pts=[(810, 680), (810, 716)]),
    dict(frm='zoom', to='checks', pts=[(720, 680), (720, 700), (640, 700), (640, 760), (610, 760)]),
    dict(frm='vote', to='checks', pts=[(680, 780), (610, 780)]),
    dict(frm='vote', to='flagged', pts=[(810, 788), (810, 856)]),
    dict(frm='checks', to='certain', pts=[(380, 804), (380, 856)]),
    dict(frm='checks', to='flagged', pts=[(610, 796), (650, 796), (650, 892), (680, 892)]),
]
LABEL = [  # x, y (baseline), text, anchor start
    (20, 116, 'Pages'),
    (20, 268, 'Text'),
    (20, 590, 'Values'),
    (20, 896, 'Output'),
    (388, 162, 'page image'),
    (388, 270, 'page text'),
    (388, 394, 'full page text'),
    (388, 486, 'questions'),
    (388, 594, "Clairic's answers"),
    (614, 628, 'different'),
    (388, 694, 'same'),
    (818, 702, 'still different'),
    (648, 694, 'same now'),
    (618, 774, '2 of 3'),
    (818, 826, 'no majority'),
    (388, 834, 'all checks pass'),
    (658, 846, 'a check fails'),
]

# ----------------------------------------------------------------------------------------------- gate
problems = []
def inter(r1, r2, m=0):
    return r1[0] < r2[0] + r2[2] + m and r2[0] < r1[0] + r1[2] + m and r1[1] < r2[1] + r2[3] + m and r2[1] < r1[1] + r1[3] + m
rect = lambda b: (b['x'], b['y'], b['w'], b['h'])
names = list(BOX)
for i, a in enumerate(names):
    b = BOX[a]
    if b['x'] < 0 or b['y'] < 0 or b['x'] + b['w'] > W or b['y'] + b['h'] > H: problems.append(f'box {a} leaves the canvas')
    need_h = 2 * PAD + LH * len(b['t'])
    if need_h > b['h']: problems.append(f'box {a}: text needs {need_h}px height, has {b["h"]}')
    for j, line in enumerate(b['t']):
        if tw(line, j == 0) > b['w'] - 2 * PAD: problems.append(f'box {a}: line too wide: {line!r} ({tw(line, j == 0):.0f} > {b["w"] - 2 * PAD})')
    for c in names[i + 1:]:
        if inter(rect(b), rect(BOX[c]), 8): problems.append(f'boxes {a} and {c} overlap or touch')
def seg_hits_rect(p, q, r, shrink=1):
    x0, y0, x1, y1 = r[0] + shrink, r[1] + shrink, r[0] + r[2] - shrink, r[1] + r[3] - shrink
    if p[0] == q[0]:
        lo, hi = sorted((p[1], q[1]))
        return x0 < p[0] < x1 and lo < y1 and hi > y0
    if p[1] == q[1]:
        lo, hi = sorted((p[0], q[0]))
        return y0 < p[1] < y1 and lo < x1 and hi > x0
    problems.append(f'edge segment {p}-{q} is not horizontal or vertical'); return False
def on_border(pt, b):
    x, y = pt
    return ((x in (b['x'], b['x'] + b['w']) and b['y'] <= y <= b['y'] + b['h']) or (y in (b['y'], b['y'] + b['h']) and b['x'] <= x <= b['x'] + b['w']))
for e in EDGE:
    if not on_border(e['pts'][0], BOX[e['frm']]): problems.append(f'edge {e["frm"]}->{e["to"]} does not start on the border')
    if not on_border(e['pts'][-1], BOX[e['to']]): problems.append(f'edge {e["frm"]}->{e["to"]} does not end on the border')
    for p, q in zip(e['pts'], e['pts'][1:]):
        for n, b in BOX.items():
            if seg_hits_rect(p, q, rect(b)): problems.append(f'edge {e["frm"]}->{e["to"]} crosses box {n}')
lab_rects = []
for x, y, t in LABEL:
    r = (x - 2, y - FS, tw(t) + 4, FS + 4)
    if r[0] < 0 or r[0] + r[2] > W: problems.append(f'label {t!r} leaves the canvas')
    for n, b in BOX.items():
        if inter(r, rect(b)): problems.append(f'label {t!r} touches box {n}')
    for e in EDGE:
        for p, q in zip(e['pts'], e['pts'][1:]):
            if seg_hits_rect(p, q, r, 0): problems.append(f'label {t!r} touches edge {e["frm"]}->{e["to"]}')
    for o in lab_rects:
        if inter(r, o): problems.append(f'label {t!r} touches another label')
    lab_rects.append(r)

# ----------------------------------------------------------------------------------------------- svg
STROKE = {'code': 'var(--f-grey)', 'model': 'var(--f-blue)', 'modeltodo': 'var(--f-blue)', 'codetodo': 'var(--f-grey)', 'todo': 'var(--f-amber)', 'attention': 'var(--f-amber)', 'io': 'var(--f-dark)'}
svg = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Extraction pipeline: page images and page check, Qwen writes out each page, coverage check for lost text, Clairic re-reads every value, differences go to zoom and a third vote, code checks every accepted value, output or flagged" xmlns="http://www.w3.org/2000/svg">',
       '<defs><marker id="arw" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="var(--f-edge)"/></marker></defs>']
for e in EDGE:
    svg.append('<polyline fill="none" stroke="var(--f-edge)" stroke-width="1.4" marker-end="url(#arw)" points="' + ' '.join(f'{x},{y}' for x, y in e['pts']) + '"/>')
for n, b in BOX.items():
    dash = ' stroke-dasharray="5 4"' if b['kind'] in ('todo', 'modeltodo', 'codetodo') else ''
    svg.append(f'<rect x="{b["x"]}" y="{b["y"]}" width="{b["w"]}" height="{b["h"]}" rx="3" fill="var(--paper)" stroke="{STROKE[b["kind"]]}" stroke-width="1.5"{dash}/>')
    cx = b['x'] + b['w'] / 2; y0 = b['y'] + (b['h'] - LH * len(b['t'])) / 2 + FS
    for j, line in enumerate(b['t']):
        cls = 'fh' if j == 0 else 'ft'
        svg.append(f'<text x="{cx:.0f}" y="{y0 + j * LH:.0f}" text-anchor="middle" class="{cls}">{esc(line)}</text>')
for x, y, t in LABEL:
    svg.append(f'<text x="{x}" y="{y}" class="fl">{esc(t)}</text>')
svg.append('</svg>')

page = open(TEMPLATE).read().replace('{{FIGURE}}', '\n'.join(svg))
if '{{' in page: problems.append('a placeholder is left in the page')
for bad in ('http://', 'https://', '<script src', '<link'):
    if bad in page.replace('http://www.w3.org/2000/svg', ''): problems.append(f'page loads something from outside: {bad}')
if problems:
    print('GATE FAILED'); [print(' -', p) for p in problems]; sys.exit(1)
open(OUT, 'w').write(page)
# standalone copy for Markdown viewers: literal colours instead of the page's CSS variables
COLOURS = {'--paper': '#fbfaf7', '--ink2': '#5b5953', '--f-blue': '#2563EB', '--f-grey': '#64748B', '--f-amber': '#B45309',
           '--f-dark': '#374151', '--f-ink': '#1F2937', '--f-edge': '#64748B'}
alone = '\n'.join(svg)
for k, v in COLOURS.items():
    alone = alone.replace(f'var({k})', v)
style = ('<style>.fh{font:600 12px Helvetica,Arial,sans-serif;fill:#1F2937}.ft{font:12px Helvetica,Arial,sans-serif;fill:#374151}'
         '.fl{font:italic 12px Helvetica,Arial,sans-serif;fill:#5b5953}</style><rect width="100%" height="100%" fill="#fbfaf7"/>')
alone = alone.replace('</defs>', '</defs>' + style, 1)
os.makedirs(os.path.dirname(SVG_OUT), exist_ok=True)
open(SVG_OUT, 'w').write(alone + '\n')
print('gate passed; wrote', OUT, 'and', SVG_OUT)
