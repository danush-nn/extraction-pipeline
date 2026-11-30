"""Command line.

  extraction-pipeline extract FILE.pdf [--pages 1-5,9] [--truth DIR] [--fresh]    (also: python3 extract.py FILE.pdf)
  extraction-pipeline run FILE.pdf --out OUT_DIR [--pages 1-5,9] [--no-coverage] [--no-values] [--resume]
  extraction-pipeline score OUT_DIR --truth VERIFIED_PAGES_DIR
  extraction-pipeline check [--no-ocr]

Credentials come from the environment or from a .env file (see .env.example).
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import re

from . import pipeline, readiness, render, score
from .cloudflare import WorkersAI
from .config import REPO_ROOT, Settings, credentials


def parse_pages(spec: str | None) -> list[int] | None:
    if not spec:
        return None
    out = []
    for part in spec.split(","):
        a, _, b = part.strip().partition("-")
        out += list(range(int(a), int(b) + 1)) if b else [int(a)]
    return sorted(set(out))


def default_out(pdf: str, settings: Settings) -> str:
    """runs/<file name without extension>, with characters that are awkward in a shell replaced."""
    name = re.sub(r"[^A-Za-z0-9._]+", "-", os.path.splitext(os.path.basename(pdf))[0]).strip("-.") or "document"
    return os.path.join(REPO_ROOT, settings.runs_dir, name)


def report(summary: dict, out: str, score_total: dict | None = None) -> str:
    """The short report printed at the end of `extract`."""
    p, v = summary["pages_by_status"], summary["values_by_status"]
    lines = [
        "",
        f"Pages     {summary['pages']}: {p['read']} read, {p['blank']} blank, {p['failed']} failed",
        f"Values    {summary['values']}: {summary['values_accepted']} accepted, {summary['values_decided']} decided, "
        f"{summary['values_flagged']} flagged"
        + (f" ({', '.join(f'{k} {n}' for k, n in sorted(v.items()) if k not in ('accepted', 'decided'))})" if summary["values_flagged"] else ""),
        f"Findings  {summary['findings']}" + (f": {', '.join(f'{k} {n}' for k, n in summary['findings_by_kind'].items())}"
                                              if summary["findings"] else ""),
        f"Cost      ${summary['cost_usd_estimate']:.2f}",
    ]
    tm = summary.get("time") or {}
    if tm.get("pages_a_minute"):
        lines.append(f"Time      {tm['wall_seconds'] / 60:.1f} minutes for {tm['pages_read_in_this_run']} pages: {tm['pages_a_minute']} pages a minute")
    cov = summary.get("coverage") or {}
    if summary["stages"].get("coverage") != "run":
        lines.append(f"Warning   coverage check {summary['stages']['coverage']}")
    elif cov:
        lines.append(f"OCR check {cov['words_checked']:,} words checked on {cov['pages_checked']} pages: "
                     f"{cov['found_in_page_text']:,} in the page text, {cov['recovered']} recovered, "
                     f"{cov['still_missing']} still missing (flagged)"
                     + (f"; OCR failed on {cov['pages_ocr_failed']} page(s)" if cov["pages_ocr_failed"] else ""))
    if score_total:
        lines += [f"Accuracy  accepted values that differ from the verified pages: {score_total['accepted_not_in_truth']} "
                  f"of {score_total['values_accepted']} (list in score.json); stamps and folios not in the verified "
                  f"text: {score_total['accepted_marks_not_in_truth']}",
                  f"Coverage  verified numbers found: {score_total['numbers_found']:,} of {score_total['truth_numbers']:,} "
                  f"({score_total['numbers_found_pct']}%); words found: {score_total['words_found_pct']}%"]
    lines += [f"Output    {out}",
              "          flagged.jsonl   what a person must check",
              "          pages/NNNN.md   the text of each page",
              "          pages/NNNN.ocr.json  what Mistral OCR read, and what it found missing",
              "          summary.json    all counts" + ("; score.json  accuracy details" if score_total else "")]
    if p["failed"]:
        lines.append("Not done  some pages failed: run the same command again to read them")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="extraction-pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract", help="extract a PDF: one command, continues an earlier run, prints a report")
    e.add_argument("pdf")
    e.add_argument("--pages", help="for example 1-5,9 (default: every page)")
    e.add_argument("--truth", help="folder of verified pages NNNN.json: also score accuracy and data loss")
    e.add_argument("--name", help="name of the run: results go to runs/NAME (default: the file name)")
    e.add_argument("--out", help="output folder (overrides --name)")
    e.add_argument("--fresh", action="store_true", help="start again instead of continuing an earlier run")
    r = sub.add_parser("run", help="extract a PDF")
    r.add_argument("pdf")
    r.add_argument("--out", required=True)
    r.add_argument("--pages", help="for example 1-5,9 (default: every page)")
    r.add_argument("--workers", type=int)
    r.add_argument("--no-coverage", action="store_true", help="skip the Mistral OCR coverage check")
    r.add_argument("--no-values", action="store_true", help="skip the Clairic value check")
    r.add_argument("--resume", action="store_true", help="keep pages already read in OUT; read the rest")
    s = sub.add_parser("score", help="score a run against verified page transcriptions")
    s.add_argument("out")
    s.add_argument("--truth", required=True)
    c = sub.add_parser("check", help="check that credentials, Cloudflare models, Poppler and Mistral OCR are ready")
    c.add_argument("--no-ocr", action="store_true", help="skip the Mistral OCR call")
    a = ap.parse_args(argv)

    if a.cmd == "check":
        results = readiness.run_checks(Settings(), include_ocr=not a.no_ocr)
        for name, ok, detail in results:
            print(f"{'ready  ' if ok else 'NOT OK '} {name}: {detail}")
        ready = all(ok for _, ok, _ in results)
        print("READY" if ready else "NOT READY")
        return 0 if ready else 1

    if a.cmd == "extract":
        settings = Settings()
        if not os.path.isfile(a.pdf):
            raise SystemExit(f"file not found: {a.pdf}")
        out = a.out or (os.path.join(REPO_ROOT, settings.runs_dir, a.name) if a.name else default_out(a.pdf, settings))
        resume = not a.fresh and os.path.isdir(os.path.join(out, "pages"))
        print(f"{'Continuing' if resume else 'Starting'}: {a.pdf} -> {out}")
        client = WorkersAI(credentials(), settings)
        try:
            summary = pipeline.run(a.pdf, out, parse_pages(a.pages), settings, client, resume=resume)
            for _ in range(settings.extract_retry_passes):
                if not summary["failed_pages"] or summary["stopped_on_quota"]:
                    break
                print(f"Reading {len(summary['failed_pages'])} failed page(s) again")
                summary = pipeline.run(a.pdf, out, parse_pages(a.pages), settings, client, resume=True)
        except (render.UnreadablePdf, pipeline.RunLocked, ValueError) as e:
            print(f"Not started: {e}")
            return 2
        print(report(summary, out, score.score(out, a.truth) if a.truth else None))
        return 0 if not summary["failed_pages"] else 1

    if a.cmd == "score":
        print(json.dumps(score.score(a.out, a.truth), indent=1))
        return 0
    settings = Settings()
    if a.workers:
        settings = dataclasses.replace(settings, workers=a.workers)
    summary = pipeline.run(a.pdf, a.out, parse_pages(a.pages), settings, WorkersAI(credentials(), settings),
                           use_coverage=not a.no_coverage, use_values=not a.no_values, resume=a.resume)
    print(json.dumps({k: summary[k] for k in ("pages", "pages_by_status", "values", "values_accepted", "values_flagged",
                                              "findings_by_kind", "stages", "cost_usd_estimate")}, indent=1))
    return 0 if not summary["failed_pages"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
