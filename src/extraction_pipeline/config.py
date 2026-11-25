"""Settings and credentials. Every tunable value lives here."""
from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    # Cloudflare Workers AI models
    page_reader_model: str = "@cf/qwen/qwen3.8-27b"      # writes out the whole page
    value_reader_model: str = "@cf/cloudflare/clairic"    # reads each value again from the image

    # Rendering
    dpi: int = 300
    blank_ink_share: float = 0.002          # a page with less dark-pixel share than this is blank
    halves_overlap: float = 0.06            # overlap between the two halves when a reply is cut off

    # Page reader
    max_output_tokens: int = 12000

    # Value reader (Clairic): cost follows the number of top-level fields, so questions are grouped
    max_questions_per_field: int = 20
    max_fields_per_request: int = 12

    # Coverage check (PaddleOCR PP-OCRv5). Measured on a MacBook (M3 Pro, 18 GB): the mobile models peak at
    # 2.2 GB and take 10 to 14 s a page; the server models peaked at 10.3 GB and took about 100 s a page.
    ocr_detection_model: str = "PP-OCRv5_mobile_det"
    ocr_recognition_model: str = "PP-OCRv5_mobile_rec"
    ocr_page_orientation: bool = True       # finds pages turned 90, 180 or 270 degrees
    ocr_det_max_side: int = 1920
    ocr_min_confidence: float = 0.90
    ocr_min_word_length: int = 3
    ocr_similar_word: float = 0.80          # an OCR word with this similarity to a page-text word counts as present
    ocr_box_margin_px: int = 24

    # Page check: printed page labels such as "Page No: 1025"
    page_label_pattern: str = r"Page\s*No\.?\s*[:.]?\s*(\d{1,5})"

    # HTTP
    request_timeout_s: int = 600
    retries: int = 3

    # Parallel pages
    workers: int = 6


# Listed prices (USD per 1 million tokens), read from the Cloudflare model catalog on 25 November 2026.
PRICES = {
    "@cf/qwen/qwen3.8-27b": {"input": 0.45, "output": 3.20},
    "@cf/cloudflare/clairic": {"input": 0.10, "output": 0.0, "input_from_2026_12_01": 0.24},
}


def price(model: str, kind: str, today: dt.date | None = None) -> float:
    p = PRICES.get(model, {})
    today = today or dt.date.today()
    if kind == "input" and "input_from_2026_12_01" in p and today >= dt.date(2026, 12, 1):
        return p["input_from_2026_12_01"]
    return p.get(kind, 0.0)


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
    """From CF_ACCOUNT_ID / CF_API_TOKEN, or from files named in CF_ACCOUNT_FILE / CF_TOKEN_FILE."""
    account = _read(os.environ.get("CF_ACCOUNT_ID"), os.environ.get("CF_ACCOUNT_FILE"))
    token = _read(os.environ.get("CF_API_TOKEN"), os.environ.get("CF_TOKEN_FILE"))
    if not account or not token:
        raise SystemExit("Cloudflare credentials missing: set CF_ACCOUNT_ID and CF_API_TOKEN "
                         "(or CF_ACCOUNT_FILE and CF_TOKEN_FILE). See docs/setup.md.")
    return Credentials(account, token)
