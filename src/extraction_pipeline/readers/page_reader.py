"""Page reader: Qwen writes out the whole page from the image as JSON blocks."""
from __future__ import annotations

import json

from ..cloudflare import Reply, WorkersAI
from ..config import Settings

PROMPT = """Transcribe this scanned page completely and exactly.
Return only a JSON object: {"blocks": [ ... ]} with the blocks in reading order. Block forms:
  {"type": "heading", "text": "..."}
  {"type": "text", "text": "..."}
  {"type": "table", "rows": [["cell", "cell", ...], ...]}   every row, header rows included; "" for an empty cell
  {"type": "mark", "text": "..."}   stamps, signatures, handwriting, page numbers, seals
Rules: copy every character as printed (digits, ₹, units, punctuation, Hindi or Kannada script). Do not summarise,
correct, translate, reorder or skip anything. If the page is turned sideways, read it in its own direction.
Write [illegible] for any part you cannot read. An empty page gives {"blocks": []}."""

PART_PROMPT = PROMPT.replace("this scanned page", "this part of a scanned page")


def parse_blocks(text: str | None) -> list | None:
    """The blocks in a reply. A reply that only lacks its closing brackets is closed; nothing else is changed."""
    i = (text or "").find("{")
    if i < 0:
        return None
    s = text[i:].strip()
    if s.endswith("```"):
        s = s[:-3].strip()
    for tail in ("", "}", "]}", '"}]}', '"]]}]}'):
        try:
            blocks = json.loads(s + tail)["blocks"]
            return blocks if isinstance(blocks, list) else None
        except (ValueError, KeyError, TypeError):
            pass
    j = s.rfind("}")
    try:
        blocks = json.loads(s[: j + 1])["blocks"]
        return blocks if isinstance(blocks, list) else None
    except (ValueError, KeyError, TypeError):
        return None


def cut_off(reply: Reply) -> bool:
    return reply.finish_reason == "length"


def read(client: WorkersAI, settings: Settings, png_path: str, part: bool = False) -> tuple[list | None, Reply]:
    reply = client.chat_with_image(settings.page_reader_model, PART_PROMPT if part else PROMPT, png_path,
                                   settings.max_output_tokens)
    return parse_blocks(reply.text), reply
