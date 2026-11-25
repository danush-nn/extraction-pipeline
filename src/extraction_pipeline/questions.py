"""Turn the page reader's text into questions for the value reader, without giving away the values.

Every number, date and amount becomes one question:
  - in a table: "the row that starts with <label>, the column headed <header>";
  - in text: the sentence around it, with the value replaced by ___.
No field list is needed, so this works on any layout.
"""
from __future__ import annotations

import re

from .models import Block, FieldGroup, Question
from .tokens import critical_tokens

NUMBER = re.compile(r"\d[\d,]*(?:[./-]\d+)*")
LETTERS = re.compile(r"[A-Za-zऀ-ॿಀ-೿]")
ILLEGIBLE = "[illegible]"
TEXT_TYPES = ("heading", "text", "mark", "recovered")
WINDOW = 80


def has_value(cell: str) -> bool:
    return any(k in ("num", "date", "fy") for k, _ in critical_tokens(cell or ""))


def _clean(s: str, n: int = 80) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def _header_rows(rows: list[list[str]]) -> int:
    n = 0
    for r in rows[:3]:
        cells = [c for c in r if str(c or "").strip()]
        if len(cells) >= 2 and not any(has_value(c) for c in cells):
            n += 1
        else:
            break
    return n


def _label(row: list[str]) -> tuple[str, set[int]]:
    """The leftmost cells that name the row: up to and including the first cell with letters."""
    used, parts = set(), []
    for j, c in enumerate(row):
        c = str(c or "").strip()
        if not c:
            continue
        used.add(j)
        parts.append(c)
        if LETTERS.search(c) or len(parts) == 2:
            break
    return _clean(" | ".join(parts), 70), used


def table_questions(bi: int, rows: list[list[str]], max_per_field: int) -> tuple[list[FieldGroup], list[tuple[str, str, str]]]:
    rows = [[str(c or "") for c in r] for r in rows]
    nh = _header_rows(rows)
    width = max((len(r) for r in rows), default=0)
    headers = [" / ".join(_clean(r[j], 40) for r in rows[:nh] if j < len(r) and r[j].strip()) for j in range(width)]
    summary = _clean(" · ".join(h for h in headers if h), 90)
    questions, illegible, seen = [], [], {}
    for ri, row in enumerate(rows[nh:], start=nh):
        label, used = _label(row)
        seen[label] = seen.get(label, 0) + 1
        nth = f" (row {seen[label]} that starts this way)" if seen[label] > 1 else ""
        for ci, cell in enumerate(row):
            if ci in used or not has_value(cell):
                continue
            qid, where = f"b{bi}.r{ri}.c{ci}", f"table {bi}, row \"{label}\", column \"{headers[ci] or ci + 1}\""
            if ILLEGIBLE in cell:
                illegible.append((qid, where, cell))
                continue
            last_filled = max(j for j, c in enumerate(row) if c.strip())
            col = (f'in the column headed "{headers[ci]}"' if headers[ci]
                   else "that is the last filled cell of the row" if ci == last_filled
                   else f"in column {ci + 1} counting from the left")
            questions.append(Question(
                id=qid, field="", prop=f"r{ri}_c{ci}", kind="cell", where=where, expected=cell,
                instructions=(f'In the table row that starts with "{label}"{nth}, the cell {col}. '
                              "Copy it exactly as printed, with ₹, units and punctuation. Null if the cell is empty.")))
    return _group(f"b{bi}", f'The table whose header reads "{summary}"' if summary else f"Table number {bi + 1} on the page",
                  questions, max_per_field), illegible


def text_questions(bi: int, text: str, max_per_field: int, anchor: str = "") -> tuple[list[FieldGroup], list[tuple[str, str, str]]]:
    """anchor: the text just before this block, used when the block has no words of its own (a lone number)."""
    questions, illegible = [], []
    if not LETTERS.search(text):
        spans = [m.group() for m in NUMBER.finditer(text) if has_value(m.group())]
        if not spans:
            return [], []
        qs = []
        for k, span in enumerate(spans):
            qid, where = f"b{bi}.t{k}", f"text block {bi}: lone number after \"{_clean(anchor[-40:], 50)}\""
            if ILLEGIBLE in text:
                illegible.append((qid, where, span))
                continue
            after = f' that comes after the text "{_clean(anchor[-60:], 70)}" in reading order' if anchor else ""
            nth = f" (number {k + 1} of {len(spans)} in that spot)" if len(spans) > 1 else ""
            qs.append(Question(
                id=qid, field="", prop=f"t{k}", kind="text", where=where, expected=span,
                instructions=(f"The number that stands on its own (a stamp, handwriting or page number, not in a sentence "
                              f"or table){after}{nth}. Copy it exactly as printed.")))
        return _group(f"b{bi}", "A number that stands on its own on the page", qs, max_per_field), illegible
    for k, m in enumerate(NUMBER.finditer(text)):
        span = m.group()
        if not has_value(span):
            continue
        a, b = max(0, m.start() - WINDOW), min(len(text), m.end() + WINDOW)
        before, after = text[a:m.start()], text[m.end():b]
        qid, where = f"b{bi}.t{k}", f"text block {bi}: \"{_clean(before[-40:] + span + after[:40], 90)}\""
        if ILLEGIBLE in before[-15:] + after[:15]:
            illegible.append((qid, where, span))
            continue
        masked = _clean(("…" if a else "") + before + "___" + after + ("…" if b < len(text) else ""), 2 * WINDOW + 20)
        questions.append(Question(
            id=qid, field="", prop=f"t{k}", kind="text", where=where, expected=span,
            instructions=f'In the text "{masked}", what is printed in place of ___? Copy it exactly as printed.'))
    return _group(f"b{bi}", f'The text that starts "{_clean(text, 60)}"', questions, max_per_field), illegible


def _group(name: str, instructions: str, questions: list[Question], n: int) -> list[FieldGroup]:
    groups = []
    for k in range(0, len(questions), n):
        g = FieldGroup(name=f"{name}_{k // n}", instructions=instructions, questions=questions[k:k + n])
        for q in g.questions:
            q.field = g.name
        groups.append(g)
    return groups


def make_questions(blocks: list[Block], max_per_field: int = 20) -> tuple[list[FieldGroup], list[tuple[str, str, str]]]:
    """All questions for one page, grouped into fields, and the values the page reader marked [illegible]."""
    groups, illegible, previous = [], [], ""
    for bi, b in enumerate(blocks or []):
        if not isinstance(b, dict):
            continue
        if b.get("type") == "table" and isinstance(b.get("rows"), list):
            g, ill = table_questions(bi, b["rows"], max_per_field)
            last_row = next((r for r in reversed(b["rows"]) if any(str(c or "").strip() for c in r)), [])
            text = " ".join(str(c or "") for c in last_row)
        elif b.get("type") in TEXT_TYPES and isinstance(b.get("text"), str):
            g, ill = text_questions(bi, b["text"], max_per_field, previous)
            text = b["text"]
        else:
            continue
        groups += g
        illegible += ill
        if LETTERS.search(text):
            previous = text
    return groups, illegible
