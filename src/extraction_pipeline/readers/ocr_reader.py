"""OCR reader: Mistral OCR reads the page image independently of the page reader.

The call goes through Mistral's official Python SDK (`mistralai`): `client.ocr.process` with the model, time-out,
retries and confidence granularity from Settings, and the key from MISTRAL_API_KEY in the environment or in .env.
The key is never printed.

The reply gives each block of the page with its box, its type and its confidence. Each line of a block becomes one
OcrLine with that block's box, in the pixels of the image that was sent, and the block's average confidence as its
score: the coverage check compares these lines with the page text, and the decision step uses the boxes to cut a
value out of the page.
"""
from __future__ import annotations

import base64
import concurrent.futures
import os
import re

from mistralai.client import Mistral
from mistralai.client.utils import BackoffStrategy, RetryConfig

from ..config import ENV_MISTRAL_KEY, Settings, load_env_file
from ..coverage import CoverageUnavailable, OcrLine
from ..render import image_size

# Not on the page: links where Mistral cut out a picture, and the closing tags it adds after an address printed in
# angle brackets (<name@site.in> becomes <name@site.in></name@site.in>).
IMAGE_LINK = re.compile(r"!\[[^\]]*\]\([^)]*\)|</[^>\s]+>")
TABLE_RULE = re.compile(r"^\|?\s*:?-{3,}")          # the |---|---| line under a markdown table header


def api_key() -> str:
    load_env_file()
    key = os.environ.get(ENV_MISTRAL_KEY, "").strip()
    if not key:
        raise CoverageUnavailable(f"{ENV_MISTRAL_KEY} is not set (environment or .env)")
    return key


def client(settings: Settings) -> Mistral:
    """The SDK client: time-out for each request, and retries with backoff on the status codes in Settings and on
    connection errors, for at most ocr_retry_for_s seconds."""
    retry = RetryConfig("backoff", BackoffStrategy(settings.ocr_retry_first_s * 1000, settings.ocr_retry_max_s * 1000, 2.0,
                                                   settings.ocr_retry_for_s * 1000),
                        retry_connection_errors=True, status_codes_override=list(settings.ocr_retry_codes))
    return Mistral(api_key=api_key(), retry_config=retry, timeout_ms=settings.ocr_timeout_s * 1000)


def read(png_path: str, settings: Settings, sdk: Mistral) -> dict:
    """The Mistral reply for one page image, as a plain dict."""
    with open(png_path, "rb") as fh:
        image = base64.b64encode(fh.read()).decode()
    reply = sdk.ocr.process(model=settings.ocr_model,
                            document={"type": "image_url", "image_url": f"data:{settings.image_type};base64,{image}"},
                            include_image_base64=False, confidence_scores_granularity=settings.ocr_confidence)
    return reply.model_dump()


def page_text(reply: dict) -> str:
    """The text of the page without what Mistral adds to it (see IMAGE_LINK)."""
    return IMAGE_LINK.sub(" ", "\n".join(p.get("markdown") or "" for p in reply.get("pages", [])))


def _plain(line: str) -> str:
    """One markdown line as printed text: no heading marks, bold marks or table bars."""
    line = IMAGE_LINK.sub(" ", line)
    line = re.sub(r"^\s*#+\s*", "", line).replace("**", "")
    if line.lstrip().startswith("|"):
        line = " ".join(c.strip() for c in line.strip().strip("|").split("|"))
    return re.sub(r"\s+", " ", line).strip()


def lines(reply: dict, size: tuple[int, int]) -> list[OcrLine]:
    """Every text line of the reply, with the box of its block scaled to an image of `size` (width, height) and the
    block's average confidence (None when the reply has none)."""
    out: list[OcrLine] = []
    for page in reply.get("pages", []):
        dim = page.get("dimensions") or {}
        sx = size[0] / dim["width"] if dim.get("width") else 1.0
        sy = size[1] / dim["height"] if dim.get("height") else 1.0
        blocks = page.get("blocks") or [{"content": page.get("markdown") or "", "top_left_x": 0, "top_left_y": 0,
                                         "bottom_right_x": dim.get("width") or size[0],
                                         "bottom_right_y": dim.get("height") or size[1]}]
        for b in blocks:
            box = (int(b["top_left_x"] * sx), int(b["top_left_y"] * sy), int(b["bottom_right_x"] * sx), int(b["bottom_right_y"] * sy))
            score = (b.get("confidence_scores") or {}).get("average_content_confidence_score")
            for raw in str(b.get("content") or "").split("\n"):
                if TABLE_RULE.match(raw.strip()):
                    continue
                text = _plain(raw)
                if text:
                    out.append(OcrLine(text, score, box))
    return out


class OcrReader:
    """Mistral OCR requests in a small thread pool, so that the OCR of a page runs while the page reader writes."""

    def __init__(self, settings: Settings):
        self.settings, self.sdk = settings, client(settings)
        self.pool = concurrent.futures.ThreadPoolExecutor(max_workers=settings.ocr_parallel)

    def lines(self, png_path: str) -> list[OcrLine]:
        return lines(read(png_path, self.settings, self.sdk), image_size(png_path))

    def submit_lines(self, png_path: str) -> concurrent.futures.Future:
        return self.pool.submit(self.lines, png_path)

    def close(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)
