"""Turn the page reader's text into questions for the value reader, without giving away the values.

Every number, date and amount becomes one question:
  - in a table: "the row that starts with <label>, the column headed <header>";
  - in text: the sentence around it, with the value replaced by ___ and every other digit by #;
  - a lone number (stamp, handwriting): the text just before it.
No field list is needed, so this works on any layout. Wording and limits come from Settings.
"""
from __future__ import annotations

import re

from .config import Settings
from .models import Block, FieldGroup, Question
from .tokens import critical_tokens

NUMBER = re.compile(r"\d[\d,]*(?:[./-]\d+)*")
LETTERS = re.compile(r"[A-Za-zऀ-ॿಀ-೿]")
ILLEGIBLE = "[illegible]"
TEXT_TYPES = ("heading", "text", "mark", "recovered")
VALUE_KINDS = ("num", "date", "fy")


def has_value(cell: str) -> bool:
    return any(k in VALUE_KINDS for k, _ in critical_tokens(cell or ""))


def hide_numbers(text: str) -> str:
    """Every digit shown as #, so a question shows where the numbers are but not what they are. The value
    reader must read each value from the image: a value printed in the question is copied back."""
    return re.sub(r"\d", "#", text)


def _clean(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def _header_rows(rows: list[list[str]], most: int) -> int:
    n = 0
    for r in rows[:most]:
        cells = [c for c in r if str(c or "").strip()]
        if len(cells) >= 2 and not any(has_value(c) for c in cells):
            n += 1
        else:
            break
    return n


def _row_name(row: list[str], n: int) -> str:
    """The words that find the row for the value reader: its first cell with letters, every digit shown as #.
    A row without letters is found by its position."""
    return next((_clean(hide_numbers(c), n) for c in row if LETTERS.search(str(c or ""))), "")


def _label(row: list[str], n: int) -> tuple[str, set[int]]:
    """The leftmost cells that name the row in the output: up to and including the first cell with letters."""
    used, parts = set(), []
    for j, c in enumerate(row):
        c = str(c or "").strip()
        if not c:
            continue
        used.add(j)
        parts.append(c)
        if LETTERS.search(c) or len(parts) == 2:
            break
    return _clean(" | ".join(parts), n), used


def table_questions(bi: int, rows: list[list[str]], s: Settings) -> tuple[list[FieldGroup], list[tuple[str, str, str]]]:
    rows = [[str(c or "") for c in r] for r in rows]
    nh = _header_rows(rows, s.header_rows_max)
    width = max((len(r) for r in rows), default=0)
    headers = [" / ".join(_clean(r[j], s.question_header_chars) for r in rows[:nh] if j < len(r) and r[j].strip())
               for j in range(width)]
    summary = _clean(" · ".join(h for h in headers if h), s.question_summary_chars)
    groups, illegible, seen = [], [], {}
    table = f'the table whose header reads "{summary}"' if summary else f"table number {bi + 1} on the page"
    for ri, row in enumerate(rows[nh:], start=nh):
        questions = []
        label, _ = _label(row, s.question_label_chars)
        name = _row_name(row, s.question_label_chars)
        seen[name] = seen.get(name, 0) + 1
        nth = f" (row {seen[name]} with these words)" if seen[name] > 1 else ""
        where_row = (s.row_by_name.format(name=name, nth=nth) if name
                     else s.row_by_position.format(k=ri - nh + 1, n=len(rows) - nh))
        for ci, cell in enumerate(row):
            if not has_value(cell):        # every value is asked, the cells that name the row too
                continue
            qid, where = f"b{bi}.r{ri}.c{ci}", f"table {bi}, row \"{label}\", column \"{headers[ci] or ci + 1}\""
            if ILLEGIBLE in cell:
                illegible.append((qid, where, cell))
                continue
            last_filled = max(j for j, c in enumerate(row) if c.strip())
            col = (f'in the column headed "{headers[ci]}"' if headers[ci]
                   else "that is the last filled cell of the row" if ci == last_filled
                   else f"in column {ci + 1} counting from the left")
            questions.append(Question(id=qid, field="", prop=f"r{ri}_c{ci}", kind="cell", where=where, expected=cell,
                                      instructions=s.cell_question.format(row=where_row, col=col)))
        # one field for each row: the layout that was measured to work best with Clairic
        groups += _group(f"b{bi}_r{ri}", f"The cells of {where_row} in {table}", questions, s.max_questions_per_field)
    return groups, illegible


def text_questions(bi: int, text: str, s: Settings, anchor: str = "") -> tuple[list[FieldGroup], list[tuple[str, str, str]]]:
    """anchor: the text just before this block, used when the block has no words of its own (a lone number)."""
    questions, illegible = [], []
    w = s.question_context_chars
    if not LETTERS.search(text):
        spans = [m.group() for m in NUMBER.finditer(text) if has_value(m.group())]
        for k, span in enumerate(spans):
            qid, where = f"b{bi}.t{k}", f"text block {bi}: lone number after \"{_clean(anchor[-s.question_anchor_chars:], s.where_chars)}\""
            if ILLEGIBLE in text:
                illegible.append((qid, where, span))
                continue
            after = f' that comes after the text "{_clean(hide_numbers(anchor[-s.question_anchor_chars:]), s.question_label_chars)}" in reading order' if anchor else ""
            nth = f" (number {k + 1} of {len(spans)} in that spot)" if len(spans) > 1 else ""
            questions.append(Question(id=qid, field="", prop=f"t{k}", kind="lone", where=where, expected=span,
                                      instructions=s.lone_number_question.format(after=after, nth=nth)))
        # a lone number (folio, stamp) has no words to find it by: the decision step checks it with the OCR
        groups = _group(f"b{bi}", "A number that stands on its own on the page", questions, s.max_questions_per_field)
        for g in groups:
            g.ask = False
        return groups, illegible
    for k, m in enumerate(NUMBER.finditer(text)):
        span = m.group()
        if not has_value(span):
            continue
        a, b = max(0, m.start() - w), min(len(text), m.end() + w)
        before, after = text[a:m.start()], text[m.end():b]
        half = s.where_chars // 2
        qid, where = f"b{bi}.t{k}", f"text block {bi}: \"{_clean(before[-half:] + span + after[:half], s.where_chars)}\""
        if ILLEGIBLE in before[-s.illegible_near_chars:] + after[:s.illegible_near_chars]:
            illegible.append((qid, where, span))
            continue
        masked = _clean(("…" if a else "") + hide_numbers(before) + "___" + hide_numbers(after) + ("…" if b < len(text) else ""), 2 * w + 20)
        questions.append(Question(id=qid, field="", prop=f"t{k}", kind="text", where=where, expected=span,
                                  instructions=s.text_question.format(masked=masked)))
    return _group(f"b{bi}", f'The text that starts "{_clean(hide_numbers(text), s.question_anchor_chars)}"', questions, s.max_questions_per_field), illegible


def _group(name: str, instructions: str, questions: list[Question], n: int) -> list[FieldGroup]:
    groups = []
    for k in range(0, len(questions), n):
        g = FieldGroup(name=f"{name}_{k // n}", instructions=instructions, questions=questions[k:k + n])
        for q in g.questions:
            q.field = g.name
        groups.append(g)
    return groups


def make_questions(blocks: list[Block], s: Settings) -> tuple[list[FieldGroup], list[tuple[str, str, str]]]:
    """All questions for one page, grouped into fields, and the values the page reader marked [illegible]."""
    groups, illegible, previous = [], [], ""
    for bi, b in enumerate(blocks or []):
        if not isinstance(b, dict):
            continue
        if b.get("type") == "table" and isinstance(b.get("rows"), list):
            g, ill = table_questions(bi, b["rows"], s)
            last_row = next((r for r in reversed(b["rows"]) if any(str(c or "").strip() for c in r)), [])
            text = " ".join(str(c or "") for c in last_row)
        elif b.get("type") in TEXT_TYPES and isinstance(b.get("text"), str):
            g, ill = text_questions(bi, b["text"], s, previous)
            text = b["text"]
        else:
            continue
        groups += g
        illegible += ill
        if LETTERS.search(text):
            previous = text
    return groups, illegible
