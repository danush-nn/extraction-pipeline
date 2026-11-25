"""Runs the stages for each page and writes the results.

  1 page image      render.py            blank pages logged, not dropped
  2 page reader     readers/page_reader  Qwen writes out the page; a page it cannot read whole is split (halves, quarters)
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
import traceback
from dataclasses import asdict, dataclass, field

from . import checks, compare, coverage, output, pagecheck, questions, render
from .cloudflare import WorkersAIError, QuotaExceeded, WorkersAI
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


def _read_part(ctx: Context, page: int, dpi: int, crop: tuple[int, int, int, int], name: str, depth: int,
               r: PageResult) -> list | None:
    """Read one part of the page; if it cannot be read completely, split it in two and read each (up to
    page_split_max_depth levels). Blocks carry the name of their part ("1", "1.2", ...)."""
    s = ctx.settings
    x, y, w, h = crop
    png = render.render_png(ctx.pdf, page, dpi, os.path.join(ctx.work_dir, f"p{page:05d}_part{name}"), crop)
    try:
        b, rep = page_reader.read(ctx.client, s, png, part=True)
        r.usage.add(_usage_from(rep))
        if b is not None and not page_reader.cut_off(rep, s):
            return [dict(blk, part=name) for blk in b if isinstance(blk, dict)]
        problem = "reply cut off or not valid JSON"
    except QuotaExceeded:
        raise
    except WorkersAIError as e:
        problem = str(e)[:120]
    if depth >= s.page_split_max_depth:
        r.notes.append(f"part {name} could not be read ({problem})")
        return None
    return _split(ctx, page, dpi, crop, name, depth + 1, r)


def _split(ctx: Context, page: int, dpi: int, crop: tuple[int, int, int, int], name: str, depth: int,
           r: PageResult) -> list | None:
    x, y, w, h = crop
    mid, ov = h // 2, int(h * ctx.settings.halves_overlap)
    blocks = []
    for k, part in enumerate(((x, y, w, mid + ov), (x, y + mid - ov, w, h - (mid - ov))), start=1):
        b = _read_part(ctx, page, dpi, part, f"{name}.{k}" if name else str(k), depth, r)
        if b is None:
            return None
        blocks += b
    return blocks


def _read_page(ctx: Context, page: int, dpi: int, png: str, r: PageResult) -> list | None:
    s = ctx.settings
    try:
        blocks, reply = page_reader.read(ctx.client, s, png)
        r.usage.add(_usage_from(reply))
        if blocks is not None and not page_reader.cut_off(reply, s):
            return blocks
        r.notes.append("page reader reply was cut off or not valid JSON; page read again in parts")
    except QuotaExceeded:
        raise
    except WorkersAIError as e:
        r.notes.append(f"page reader failed on the whole page ({str(e)[:120]}); page read again in parts")
    W, H = render.page_size_px(ctx.pdf, page, dpi)
    return _split(ctx, page, dpi, (0, 0, W, H), "", 1, r)


def _coverage(ctx: Context, page: int, dpi: int, png: str, r: PageResult) -> None:
    s = ctx.settings
    size = render.page_size_px(ctx.pdf, page, dpi)
    try:
        with ctx.ocr_lock:
            lines, angle = ctx.ocr.lines(png, size)
    except Exception as e:  # PaddleOCR raises many types; the page text is kept and the gap is reported
        r.findings.append(Finding(page, "coverage_check_failed", f"{type(e).__name__}: {str(e)[:200]}"))
        r.coverage = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
        return
    if angle:
        r.notes.append(f"page turned {angle} degrees (found by PaddleOCR)")
    miss = coverage.missing_words(lines, pagecheck.text_of(r.blocks), s)
    r.coverage = {"angle": angle, "detection_model": s.ocr_detection_model, "recognition_model": s.ocr_recognition_model,
                  "dpi": dpi, "min_confidence": s.ocr_min_confidence,
                  "words_checked": coverage.checked_words(lines, s), "missing_before_reread": [w for w, _ in miss],
                  "recovered": [], "still_missing": [],
                  "lines": [{"text": l.text, "score": round(l.score, 3), "box": list(l.box)} for l in lines]}
    if not miss:
        return
    for k, (crop, ws) in enumerate(coverage.regions(miss, s.ocr_box_margin_px, size)):
        crop_png = render.render_png(ctx.pdf, page, dpi, os.path.join(ctx.work_dir, f"p{page:05d}_cov{k}"), crop)
        b, rep = page_reader.read(ctx.client, s, crop_png, part=True)
        r.usage.add(_usage_from(rep))
        text = pagecheck.text_of(b)
        found = set(coverage.words(text))
        if b and found & set(ws):
            r.blocks.append({"type": "recovered", "text": text, "box": list(crop)})
        still = [w for w in ws if w not in found]
        r.coverage["recovered"] += [w for w in ws if w in found]
        r.coverage["still_missing"] += still
        if still:
            r.findings.append(Finding(page, "text_not_in_output",
                                      f"OCR word(s) not in the page text after a second read: {', '.join(still[:10])}",
                                      f"area x={crop[0]} y={crop[1]} w={crop[2]} h={crop[3]} at {dpi} dpi"))


def _value_reader_image(ctx: Context, page: int, page_dpi: int, png: str, r: PageResult) -> str:
    """The page image within Clairic's limits: longer side at most value_reader_max_side_px, file at most
    value_reader_max_image_bytes. A smaller copy is rendered only when the page image is over a limit."""
    s = ctx.settings
    dpi = render.dpi_for_max_side(render.page_size_px(ctx.pdf, page, page_dpi), page_dpi, s.value_reader_max_side_px)
    while dpi < page_dpi or os.path.getsize(png) > s.value_reader_max_image_bytes:
        if dpi == page_dpi:                                # small enough in pixels, too big in bytes
            dpi = int(dpi * s.value_reader_dpi_step)
        if dpi < s.value_reader_min_dpi:
            break
        png = render.render_png(ctx.pdf, page, dpi, os.path.join(ctx.work_dir, f"p{page:05d}_v{dpi}"))
        r.notes.append(f"page image sent to the value reader at {dpi} dpi (size limit)")
        if os.path.getsize(png) <= s.value_reader_max_image_bytes:
            break
        dpi = int(dpi * s.value_reader_dpi_step)
    return png


def _values(ctx: Context, page: int, dpi: int, png: str, r: PageResult) -> None:
    groups, illegible = questions.make_questions(r.blocks, ctx.settings)
    for qid, where, span in illegible:
        r.values.append(ValueResult(page, qid, "illegible", where, span, None, "illegible"))
    if not groups:
        return
    png = _value_reader_image(ctx, page, dpi, png, r)
    try:
        answers, conf, tokens, secs = value_reader.answer(ctx.client, ctx.settings, png, groups)
    except QuotaExceeded:
        raise
    except WorkersAIError as e:  # the page text is kept; its values are flagged as not checked
        r.findings.append(Finding(page, "value_check_failed", str(e)[:300]))
        answers, conf, tokens, secs = {}, {}, 0, 0.0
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
        dpi = render.dpi_for_max_side(render.page_size_px(ctx.pdf, page, s.dpi), s.dpi, s.page_reader_max_side_px)
        if dpi < s.dpi:
            r.notes.append(f"large page: read at {dpi} dpi")
        png = render.render_png(ctx.pdf, page, dpi, os.path.join(ctx.work_dir, f"p{page:05d}"))
        blocks = _read_page(ctx, page, dpi, png, r)
        if blocks is None:
            r.status = "failed"
            return r
        r.blocks = blocks
        if ctx.ocr:
            _coverage(ctx, page, dpi, png, r)
        if ctx.values:
            _values(ctx, page, dpi, png, r)
        _checks(ctx, page, r)
        r.label = pagecheck.page_label(r.blocks, s.page_label_pattern)
    except QuotaExceeded as e:
        ctx.stop.set()
        r.status, r.notes = "failed", r.notes + [str(e)]
    except Exception as e:  # one page must never stop a long run: record it as failed, with the traceback
        r.status, r.notes = "failed", r.notes + [f"{type(e).__name__}: {str(e)[:300]}"]
        os.makedirs(os.path.join(ctx.out_dir, "pages"), exist_ok=True)
        with open(os.path.join(ctx.out_dir, "pages", f"{page:04d}.error.txt"), "w") as fh:
            fh.write(traceback.format_exc())
    return r


def save_page(out_dir: str, r: PageResult) -> None:
    output.write_page(out_dir, r)
    if r.coverage:
        json.dump(dict(page=r.page, **r.coverage), open(os.path.join(out_dir, "pages", f"{r.page:04d}.ocr.json"), "w"),
                  ensure_ascii=False, indent=1)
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
    po = os.path.join(out_dir, "pages", f"{page:04d}.ocr.json")
    ocr = {k: x for k, x in json.load(open(po)).items() if k != "page"} if os.path.exists(po) else {}
    return PageResult(page=page, status=d["status"], blocks=d.get("blocks") or [], label=d.get("label"), notes=d.get("notes") or [],
                      values=[ValueResult(**x) for x in v["values"]], findings=[Finding(**x) for x in v["findings"]],
                      usage=Usage(**v["usage"]), coverage=ocr)


class RunLocked(RuntimeError):
    """Another run is writing to the same output folder."""


def _lock(out_dir: str, name: str) -> str:
    path = os.path.join(out_dir, name)
    if os.path.exists(path):
        try:
            pid = int(open(path).read().strip() or 0)
            os.kill(pid, 0)                                # raises if that process no longer exists
            if pid != os.getpid():
                raise RunLocked(f"another run (process {pid}) is writing to {out_dir}; wait for it or stop it")
        except (ValueError, ProcessLookupError, PermissionError):
            pass                                           # a lock left by a run that ended: take it over
    with open(path, "w") as fh:
        fh.write(str(os.getpid()))
    return path


def run(pdf: str, out_dir: str, pages: list[int] | None, settings: Settings, client: WorkersAI,
        use_coverage: bool = True, use_values: bool = True, resume: bool = False, log=print) -> dict:
    total = render.page_count(pdf)                         # UnreadablePdf if the file cannot be opened
    pages = pages or list(range(1, total + 1))
    outside = [p for p in pages if not 1 <= p <= total]
    if outside:
        raise ValueError(f"the PDF has {total} pages; these are outside it: {outside[:10]}")
    os.makedirs(out_dir, exist_ok=True)
    lock = _lock(out_dir, settings.lock_file)
    try:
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
        return output.write_run(out_dir, ordered, run_findings, settings, stages, stopped_on_quota=ctx.stop.is_set())
    finally:
        os.remove(lock)
