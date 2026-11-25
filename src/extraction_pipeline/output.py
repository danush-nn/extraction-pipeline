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
            + u.value_reader_in * price(s.value_reader_model, "input")) / 1e6


def write_run(out_dir: str, results: list[PageResult], run_findings: list, settings: Settings, stages: dict,
              stopped_on_quota: bool = False) -> dict:
    values = [v for r in results for v in r.values]
    findings = [f for r in results for f in r.findings] + run_findings
    flagged = [v for v in values if v.status != "accepted"]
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
        "values_accepted": by_status.get("accepted", 0), "values_flagged": len(flagged),
        "findings": len(findings), "findings_by_kind": _count(f.kind for f in findings),
        "stages": stages,
        "usage": total.__dict__, "cost_usd_estimate": round(cost(total, settings), 4),
        "models": {"page_reader": settings.page_reader_model, "value_reader": settings.value_reader_model},
        "failed_pages": [{"page": r.page, "notes": r.notes} for r in results if r.status == "failed"],
        "stopped_on_quota": stopped_on_quota,
    }
    json.dump(summary, open(os.path.join(out_dir, "summary.json"), "w"), ensure_ascii=False, indent=1)
    return summary


def _count(items) -> dict:
    out: dict = {}
    for i in items:
        out[i] = out.get(i, 0) + 1
    return out
