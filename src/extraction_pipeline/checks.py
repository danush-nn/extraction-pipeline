"""Code checks that run on the page text. A failed check flags the values involved; it never changes them.
The PAN, TAN and number-word rules below are fixed definitions; tolerances come from Settings.

  - amount in figures = amount in words (Indian numbering: thousand, lakh, crore)
  - PAN and TAN have the right format
  - dates are real calendar dates
"""
from __future__ import annotations

import datetime as dt
import re

from .config import Settings
from .models import Finding

UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                    "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
SCALES = {"thousand": 10**3, "lakh": 10**5, "lakhs": 10**5, "lac": 10**5, "lacs": 10**5,
          "crore": 10**7, "crores": 10**7, "million": 10**6, "billion": 10**9}
FILLER = {"rupees", "rupee", "rs", "inr", "only", "and"}


def _words_value(words: list[str]) -> int | None:
    total = current = 0
    seen = False
    for w in words:
        if w in FILLER:
            continue
        if w in UNITS:
            current += UNITS[w]
        elif w in TENS:
            current += TENS[w]
        elif w == "hundred":
            current = (current or 1) * 100
        elif w in SCALES:
            total += (current or 1) * SCALES[w]
            current = 0
        else:
            return None
        seen = True
    return total + current if seen else None


def words_to_amount(text: str) -> float | None:
    """'Thirteen Crore Sixty Four lakh Fifty Nine thousand and Thirty three only' -> 136459033.
    'Twelve thousand and fifty paise' style paise is supported. None if a word is not a number word."""
    words = re.findall(r"[a-z]+", text.lower())
    if "paise" in words:
        i = words.index("paise")
        j = max((k for k, w in enumerate(words[:i]) if w == "and"), default=-1)
        rupees, paise = _words_value(words[:j] if j >= 0 else []), _words_value(words[j + 1:i])
        if paise is None:
            return None
        return (rupees or 0) + paise / 100
    v = _words_value(words)
    return float(v) if v is not None else None


AMOUNT = re.compile(r"(?:Rs\.?|₹|INR)\s*([\d,]+(?:\.\d{1,2})?)\s*(?:/-)?\s*\(\s*(?:Rupees|Rs\.?|INR)\s+([A-Za-z ,\-]+?)\s*\)", re.I)
PAN = re.compile(r"\b(?i:PAN)\b(?:\s*(?i:No\.?|Number))?\s*[:\-]?\s*([A-Za-z0-9]{10})\b")
TAN = re.compile(r"\b(?i:TAN)\b(?:\s*(?i:No\.?|Number))?\s*[:\-]?\s*([A-Za-z0-9]{10})\b")
PAN_OK = re.compile(r"^[A-Z]{5}\d{4}[A-Z]$")
TAN_OK = re.compile(r"^[A-Z]{4}\d{5}[A-Z]$")
DATE = re.compile(r"(?<![\d.])(\d{1,2})([./-])(\d{1,2})\2(\d{4}|\d{2})(?![\d.])")


def amount_checks(page: int, text: str, tolerance: float) -> list[tuple[Finding, str]]:
    """(finding, figure digits) for each amount written in figures and in words that do not match."""
    out = []
    for m in AMOUNT.finditer(text):
        figure = float(m.group(1).replace(",", ""))
        words = words_to_amount(m.group(2))
        if words is None or abs(words - figure) < tolerance:
            continue
        out.append((Finding(page, "amount_words_mismatch",
                            f"figures {m.group(1)} = {figure:,.2f}, words = {words:,.2f}", m.group(0)[:200]),
                    re.sub(r"\D", "", m.group(1).split(".")[0])))
    return out


def code_format_checks(page: int, text: str) -> list[Finding]:
    out = []
    for name, rx, ok in (("PAN", PAN, PAN_OK), ("TAN", TAN, TAN_OK)):
        for m in rx.finditer(text):
            if not ok.match(m.group(1)):
                out.append(Finding(page, f"{name.lower()}_format", f"{name} {m.group(1)} does not have the {name} format", m.group(0)))
    return out


def date_checks(page: int, text: str, pivot: int) -> list[Finding]:
    out = []
    for m in DATE.finditer(text):
        d, sep, mth, y = int(m.group(1)), m.group(2), int(m.group(3)), m.group(4)
        if sep == "." and len(y) == 2:      # "2.1.12" is more often a clause number than a date
            continue
        year = int(y) if len(y) == 4 else (2000 + int(y) if int(y) < pivot else 1900 + int(y))
        try:
            dt.date(year, mth, d)
        except ValueError:
            out.append(Finding(page, "invalid_date", f"{m.group(0)} is not a calendar date", m.group(0)))
    return out


def run_checks(page: int, text: str, s: Settings) -> tuple[list[Finding], set[str]]:
    """All findings for a page, and the digit strings of amounts whose words do not match."""
    amounts = amount_checks(page, text, s.amount_tolerance)
    findings = [f for f, _ in amounts] + code_format_checks(page, text) + date_checks(page, text, s.two_digit_year_pivot)
    return findings, {d for _, d in amounts}
