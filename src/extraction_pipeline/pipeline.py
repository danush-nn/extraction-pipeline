"""Runs the stages for each page and writes the results.

  1 page image      render.py            blank pages logged, not dropped
  2 page reader     readers/page_reader  Qwen writes out the page; a cut-off reply is read again in two halves
  3 coverage check  coverage.py          PaddleOCR words that are not in the text: that area is read again, then flagged
  4 questions       questions.py         one question for each number, date and amount, without the value
  5 value reader    readers/value_reader Clairic answers each question from the image
  6 compare         compare.py           same: accepted; different or no answer: flagged
  9 code checks     checks.py            amounts in figures and words, PAN and TAN, dates
  page check        pagecheck.py         printed page numbers in order across the run
Steps 7 (zoom) and 8 (third vote) are not built yet; differences are flagged.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import re
import tempfile
import threading
from dataclasses import asdict, dataclass, field

from . import checks, compare, coverage, output, pagecheck, questions, render
from .cloudflare import CloudflareError, QuotaExceeded, WorkersAI
from .config import Settings
from .models import Finding, PageResult, Usage, ValueResult
from .readers import page_reader, value_reader


@dataclass
class Context:
    pdf: str
    out_dir: str
    work_dir: str
    settings: Settings
    client: WorkersAI
    ocr: coverage.PaddleLines | None = None
    values: bool = True
    ocr_lock: threading.Lock = field(default_factory=threading.Lock)
    stop: threading.Event = field(default_factory=threading.Event)


def _usage_from(reply) -> Usage:
    u = reply.usage or {}
    return Usage(page_reader_in=int(u.get("prompt_tokens") or 0), page_reader_out=int(u.get("completion_tokens") or 0),
                 seconds=reply.seconds)


def _read_page(ctx: Context, page: int, png: str, r: PageResult) -> list | None:
    s = ctx.settings
    try:
        blocks, reply = page_reader.read(ctx.client, s, png)
        r.usage.add(_usage_from(reply))
        if blocks is not None and not page_reader.cut_off(reply, s):
            return blocks
        r.notes.append("page reader reply was cut off or not valid JSON; page read again in two halves")
    except QuotaExceeded:
        raise
    except CloudflareError as e:
        r.notes.append(f"page reader failed on the whole page ({str(e)[:120]}); page read again in two halves")
    W, H = render.page_size_px(ctx.pdf, page, s.dpi)
    mid, ov = H // 2, int(H * s.halves_overlap)
    parts = []
    for name, crop in (("top", (0, 0, W, mid + ov)), ("bottom", (0, mid - ov, W, H - (mid - ov)))):
        part_png = render.render_png(ctx.pdf, page, s.dpi, os.path.join(ctx.work_dir, f"p{page:05d}_{name}"), crop)
        b, rep = page_reader.read(ctx.client, s, part_png, part=True)
        r.usage.add(_usage_from(rep))
        if b is None or page_reader.cut_off(rep, s):
            r.notes.append(f"{name} half could not be read completely")
            return None
        parts += [dict(x, part=name) for x in b if isinstance(x, dict)]
    return parts


def _coverage(ctx: Context, page: int, png: str, r: PageResult) -> None:
    s = ctx.settings
    size = render.page_size_px(ctx.pdf, page, s.dpi)
    with ctx.ocr_lock:
        lines, angle = ctx.ocr.lines(png, size)
    if angle:
        r.notes.append(f"page turned {angle} degrees (found by PaddleOCR)")
    miss = coverage.missing_words(lines, pagecheck.text_of(r.blocks), s)
    if not miss:
        return
    for k, (crop, ws) in enumerate(coverage.regions(miss, s.ocr_box_margin_px, size)):
        crop_png = render.render_png(ctx.pdf, page, s.dpi, os.path.join(ctx.work_dir, f"p{page:05d}_cov{k}"), crop)
        b, rep = page_reader.read(ctx.client, s, crop_png, part=True)
        r.usage.add(_usage_from(rep))
        text = pagecheck.text_of(b)
        found = set(coverage.words(text))
        if b and found & set(ws):
            r.blocks.append({"type": "recovered", "text": text, "box": list(crop)})
        still = [w for w in ws if w not in found]
        if still:
            r.findings.append(Finding(page, "text_not_in_output",
                                      f"OCR word(s) not in the page text after a second read: {', '.join(still[:10])}",
                                      f"area x={crop[0]} y={crop[1]} w={crop[2]} h={crop[3]} at {s.dpi} dpi"))


def _values(ctx: Context, page: int, png: str, r: PageResult) -> None:
    groups, illegible = questions.make_questions(r.blocks, ctx.settings)
    for qid, where, span in illegible:
        r.values.append(ValueResult(page, qid, "illegible", where, span, None, "illegible"))
    if not groups:
        return
    s = ctx.settings
    if os.path.getsize(png) > s.value_reader_max_image_bytes:
        png = render.render_png(ctx.pdf, page, s.value_reader_fallback_dpi, os.path.join(ctx.work_dir, f"p{page:05d}_small"))
        r.notes.append(f"page image over the value reader's size limit; sent at {s.value_reader_fallback_dpi} dpi")
    answers, conf, tokens, secs = value_reader.answer(ctx.client, ctx.settings, png, groups)
    r.usage.add(Usage(value_reader_in=tokens, seconds=secs))
    for g in groups:
        for q in g.questions:
            got = answers.get(q.id)
            r.values.append(ValueResult(page, q.id, q.kind, q.where, q.expected, got, compare.compare(q.expected, got),
                                        confidence=conf.get(q.id)))


def _checks(ctx: Context, page: int, r: PageResult) -> None:
    findings, bad_amounts = checks.run_checks(page, pagecheck.text_of(r.blocks), ctx.settings)
    r.findings += findings
    for v in r.values:
        if re.sub(r"\D", "", v.page_reader.split(".")[0]) in bad_amounts and bad_amounts:
            v.checks.append("amount_words_mismatch")
            if v.status == "accepted":
                v.status = "check_failed"


def process_page(ctx: Context, page: int) -> PageResult:
    s, r = ctx.settings, PageResult(page, "read")
    if ctx.stop.is_set():
        return PageResult(page, "failed", notes=["not read: the run stopped after a Cloudflare quota error"])
    try:
        share = render.ink_share(ctx.pdf, page, ctx.work_dir, s.blank_check_dpi, s.blank_pixel_level)
        if share < s.blank_ink_share:
            r.status = "blank"
            r.notes.append(f"blank page (ink share {share:.4f}); logged, not read")
            return r
        png = render.render_png(ctx.pdf, page, s.dpi, os.path.join(ctx.work_dir, f"p{page:05d}"))
        blocks = _read_page(ctx, page, png, r)
        if blocks is None:
            r.status = "failed"
            return r
        r.blocks = blocks
        if ctx.ocr:
            _coverage(ctx, page, png, r)
        if ctx.values:
            _values(ctx, page, png, r)
        _checks(ctx, page, r)
        r.label = pagecheck.page_label(r.blocks, s.page_label_pattern)
    except QuotaExceeded as e:
        ctx.stop.set()
        r.status, r.notes = "failed", r.notes + [str(e)]
    except (CloudflareError, OSError, ValueError) as e:
        r.status, r.notes = "failed", r.notes + [f"{type(e).__name__}: {str(e)[:300]}"]
    return r


def save_page(out_dir: str, r: PageResult) -> None:
    output.write_page(out_dir, r)
    json.dump({"values": [v.to_dict() for v in r.values], "findings": [f.to_dict() for f in r.findings],
               "usage": asdict(r.usage)},
              open(os.path.join(out_dir, "pages", f"{r.page:04d}.values.json"), "w"), ensure_ascii=False, indent=1)


def load_page(out_dir: str, page: int) -> PageResult | None:
    p = os.path.join(out_dir, "pages", f"{page:04d}.json")
    pv = os.path.join(out_dir, "pages", f"{page:04d}.values.json")
    if not (os.path.exists(p) and os.path.exists(pv)):
        return None
    d, v = json.load(open(p)), json.load(open(pv))
    if d.get("status") == "failed":
        return None
    return PageResult(page=page, status=d["status"], blocks=d.get("blocks") or [], label=d.get("label"), notes=d.get("notes") or [],
                      values=[ValueResult(**x) for x in v["values"]], findings=[Finding(**x) for x in v["findings"]],
                      usage=Usage(**v["usage"]))


def run(pdf: str, out_dir: str, pages: list[int] | None, settings: Settings, client: WorkersAI,
        use_coverage: bool = True, use_values: bool = True, resume: bool = False, log=print) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    pages = pages or list(range(1, render.page_count(pdf) + 1))
    stages = {"page_reader": "run", "value_reader": "run" if use_values else "off", "coverage": "off",
              "zoom": "not built", "third_vote": "not built"}
    ocr = None
    if use_coverage:
        try:
            ocr = coverage.PaddleLines(settings)
            stages["coverage"] = "run"
        except coverage.CoverageUnavailable as e:
            stages["coverage"] = f"not run: {e}"
            log(f"coverage check not run: {e}")
    results: dict[int, PageResult] = {}
    todo = []
    for p in pages:
        old = load_page(out_dir, p) if resume else None
        if old:
            results[p] = old
        else:
            todo.append(p)
    with tempfile.TemporaryDirectory() as work:
        ctx = Context(pdf, out_dir, work, settings, client, ocr, use_values)
        with cf.ThreadPoolExecutor(settings.workers) as ex:
            for r in ex.map(lambda p: process_page(ctx, p), todo):
                results[r.page] = r
                save_page(out_dir, r)
                acc = sum(v.status == "accepted" for v in r.values)
                log(f"page {r.page}: {r.status}; values {acc}/{len(r.values)} accepted; findings {len(r.findings)}"
                    + (f"; {r.notes[-1]}" if r.notes else ""))
    ordered = [results[p] for p in sorted(results)]
    run_findings = pagecheck.gaps({r.page: r.label for r in ordered if r.status == "read"})
    return output.write_run(out_dir, ordered, run_findings, settings, stages)
