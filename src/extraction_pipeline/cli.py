"""Command line.

  extraction-pipeline run FILE.pdf --out OUT_DIR [--pages 1-5,9] [--no-coverage] [--no-values] [--resume]
  extraction-pipeline score OUT_DIR --truth VERIFIED_PAGES_DIR
  extraction-pipeline check [--no-ocr]

Credentials come from the environment or from a .env file (see .env.example).
"""
from __future__ import annotations

import argparse
import dataclasses
import json

from . import pipeline, readiness, score
from .cloudflare import WorkersAI
from .config import Settings, credentials


def parse_pages(spec: str | None) -> list[int] | None:
    if not spec:
        return None
    out = []
    for part in spec.split(","):
        a, _, b = part.strip().partition("-")
        out += list(range(int(a), int(b) + 1)) if b else [int(a)]
    return sorted(set(out))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="extraction-pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="extract a PDF")
    r.add_argument("pdf")
    r.add_argument("--out", required=True)
    r.add_argument("--pages", help="for example 1-5,9 (default: every page)")
    r.add_argument("--workers", type=int)
    r.add_argument("--no-coverage", action="store_true", help="skip the PaddleOCR coverage check")
    r.add_argument("--no-values", action="store_true", help="skip the Clairic value check")
    r.add_argument("--resume", action="store_true", help="keep pages already read in OUT; read the rest")
    s = sub.add_parser("score", help="score a run against verified page transcriptions")
    s.add_argument("out")
    s.add_argument("--truth", required=True)
    c = sub.add_parser("check", help="check that credentials, Cloudflare models, Poppler and PaddleOCR are ready")
    c.add_argument("--no-ocr", action="store_true", help="skip loading PaddleOCR")
    a = ap.parse_args(argv)

    if a.cmd == "check":
        results = readiness.run_checks(Settings(), include_ocr=not a.no_ocr)
        for name, ok, detail in results:
            print(f"{'ready  ' if ok else 'NOT OK '} {name}: {detail}")
        ready = all(ok for _, ok, _ in results)
        print("READY" if ready else "NOT READY")
        return 0 if ready else 1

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
