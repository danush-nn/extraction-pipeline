"""Value reader: Clairic answers each question from the page image, without the page reader's value.

Clairic bills about one image pass for each top-level field, so questions are grouped into object
fields (one per table or text block, up to max_questions_per_field properties each). Lists of plain
text are rejected by Clairic ("structured items must be objects"), so only objects are used.
"""
from __future__ import annotations

import concurrent.futures

from ..cloudflare import WorkersAI
from ..config import Settings
from ..models import FieldGroup


def build_fields(groups: list[FieldGroup]) -> dict:
    return {g.name: {"type": "object", "instructions": g.instructions,
                     "properties": {q.prop: {"type": "text", "instructions": q.instructions} for q in g.questions}}
            for g in groups}


def answer(client: WorkersAI, settings: Settings, png_path: str, groups: list[FieldGroup]) -> tuple[dict, dict, int, float]:
    """Returns ({question id: value}, {question id: field confidence}, input tokens, seconds)."""
    values, conf, tokens, seconds = {}, {}, 0, 0.0
    n = settings.max_fields_per_request
    asked = [g for g in groups if g.ask]
    batches = [asked[i:i + n] for i in range(0, len(asked), n)]
    if not batches:
        return values, conf, tokens, seconds
    with concurrent.futures.ThreadPoolExecutor(min(len(batches), settings.value_reader_parallel)) as ex:
        replies = list(ex.map(lambda b: client.run_fields(settings.value_reader_model, settings.value_reader_name,
                                                          build_fields(b), png_path), batches))
    for batch, reply in zip(batches, replies):
        tokens += int(reply.usage.get("input_tokens") or 0)
        seconds += reply.seconds
        answers = reply.result.get("answers") or {}
        for g in batch:
            a = answers.get(g.name) or {}
            v = a.get("value") or {}
            for q in g.questions:
                got = v.get(q.prop) if isinstance(v, dict) else None
                values[q.id] = None if got is None else str(got)
                conf[q.id] = a.get("confidence")
    return values, conf, tokens, seconds
