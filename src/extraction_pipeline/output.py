"""Write the results: one JSON and one Markdown file for each page, all values, the flagged list, a summary."""
from __future__ import annotations

import json
import os

from .config import Settings, price
from .models import Block, PageResult, Usage


def to_markdown(blocks: list[Block]) -> str:
    out = []
    for b in blocks or []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "table":
            rows = b.get("rows") or []
            for i, r in enumerate(rows):
                out.append("| " + " | ".join(str(c or "").replace("\n", " ").replace("|", "\\|") for c in r) + " |")
                if i == 0:
                    out.append("|" + "---|" * len(r))
            out.append("")
        elif b.get("type") == "heading":
            out += ["## " + str(b.get("text", "")), ""]
        else:
            out += [str(b.get("text", "")), ""]
    return "\n".join(out)


def write_page(out_dir: str, r: PageResult) -> None:
    d = os.path.join(out_dir, "pages")
    os.makedirs(d, exist_ok=True)
    json.dump({"page": r.page, "status": r.status, "label": r.label, "notes": r.notes, "blocks": r.blocks},
              open(os.path.join(d, f"{r.page:04d}.json"), "w"), ensure_ascii=False, indent=1)
    open(os.path.join(d, f"{r.page:04d}.md"), "w").write(to_markdown(r.blocks))


def cost(u: Usage, s: Settings) -> float:
    return (u.page_reader_in * price(s.page_reader_model, "input") + u.page_reader_out * price(s.page_reader_model, "output")
            + u.value_reader_in * price(s.value_reader_model, "input") + u.decision_in * price(s.decision_model, "input")) / 1e6


def write_run(out_dir: str, results: list[PageResult], run_findings: list, settings: Settings, stages: dict,
              stopped_on_quota: bool = False, wall_seconds: float = 0.0, pages_read_now: int = 0) -> dict:
    values = [v for r in results for v in r.values]
    findings = [f for r in results for f in r.findings] + run_findings
    flagged = [v for v in values if not v.final]
    with open(os.path.join(out_dir, "values.jsonl"), "w") as fh:
        for v in values:
            fh.write(json.dumps(v.to_dict(), ensure_ascii=False) + "\n")
    with open(os.path.join(out_dir, "flagged.jsonl"), "w") as fh:
        for v in flagged:
            fh.write(json.dumps({"type": "value", **v.to_dict()}, ensure_ascii=False) + "\n")
        for f in findings:
            fh.write(json.dumps({"type": "finding", **f.to_dict()}, ensure_ascii=False) + "\n")
    total = Usage()
    for r in results:
        total.add(r.usage)
    by_status: dict[str, int] = {}
    for v in values:
        by_status[v.status] = by_status.get(v.status, 0) + 1
    summary = {
        "pages": len(results),
        "pages_by_status": {s: sum(1 for r in results if r.status == s) for s in ("read", "blank", "failed")},
        "values": len(values), "values_by_status": by_status,
        "values_accepted": by_status.get("accepted", 0), "values_decided": by_status.get("decided", 0),
        "values_flagged": len(flagged),
        "findings": len(findings), "findings_by_kind": _count(f.kind for f in findings),
        "stages": stages,
        "usage": total.__dict__, "cost_usd_estimate": round(cost(total, settings), 4),
        "failed_pages": [{"page": r.page, "notes": r.notes} for r in results if r.status == "failed"],
        "stopped_on_quota": stopped_on_quota,
        "coverage": coverage_totals(results),
        "time": {"wall_seconds": round(wall_seconds, 1), "pages_read_in_this_run": pages_read_now,
                 "pages_a_minute": round(60 * pages_read_now / wall_seconds, 1) if wall_seconds and pages_read_now else None,
                 "stage_seconds": {k: round(sum(r.timings.get(k, 0) for r in results), 1)
                                   for k in ("render", "angle", "page_reader", "coverage", "value_reader", "decision", "total")}},
        "models": {"page_reader": settings.page_reader_model, "value_reader": settings.value_reader_model,
                   "decision": settings.decision_model},
    }
    json.dump(summary, open(os.path.join(out_dir, "summary.json"), "w"), ensure_ascii=False, indent=1)
    return summary


def coverage_totals(results: list[PageResult]) -> dict:
    """Totals of the PaddleOCR check over all pages (details in pages/NNNN.ocr.json)."""
    c = [r.coverage for r in results if r.coverage]
    checked = sum(x.get("words_checked", 0) for x in c)
    before = sum(len(x.get("missing_before_reread", [])) for x in c)
    return {"pages_checked": sum(1 for x in c if "error" not in x), "pages_ocr_failed": sum(1 for x in c if "error" in x),
            "words_checked": checked, "found_in_page_text": checked - before,
            "recovered": sum(len(x.get("recovered", [])) for x in c),
            "still_missing": sum(len(x.get("still_missing", [])) for x in c)}


def _count(items) -> dict:
    out: dict = {}
    for i in items:
        out[i] = out.get(i, 0) + 1
    return out
