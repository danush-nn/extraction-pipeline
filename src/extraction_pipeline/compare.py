"""Compare the page reader's value with the value reader's answer, on critical tokens only."""
from __future__ import annotations

from .tokens import critical_tokens


def compare(page_value: str, value_reader: str | None) -> str:
    """accepted: the critical tokens are equal. no_answer: the value reader gave nothing. different: otherwise."""
    if value_reader is None or not str(value_reader).strip():
        return "no_answer"
    return "accepted" if critical_tokens(page_value) == critical_tokens(str(value_reader)) else "different"
