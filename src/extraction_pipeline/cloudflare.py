"""Cloudflare Workers AI through the official SDKs.

Page reader (Qwen): the OpenAI Python SDK pointed at the Workers AI OpenAI-compatible base URL, as in
Cloudflare's "OpenAI compatible API endpoints" documentation.

Value reader (Clairic): the Cloudflare Python SDK. Its typed `client.ai.run()` percent-encodes the slashes
in a model ID (SDK 5.10.0), and Cloudflare answers that path with "No route for that URI". The call
therefore uses the SDK's documented low-level `client.post()` on the model-run path, which keeps the SDK's
authentication, timeout and retries.

The page reader's reply is streamed. A long reply that is not streamed gets a time-out from Cloudflare
(error 408) while the model still writes; a streamed reply does not. A stream that ends without a finish
reason is an error, so a cut reply is never used as a complete page.

Both SDKs retry timeouts (408), rate limits (429) and server errors (5xx) with backoff, up to
Settings.retries, and stop each attempt after Settings.request_timeout_s. A refusal because the free
daily allocation is used up becomes QuotaExceeded, so a run stops cleanly instead of failing page by page.

Host and credentials come only from config.py and the Workers AI token: the Cloudflare SDK would otherwise
take CLOUDFLARE_BASE_URL, or prefer CLOUDFLARE_EMAIL / CLOUDFLARE_API_KEY / CLOUDFLARE_API_USER_SERVICE_KEY
over the token, from the environment.
"""
from __future__ import annotations

import base64
import time
from dataclasses import dataclass, field
from typing import NoReturn

import cloudflare
import openai

from .config import Credentials, Settings


class WorkersAIError(RuntimeError):
    """A Workers AI call failed after the SDK's retries, or its reply could not be used."""


class QuotaExceeded(WorkersAIError):
    """The daily free allocation is used up. Retrying does not help; the Workers Paid plan does."""


@dataclass
class Reply:
    text: str = ""
    finish_reason: str | None = None
    result: dict = field(default_factory=dict)
    usage: dict = field(default_factory=dict)
    seconds: float = 0.0


def _b64(path: str) -> str:
    with open(path, "rb") as fh:
        return base64.b64encode(fh.read()).decode()


def _raise(e: openai.APIError | cloudflare.APIError, quota_text: str) -> NoReturn:
    status = getattr(e, "status_code", None)
    detail = str(getattr(e, "body", None) or e)
    if status == 429 and quota_text in detail:
        raise QuotaExceeded("Cloudflare free daily allocation used up; turn on Workers Paid") from e
    raise WorkersAIError(f"{type(e).__name__}{f' HTTP {status}' if status else ''}: {detail[:300]}") from e


class WorkersAI:
    def __init__(self, creds: Credentials, settings: Settings):
        self.creds, self.s = creds, settings
        self.chat_client = openai.OpenAI(
            api_key=creds.api_token,
            base_url=settings.api_root + settings.openai_path.format(account_id=creds.account_id),
            timeout=settings.request_timeout_s, max_retries=settings.retries)
        self.cf_client = cloudflare.Cloudflare(
            api_token=creds.api_token, base_url=settings.api_root,
            timeout=settings.request_timeout_s, max_retries=settings.retries)
        # The SDK fills these from the environment and prefers them over the token; use the token only.
        self.cf_client.api_key = self.cf_client.api_email = self.cf_client.user_service_key = None

    def _chat(self, model: str, content: str | list, max_tokens: int, reasoning_effort: str | None) -> Reply:
        t0 = time.time()
        parts: list[str] = []
        finish, usage = None, {}
        try:
            stream = self.chat_client.chat.completions.create(
                model=model, messages=[{"role": "user", "content": content}],
                temperature=self.s.temperature, max_tokens=max_tokens,
                reasoning_effort=reasoning_effort or openai.omit,
                stream=True, stream_options={"include_usage": True})
            for chunk in stream:
                if chunk.choices:
                    if chunk.choices[0].delta and chunk.choices[0].delta.content:
                        parts.append(chunk.choices[0].delta.content)
                    finish = chunk.choices[0].finish_reason or finish
                if chunk.usage:
                    usage = chunk.usage.model_dump()
        except openai.APIError as e:
            _raise(e, self.s.quota_error_text)
        if finish is None:
            raise WorkersAIError(f"page reader reply ended without a finish reason after {len(''.join(parts))} characters")
        return Reply(text="".join(parts), finish_reason=finish, usage=usage, seconds=round(time.time() - t0, 1))

    def chat(self, model: str, prompt: str, max_tokens: int, reasoning_effort: str | None = None) -> Reply:
        """Text-only chat; used by the readiness check."""
        return self._chat(model, prompt, max_tokens, reasoning_effort)

    def chat_with_image(self, model: str, prompt: str, image_path: str, max_tokens: int,
                        reasoning_effort: str | None = None) -> Reply:
        image = {"type": "image_url", "image_url": {"url": f"data:{self.s.image_type};base64,{_b64(image_path)}"}}
        return self._chat(model, [{"type": "text", "text": prompt}, image], max_tokens, reasoning_effort)

    def run_fields(self, model: str, model_name: str, fields: dict, image_path: str) -> Reply:
        """Clairic: typed fields filled from the image."""
        return self._run(model, {"model": model_name, "fields": fields}, image_path)

    def run_decision(self, model: str, model_name: str, state: str, questions: dict, image_path: str) -> Reply:
        """Clef: a probability for each option of each question, from the image and the state text."""
        return self._run(model, {"model": model_name, "state": state, "questions": questions}, image_path)

    def _run(self, model: str, body: dict, image_path: str) -> Reply:
        body = dict(body, images=[{"content_type": self.s.image_type, "base64": _b64(image_path)}])
        t0 = time.time()
        try:
            r = self.cf_client.post(self.s.run_path.format(account_id=self.creds.account_id, model=model),
                                    body=body, cast_to=object)
        except cloudflare.APIError as e:
            _raise(e, self.s.quota_error_text)
        if not isinstance(r, dict) or not r.get("success", False):
            raise WorkersAIError(f"model run failed: {str(r)[:300]}")
        result = r.get("result") or {}
        return Reply(result=result, usage=result.get("usage") or {}, seconds=round(time.time() - t0, 1))
