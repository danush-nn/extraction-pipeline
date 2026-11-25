"""Page reader: Qwen writes out the whole page from the image as JSON blocks.
The model, prompts and output limit come from Settings."""
from __future__ import annotations

import json

from ..cloudflare import Reply, WorkersAI
from ..config import Settings

CLOSING_TAILS = ("", "}", "]}", '"}]}', '"]]}]}')   # closing brackets tried on a reply that stops early


def parse_blocks(text: str | None) -> list | None:
    """The blocks in a reply. A reply that only lacks its closing brackets is closed; nothing else is changed."""
    i = (text or "").find("{")
    if i < 0:
        return None
    s = text[i:].strip()
    if s.endswith("```"):
        s = s[:-3].strip()
    for tail in CLOSING_TAILS:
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


def cut_off(reply: Reply, settings: Settings) -> bool:
    return reply.finish_reason == settings.cut_off_reason


def read(client: WorkersAI, settings: Settings, image_path: str, part: bool = False) -> tuple[list | None, Reply]:
    prompt = settings.page_part_prompt if part else settings.page_reader_prompt
    reply = client.chat_with_image(settings.page_reader_model, prompt, image_path, settings.max_output_tokens,
                                   settings.page_reader_reasoning_effort)
    return parse_blocks(reply.text), reply
