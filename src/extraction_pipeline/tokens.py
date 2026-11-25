"""Critical tokens: the parts of a text that carry legal weight.

Two readings of a value agree only if their critical tokens are equal. Kinds: date, fy (financial
year), ref (clause, schedule or page reference), num, pm (plus or minus), cur (currency), scale
(lakh, crore), unit, pct, pol (words that change meaning, such as "not" or "shall").

Taken unchanged from the Ferrock extraction test kit (scripts/reconcile.py, 24 November 2026).
"""
import re
import unicodedata
from decimal import Decimal, InvalidOperation

DEV = str.maketrans("०१२३४५६७८९", "0123456789")
CUR_RE = re.compile(r"₹|`|(?<![a-z])(?:rs\.?|inr)(?![a-z])")
SCALE_RE = re.compile(r"(?<![a-z])(lakhs?|lacs?|crores?|thousands?|millions?|billions?)(?![a-z])")
UNIT_RE = re.compile(r"(?<![a-z])(months?|days?|weeks?|years?|hrs|hours?|minutes?|nos|sqm|sq\.\s?m|cum|cu\.\s?m|rmt|rm|kgs?|mt|tonnes?|litres?|mm|cm|km|kv|kva|kw|hz|tr|cfm)(?![a-z])")
UNIT1_RE = re.compile(r"(?<=\d)\s?(m|a|v)(?![a-z])")                 # single-letter units count only right after a number
PCT_RE = re.compile(r"%|(?<![a-z])per\s?cent(?![a-z])|(?<![a-z])percent(?![a-z])")
POLARITY = ["not", "nor", "never", "none", "neither", "except", "excluding", "excluded", "exclusive", "unless", "provided that",
            "subject to", "notwithstanding", "deleted", "renumbered", "omitted", "only", "shall", "may", "must", "minimum", "maximum",
            "at least", "at most", "not less than", "not more than", "not exceeding", "upto", "up to", "before", "after", "within",
            "inclusive", "including", "whichever is earlier", "whichever is later", "whichever is less", "whichever is more", "nil"]
POL_RE = re.compile(r"(?<![a-z])(" + "|".join(sorted((re.escape(p) for p in POLARITY), key=len, reverse=True)) + r")(?![a-z])|(?<![a-z])no(?![a-z])(?!\s*[.:]|\s*\d)")
DATE_RE = re.compile(r"(?<!\d)\d{1,2}[./-]\d{1,2}[./-]\d{2,4}(?!\d)")
FY_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}\s?-\s?\d{2}(?!\d)")
REF_RE = re.compile(r"(?<![a-z])(clause|schedule|annexure|appendix|para|section|page\s*no\.?)\s*[-:]?\s*['\"‘’]?\s*([a-z]\s?-\s?\d+|\d+[a-z]?(?:\.\d+)*|[a-z](?![a-z]))['\"‘’]?")
NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")

def norm(s):
    s = unicodedata.normalize("NFKC", s or "").replace("&amp;", "&")
    return re.sub(r"\s+", " ", s).strip()

def plain(v):
    t = format(v, "f")
    return t.rstrip("0").rstrip(".") if "." in t else t

def critical_tokens(text):
    """Returns the ordered list of tokens that carry legal weight. Two readings agree only if these lists are equal.
    Kinds: date, fy (financial year), ref (clause, schedule or page reference), num, pm (plus or minus), cur, scale, unit, pct, pol (words that change meaning)."""
    raw = norm(text)
    script_mixed = bool(re.search(r"[०-९]", raw))          # digits written in Devanagari are a form error in a Latin field
    s = raw.translate(DEV).lower().replace("±", "+/-")
    toks, spans = [], []
    def taken(i): return any(a <= i < b for a, b in spans)
    for kind, rx, fmt in (("date", DATE_RE, lambda m: re.sub(r"[/-]", ".", m.group())),
                          ("fy", FY_RE, lambda m: re.sub(r"\s", "", m.group())),
                          ("ref", REF_RE, lambda m: re.sub(r"\s*no\.?$", "", re.sub(r"\s+", "", m.group(1))) + ":" + re.sub(r"\s+", "", m.group(2)))):
        for m in rx.finditer(s):
            if taken(m.start()): continue
            toks.append((m.start(), kind, fmt(m))); spans.append(m.span())
    for m in NUM_RE.finditer(s):
        if taken(m.start()): continue
        try:
            v = Decimal(m.group().replace(",", ""))
        except InvalidOperation:
            continue
        before = s[:m.start()]
        after = s[m.end():]
        if re.search(r"\(\s*$", before) and re.match(r"\s*\)", after): v = -v                     # (0.03) is negative
        elif re.search(r"(?:^|[\s(₹`])-\s?$", before): v = -v                                    # leading minus, not a range hyphen
        toks.append((m.start(), "num", plain(v)))
    for m in re.finditer(r"\+\s?/\s?-", s): toks.append((m.start(), "pm", "+/-"))
    for m in CUR_RE.finditer(s):
        if not taken(m.start()): toks.append((m.start(), "cur", "INR"))
    for m in SCALE_RE.finditer(s): toks.append((m.start(), "scale", re.sub(r"s$", "", m.group(1)).replace("lac", "lakh")))
    for m in UNIT_RE.finditer(s):
        if not taken(m.start()): toks.append((m.start(), "unit", re.sub(r"s$", "", m.group(1)) if len(m.group(1)) > 3 else m.group(1)))
    for m in UNIT1_RE.finditer(s):
        if not taken(m.start(1)): toks.append((m.start(1), "unit", m.group(1)))
    for m in PCT_RE.finditer(s): toks.append((m.start(), "pct", "%"))
    for m in POL_RE.finditer(s):
        if taken(m.start()): continue
        if m.group().strip() == "no" and re.search(r"(?:sl|sr|s|page|document|item|drawing|ref|serial|bill|tender)\.?\s*$", s[:m.start()]): continue   # "Sl. No" is a label, not a negation
        toks.append((m.start(), "pol", m.group().strip()))
    toks.sort()
    out = [(k, v) for _, k, v in toks]
    if script_mixed: out.append(("form", "devanagari_digits"))
    return out
