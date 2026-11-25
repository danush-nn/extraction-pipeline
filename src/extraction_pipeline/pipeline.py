"""Runs the stages for each page and writes the results.

  1 page image      render.py            blank pages logged, not dropped; a turned page is made upright (angle from PaddleOCR)
  2 page reader     readers/page_reader  Qwen writes out the page (streamed); a page it cannot read whole is split between rows
  3 coverage check  coverage.py          PaddleOCR reads the page at the same time; words and numbers that are not in the
                                         text: that area is read again, then flagged
  4 questions       questions.py         one question for each number, date and amount, without the value
  5 value reader    readers/value_reader Clairic answers each question from the image
  6 compare         compare.py           same: accepted; different or no answer: to the decision step
  8 decision step   decide.py            rules, then Clef on an enlarged crop; not decided: flagged
  9 code checks     checks.py            amounts in figures and words, PAN and TAN, dates
  page check        pagecheck.py         printed page numbers in order across the run
Each stage of a page is timed (pages/NNNN.values.json, "timings").
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import re
import tempfile
import threading
import time
import traceback
from dataclasses import asdict, dataclass, field

from . import checks, compare, coverage, decide, output, pagecheck, questions, render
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
    ocr: coverage.OcrPool | None = None
    values: bool = True
    stop: threading.Event = field(default_factory=threading.Event)
    images: dict = field(default_factory=dict)      # page -> the upright page image, for crops after all pages are read


def _usage_from(reply) -> Usage:
    u = reply.usage or {}
    return Usage(page_reader_in=int(u.get("prompt_tokens") or 0), page_reader_out=int(u.get("completion_tokens") or 0),
                 seconds=reply.seconds)


def _read_part(ctx: Context, page: int, png: str, crop: tuple[int, int, int, int], name: str, depth: int,
               r: PageResult) -> list | None:
    """Read one part of the upright page image; if it cannot be read completely, split it in two and read
    each (up to page_split_max_depth levels). Blocks carry the name of their part ("1", "1.2", ...)."""
    s = ctx.settings
    part_png = render.crop_png(png, crop, os.path.join(ctx.work_dir, f"p{page:05d}_part{name}.png"))
    try:
        b, rep = page_reader.read(ctx.client, s, part_png, part=True)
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
    return _split(ctx, page, png, crop, name, depth + 1, r)


def _split(ctx: Context, page: int, png: str, crop: tuple[int, int, int, int], name: str, depth: int,
           r: PageResult) -> list | None:
    """Cut the part into a top and a bottom half with an overlap. The image is upright, so the cut is
    between rows and never across the columns of a table."""
    x, y, w, h = crop
    mid, ov = h // 2, int(h * ctx.settings.halves_overlap)
    blocks = []
    for k, part in enumerate(((x, y, w, mid + ov), (x, y + mid - ov, w, h - (mid - ov))), start=1):
        b = _read_part(ctx, page, png, part, f"{name}.{k}" if name else str(k), depth, r)
        if b is None:
            return None
        blocks += b
    return blocks


def _read_page(ctx: Context, page: int, png: str, r: PageResult) -> list | None:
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
    W, H = render.image_size(png)
    return _split(ctx, page, png, (0, 0, W, H), "", 1, r)


def _upright(ctx: Context, page: int, png: str, r: PageResult) -> tuple[str, int]:
    """The page image turned upright, and the angle found. The turn is kept only when the angle model
    then finds the turned image upright; if not, the page is read as it is."""
    try:
        angle = ctx.ocr.angle(png)
        if not angle:
            return png, 0
        turned = render.rotate_png(png, angle, os.path.join(ctx.work_dir, f"p{page:05d}_upright.png"))
        confirmed = ctx.ocr.angle(turned) == 0
    except Exception as e:  # PaddleOCR raises many types; the page is then read as it is
        r.notes.append(f"page angle not found ({type(e).__name__}); page read as it is")
        return png, 0
    if not confirmed:
        r.notes.append(f"page angle {angle} found but not confirmed; page read as it is")
        return png, 0
    r.notes.append(f"page turned {angle} degrees: made upright before reading")
    return turned, angle


def _in_text(item: str, found_words: set[str], found_runs: set[str]) -> bool:
    return item in found_words or item in found_runs or (item.isdigit() and any(item in run for run in found_runs))


def _coverage(ctx: Context, page: int, dpi: int, png: str, angle: int, lines_future, r: PageResult):
    """Compare the OCR lines with the page text; read each missing area again. Returns (lines, comparison),
    or (None, None) when the OCR failed."""
    s = ctx.settings
    try:
        lines = lines_future.result()
    except Exception as e:  # PaddleOCR raises many types; the page text is kept and the gap is reported
        r.findings.append(Finding(page, "coverage_check_failed", f"{type(e).__name__}: {str(e)[:200]}"))
        r.coverage = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
        return None, None
    cmp_ = coverage.compare_with_page_text(lines, pagecheck.text_of(r.blocks), s)
    r.coverage = {"angle": angle, "detection_model": s.ocr_detection_model, "recognition_model": s.ocr_recognition_model,
                  "dpi": dpi, "min_confidence": s.ocr_min_confidence, "number_min_confidence": s.ocr_number_min_confidence,
                  "words_checked": coverage.checked_words(lines, s), "missing_before_reread": [w for w, _ in cmp_.missing],
                  "recovered": [], "still_missing": [],
                  "differing": [{"ocr": o, "page_text": p, "line": l.text, "box": list(l.box)} for o, p, l in cmp_.differing],
                  "lines": [{"text": l.text, "score": round(l.score, 3), "box": list(l.box)} for l in lines]}
    regions = coverage.regions(cmp_.missing, s.ocr_box_margin_px, render.image_size(png), s.coverage_max_regions)

    def reread(k_region):
        k, (crop, ws) = k_region
        crop_file = render.crop_png(png, crop, os.path.join(ctx.work_dir, f"p{page:05d}_cov{k}.png"))
        try:
            b, rep = page_reader.read(ctx.client, s, crop_file, part=True)
        except QuotaExceeded:
            raise
        except WorkersAIError:
            return crop, ws, None, None
        return crop, ws, b, rep

    if regions:
        with cf.ThreadPoolExecutor(min(len(regions), s.coverage_reread_parallel)) as ex:
            reads = list(ex.map(reread, enumerate(regions)))
        for crop, ws, b, rep in reads:
            if rep is not None:
                r.usage.add(_usage_from(rep))
            text = pagecheck.text_of(b)
            found_words, found_runs = set(coverage.words(text)), set(coverage.digit_runs(text))
            got = [w for w in ws if _in_text(w, found_words, found_runs)]
            still = [w for w in ws if w not in got]
            if b and got:
                r.blocks.append({"type": "recovered", "text": text, "box": list(crop)})
            r.coverage["recovered"] += got
            r.coverage["still_missing"] += still
            if still:
                r.findings.append(Finding(page, "text_not_in_output",
                                          f"OCR word(s) not in the page text after a second read: {', '.join(still[:10])}",
                                          f"area x={crop[0]} y={crop[1]} w={crop[2]} h={crop[3]} on the upright page at {dpi} dpi"))
    return lines, cmp_


def _value_reader_image(ctx: Context, page: int, png: str, r: PageResult) -> str:
    """The page image within Clairic's limits: longer side at most value_reader_max_side_px, file at most
    value_reader_max_image_bytes. A smaller copy is made only when the page image is over a limit."""
    s = ctx.settings
    scale = min(1.0, s.value_reader_max_side_px / max(render.image_size(png)))
    if scale == 1.0 and os.path.getsize(png) <= s.value_reader_max_image_bytes:
        return png
    if scale == 1.0:
        scale = s.value_reader_scale_step
    while scale >= s.value_reader_min_scale:
        small = render.scale_png(png, scale, os.path.join(ctx.work_dir, f"p{page:05d}_v{int(scale * 100)}.png"))
        if os.path.getsize(small) <= s.value_reader_max_image_bytes:
            r.notes.append(f"page image sent to the value reader at {int(scale * 100)}% of its size (size limit)")
            return small
        scale *= s.value_reader_scale_step
    return png


def _values(ctx: Context, page: int, png: str, r: PageResult) -> None:
    groups, illegible = questions.make_questions(r.blocks, ctx.settings)
    for qid, where, span in illegible:
        r.values.append(ValueResult(page, qid, "illegible", where, span, None, "illegible"))
    if not groups:
        return
    png = _value_reader_image(ctx, page, png, r)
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
    t0 = time.time()
    t = r.timings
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
        t["render"] = time.time() - t0
        angle, lines, cmp_ = 0, None, None
        if ctx.ocr:
            t1 = time.time()
            png, angle = _upright(ctx, page, png, r)
            t["angle"] = time.time() - t1
        ctx.images[page] = png
        lines_future = ctx.ocr.submit_lines(png) if ctx.ocr else None     # the OCR reads while the page reader writes
        t1 = time.time()
        blocks = _read_page(ctx, page, png, r)
        t["page_reader"] = time.time() - t1
        if blocks is None:
            r.status = "failed"
            return r
        r.blocks = blocks
        if lines_future is not None:
            t1 = time.time()
            lines, cmp_ = _coverage(ctx, page, dpi, png, angle, lines_future, r)
            t["coverage"] = time.time() - t1
        if ctx.values:
            t1 = time.time()
            _values(ctx, page, png, r)
            t["value_reader"] = time.time() - t1
            t1 = time.time()
            decide.decide_page(ctx.client, s, page, png, ctx.work_dir, lines, cmp_, r)
            t["decision"] = time.time() - t1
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
    finally:
        t["total"] = time.time() - t0
        r.timings = {k: round(v, 1) for k, v in t.items()}
    return r


def save_page(out_dir: str, r: PageResult) -> None:
    output.write_page(out_dir, r)
    if r.coverage:
        json.dump(dict(page=r.page, **r.coverage), open(os.path.join(out_dir, "pages", f"{r.page:04d}.ocr.json"), "w"),
                  ensure_ascii=False, indent=1)
    json.dump({"values": [v.to_dict() for v in r.values], "findings": [f.to_dict() for f in r.findings],
               "usage": asdict(r.usage), "timings": r.timings},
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
                      usage=Usage(**v["usage"]), coverage=ocr, timings=v.get("timings") or {})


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
                  "decision": "run" if use_values else "off"}
        ocr = None
        started = time.time()
        if use_coverage:
            try:
                ocr = coverage.OcrPool(settings)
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
                for n, done in enumerate(cf.as_completed([ex.submit(process_page, ctx, p) for p in todo]), start=1):
                    r = done.result()
                    results[r.page] = r
                    save_page(out_dir, r)
                    ok = sum(v.final for v in r.values)
                    log(f"[{n}/{len(todo)}] page {r.page}: {r.status}; values {ok}/{len(r.values)} accepted or decided; "
                        f"findings {len(r.findings)}; {r.timings.get('total', 0):.0f} s"
                        + (f"; {r.notes[-1]}" if r.notes else ""))
            ordered = [results[p] for p in sorted(results)]
            if use_values and decide.repeated_values(client, settings, ordered, ctx.images, work):
                for r in ordered:
                    save_page(out_dir, r)
        run_findings = pagecheck.gaps({r.page: r.label for r in ordered if r.status == "read"})
        return output.write_run(out_dir, ordered, run_findings, settings, stages, stopped_on_quota=ctx.stop.is_set(),
                                wall_seconds=time.time() - started, pages_read_now=len(todo))
    finally:
        if ocr:
            ocr.close()
        os.remove(lock)
