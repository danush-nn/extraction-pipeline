"""Data passed between the stages."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

# A page is a list of blocks, as written by the page reader:
#   {"type": "heading" | "text" | "mark", "text": "..."}
#   {"type": "table", "rows": [["cell", ...], ...]}
#   {"type": "recovered", "text": "...", "box": [x0, y0, x1, y1]}   added by the coverage check
Block = dict


@dataclass
class Question:
    """One value from the page text, asked again of the value reader without its value."""
    id: str                 # unique on the page, e.g. "b3.r2.c4" or "b5.t1"
    field: str              # the Clairic object field it belongs to
    prop: str               # the property name inside that field
    instructions: str       # what to read, without the value
    expected: str           # the value as the page reader wrote it
    kind: str               # "cell", "text", or "lone" (a number alone on the page: checked with the OCR, not asked)
    where: str              # human-readable location, for the output


@dataclass
class FieldGroup:
    name: str
    instructions: str
    questions: list[Question] = field(default_factory=list)
    ask: bool = True        # False: not sent to the value reader


@dataclass
class ValueResult:
    page: int
    id: str
    kind: str
    where: str
    page_reader: str
    value_reader: str | None
    status: str             # accepted | decided | different | no_answer | illegible | check_failed
    checks: list[str] = field(default_factory=list)
    confidence: float | None = None
    value: str = ""         # the final value: the page reader's, or the reading that the decision step chose
    ocr: str | None = None  # the digits Mistral OCR read at this place, when it found the value
    box: list | None = None  # the box of the Mistral block that holds the value: x0, y0, x1, y1 on the page image
    decision: dict | None = None   # how a difference was settled: method, probability, candidates

    def __post_init__(self) -> None:
        if not self.value:
            self.value = self.page_reader

    @property
    def final(self) -> bool:
        return self.status in ("accepted", "decided")

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Finding:
    """A page-level problem: a code check that failed, text that may be lost, a page gap."""
    page: int | None
    kind: str
    detail: str
    span: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Usage:
    page_reader_in: int = 0
    page_reader_out: int = 0
    value_reader_in: int = 0
    decision_in: int = 0
    seconds: float = 0.0

    def add(self, other: "Usage") -> None:
        self.page_reader_in += other.page_reader_in
        self.page_reader_out += other.page_reader_out
        self.value_reader_in += other.value_reader_in
        self.decision_in += other.decision_in
        self.seconds += other.seconds


@dataclass
class PageResult:
    page: int
    status: str                         # read | blank | failed
    blocks: list[Block] = field(default_factory=list)
    values: list[ValueResult] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    notes: list[str] = field(default_factory=list)
    label: int | None = None            # printed page number, if found
    coverage: dict = field(default_factory=dict)   # Mistral OCR lines and the comparison with the page text
    timings: dict = field(default_factory=dict)    # seconds for each stage of this page
