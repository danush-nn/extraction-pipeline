"""Every model name, prompt, limit and threshold of the pipeline, in one place.

Modules never hard-code these values: they receive a Settings object and read from it. To change
the pipeline, change a value here (or pass a modified Settings, see cli.py).
"""
from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass

PAGE_READER_PROMPT = """Transcribe this scanned page completely and exactly.
Return only a JSON object: {"blocks": [ ... ]} with the blocks in reading order. Block forms:
  {"type": "heading", "text": "..."}
  {"type": "text", "text": "..."}
  {"type": "table", "rows": [["cell", "cell", ...], ...]}   every row, header rows included; "" for an empty cell
  {"type": "mark", "text": "..."}   stamps, signatures, handwriting, page numbers, seals
Rules: copy every character as printed (digits, ₹, units, punctuation, Hindi or Kannada script). Do not summarise,
correct, translate, reorder or skip anything. If the page is turned sideways, read it in its own direction.
Write [illegible] for any part you cannot read. An empty page gives {"blocks": []}."""


@dataclass(frozen=True)
class Settings:
    # ---------------------------------------------------------------- models (Cloudflare Workers AI)
    page_reader_model: str = "@cf/qwen/qwen3.8-27b"       # writes out the whole page
    value_reader_model: str = "@cf/cloudflare/clairic"     # reads each value again from the image
    value_reader_name: str = "clairic"                     # the "model" field of a Clairic request
    decision_model: str = "@cf/cloudflare/clef"            # decides between different readings of one value
    decision_model_name: str = "clef"                      # the "model" field of a Clef request

    # ---------------------------------------------------------------- Cloudflare API
    # Calls go through the official SDKs: the OpenAI SDK for the page reader (Workers AI OpenAI-compatible
    # endpoint) and the Cloudflare SDK for the value reader (model-run endpoint through client.post). Both
    # retry 408, 429 and 5xx with backoff.
    api_root: str = "https://api.cloudflare.com/client/v4"
    openai_path: str = "/accounts/{account_id}/ai/v1"              # OpenAI SDK base_url = api_root + this
    run_path: str = "/accounts/{account_id}/ai/run/{model}"        # Cloudflare SDK path, relative to api_root
    quota_error_text: str = "daily free allocation"       # in the 429 body when the free plan is used up
    request_timeout_s: int = 600
    retries: int = 2                                       # SDK max_retries: 2 retries = 3 attempts
    temperature: float = 0.0

    # ---------------------------------------------------------------- page images
    dpi: int = 300
    image_type: str = "image/png"
    blank_check_dpi: int = 30
    blank_pixel_level: int = 128                           # a pixel darker than this counts as ink
    blank_ink_share: float = 0.002                         # less ink than this: blank page
    halves_overlap: float = 0.06                           # overlap of the two parts when a page is split
    page_reader_max_side_px: int = 4963                    # an A3 page at 300 dpi; larger pages are rendered smaller
    page_split_max_depth: int = 2                          # a page that cannot be read whole: halves, then quarters

    # ---------------------------------------------------------------- page reader
    page_reader_prompt: str = PAGE_READER_PROMPT
    # Qwen reasoning effort: "low", "medium" or "xhigh" (model default). Measured on 5 verified pages:
    # xhigh 283/284 critical tokens, 87 s median, 373 s slowest; medium 282/284, 44 s, 70 s; low 280/284, 51 s, 72 s.
    page_reader_reasoning_effort: str | None = "medium"
    page_part_prompt: str = PAGE_READER_PROMPT.replace("this scanned page", "this part of a scanned page")
    max_output_tokens: int = 12000
    cut_off_reason: str = "length"                         # finish_reason of a reply that hit max_output_tokens

    # ---------------------------------------------------------------- questions and value reader
    # Clairic bills about one image pass for each top-level field. Measured on a 14-column table: one field for
    # each table row with up to 10 properties gave 39 of 40 right; 20 properties in one field left most unanswered.
    max_questions_per_field: int = 10
    max_fields_per_request: int = 12
    value_reader_parallel: int = 4                        # Clairic requests of one page at the same time
    # Clairic rejects big images: 4 MiB for each image (Cloudflare model page), and "image dimensions are too large"
    # for an A3 page at 300 dpi (3508 x 4963 px). An A4 page at 300 dpi (2480 x 3508 px) works, so a page with a
    # longer side gets a smaller copy for Clairic only.
    value_reader_max_image_bytes: int = 4 * 1024 * 1024
    value_reader_max_side_px: int = 3508
    value_reader_scale_step: float = 0.8                  # each smaller copy is 80% of the last one
    value_reader_min_scale: float = 0.33                  # never smaller than this share of the page image
    question_context_chars: int = 80                       # text kept on each side of a value
    question_label_chars: int = 70
    question_header_chars: int = 40
    question_summary_chars: int = 90
    header_rows_max: int = 3
    question_anchor_chars: int = 60                       # text before a lone number, used to locate it
    illegible_near_chars: int = 15                        # [illegible] this close to a value makes it illegible
    where_chars: int = 90                                 # length of the location label in the output
    cell_question: str = ('In {row}, the cell {col}. '
                          "Copy it exactly as printed, with ₹, units and punctuation. Null if the cell is empty.")
    row_by_name: str = 'the table row that has the words "{name}"{nth}'
    row_by_position: str = "data row {k} of {n} of the table (counted from the top, below the header)"
    text_question: str = 'In the text "{masked}", what is printed in place of ___? Copy it exactly as printed.'
    lone_number_question: str = ("The number that stands on its own (a stamp, handwriting or page number, not in a "
                                 "sentence or table){after}{nth}. Copy it exactly as printed.")

    # ---------------------------------------------------------------- coverage check (Mistral OCR)
    # Mistral OCR reads the same page image as the page reader, through Mistral's Python SDK (readers/ocr_reader.py).
    # tools/mistral_ocr.py calls the same function; it read all 770 pages of volume 9 with no failure.
    ocr_model: str = "mistral-ocr-4-1"
    ocr_timeout_s: int = 180                               # for each request
    ocr_retry_codes: tuple[str, ...] = ("408", "429", "5XX")   # retried by the SDK, as are connection errors
    ocr_retry_first_s: int = 5                             # first wait; each wait doubles, up to ocr_retry_max_s
    ocr_retry_max_s: int = 60
    ocr_retry_for_s: int = 300                             # the SDK stops retrying after this long
    ocr_parallel: int = 4                                  # pages read by Mistral at the same time
    ocr_confidence: str = "block"                          # Mistral gives each block an average and a minimum confidence
    # A Mistral line's score is the average confidence of its block. Lines under these limits are not compared.
    ocr_min_confidence: float = 0.90                       # for words of letters
    ocr_number_min_confidence: float = 0.80                # for numbers: a lost number matters more than a false alarm
    ocr_number_min_digits: int = 2                         # each occurrence of a number this long is counted
    ocr_number_near_min_digits: int = 4                    # from this length, an OCR number can be 'near' a page-text number
    ocr_number_near_digits: int = 2                        # near: the same length and at most this many digits different
    coverage_max_regions: int = 12                         # more missing areas than this on a page are merged into strips
    coverage_reread_parallel: int = 4                      # areas of one page that are read again at the same time
    ocr_min_word_length: int = 3
    ocr_similar_word: float = 0.80                         # an OCR word this similar to a page-text word is present
    ocr_line_share: float = 0.5                            # letter words count only when this share of the line is missing
    ocr_merged_word_min: int = 6                           # from this length, a word inside merged text is present
    ocr_number_in_run_min: int = 5                         # from this length, a number inside a longer digit run is present
    ocr_box_margin_px: int = 24

    # ---------------------------------------------------------------- decision step (rules, then Clef)
    # Measured on 17 real differences: at 0.70, Clef decided 14 for the verified value, 2 not decided, 0 clearly wrong.
    decision_min_probability: float = 0.70                 # both answers (options in two orders) must reach this
    decision_parallel: int = 6                             # decisions of one page at the same time
    decision_crop_margin_px: int = 30
    decision_crop_scale: float = 2.0                       # the crop of the value is enlarged for Clef
    decision_state: str = "A line cut from a scanned page."
    decision_question: str = "Which value is printed in the image?"
    decision_option: str = "The image shows {value}"
    decision_unreadable: str = "The digits cannot be read with certainty, or none of these values is in the image"
    repeated_value_min_digits: int = 7                     # numbers this long are compared across the document
    repeated_value_min_count: int = 3                      # a reading in this many places wins over one that is in one place

    # ---------------------------------------------------------------- code checks and page check
    amount_tolerance: float = 0.005                        # rupees
    two_digit_year_pivot: int = 50                         # "17" -> 2017, "85" -> 1985
    page_label_pattern: str = r"Page\s*No\.?\s*[:.]?\s*(\d{1,5})"

    # ---------------------------------------------------------------- readiness check (extraction-pipeline check)
    probe_prompt: str = "Reply with the single word OK."
    probe_max_tokens: int = 5
    probe_image_size: tuple[int, int] = (850, 1100)      # blank page-shaped image for the Clairic probe

    # ---------------------------------------------------------------- run
    workers: int = 12                                      # pages in work at the same time
    runs_dir: str = "runs"                                 # `extract` writes to <repo>/runs/<file name>
    extract_retry_passes: int = 1                          # `extract` reads failed pages again this many times
    lock_file: str = ".run.lock"                           # one run at a time in an output folder


# Listed prices in US dollars for each 1 million tokens, from the Cloudflare model catalog (25 November 2026).
# Each entry: (first day it applies, input price, output price). The last entry that has started applies.
PRICES: dict[str, list[tuple[str, float, float]]] = {
    "@cf/qwen/qwen3.8-27b": [("2026-01-01", 0.45, 3.20)],
    "@cf/cloudflare/clairic": [("2026-01-01", 0.10, 0.0), ("2026-12-01", 0.24, 0.0)],
    "@cf/cloudflare/clef": [("2026-01-01", 0.24, 0.0)],
}


def price(model: str, kind: str, today: dt.date | None = None) -> float:
    """Price for each 1 million tokens; kind is "input" or "output"."""
    today = (today or dt.date.today()).isoformat()
    rows = [r for r in PRICES.get(model, []) if r[0] <= today]
    if not rows:
        return 0.0
    _, inp, out = rows[-1]
    return inp if kind == "input" else out


# Environment variables that hold the credentials, or files that hold them. A .env file in the current
# folder or the repository root is read too (KEY=value lines); real environment variables win.
ENV_ACCOUNT, ENV_TOKEN = "CF_ACCOUNT_ID", "CF_API_TOKEN"
ENV_ACCOUNT_FILE, ENV_TOKEN_FILE = "CF_ACCOUNT_FILE", "CF_TOKEN_FILE"
ENV_FILE = ".env"
ENV_MISTRAL_KEY = "MISTRAL_API_KEY"                    # the Mistral OCR key, in the environment or in .env
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def load_env_file(paths: list[str] | None = None) -> str | None:
    """Read the first .env file found into os.environ (existing variables are kept). Returns its path."""
    for path in paths or [os.path.join(os.getcwd(), ENV_FILE), os.path.join(REPO_ROOT, ENV_FILE)]:
        if os.path.exists(path):
            for line in open(path):
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            return path
    return None


@dataclass(frozen=True)
class Credentials:
    account_id: str
    api_token: str

    def __repr__(self) -> str:  # never print the token
        return f"Credentials(account_id='{self.account_id[:4]}…', api_token='***')"


def _read(env_value: str | None, env_file: str | None) -> str | None:
    if env_value:
        return env_value.strip()
    if env_file and os.path.exists(env_file):
        return open(env_file).read().strip()
    return None


def credentials() -> Credentials:
    load_env_file()
    account = _read(os.environ.get(ENV_ACCOUNT), os.environ.get(ENV_ACCOUNT_FILE))
    token = _read(os.environ.get(ENV_TOKEN), os.environ.get(ENV_TOKEN_FILE))
    if not account or not token:
        raise SystemExit(f"Cloudflare credentials missing: set {ENV_ACCOUNT} and {ENV_TOKEN} "
                         f"(or {ENV_ACCOUNT_FILE} and {ENV_TOKEN_FILE}). See docs/setup.md.")
    return Credentials(account, token)
