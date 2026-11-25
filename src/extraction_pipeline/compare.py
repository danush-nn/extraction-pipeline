"""Compare the page reader's value with the value reader's answer."""
from __future__ import annotations

import re

from .tokens import critical_tokens

OTHER_KINDS = ("unit", "scale", "pct", "pol", "pm")


def digits(value: str | None) -> str:
    return re.sub(r"\D", "", str(value or ""))


def compare(page_value: str, value_reader: str | None) -> str:
    """accepted: the two readings are the same value. no_answer: the value reader gave nothing.
    different: otherwise.

    The same value means: equal critical tokens; or equal but for the currency sign (the sign is taken
    from the page reader); or the same digits with the same units and scale ("8 03 35 200.00" and
    "8.0335.200.00" are one number written two ways)."""
    if value_reader is None or not str(value_reader).strip():
        return "no_answer"
    a, b = critical_tokens(page_value), critical_tokens(str(value_reader))
    if a == b or [t for t in a if t[0] != "cur"] == [t for t in b if t[0] != "cur"]:
        return "accepted"
    other = lambda toks: sorted(t for t in toks if t[0] in OTHER_KINDS)
    if digits(page_value) and digits(page_value) == digits(value_reader) and other(a) == other(b):
        return "accepted"
    return "different"
