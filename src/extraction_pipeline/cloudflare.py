"""Cloudflare Workers AI client: OpenAI-compatible chat (page reader) and model run (Clairic).
Endpoints, timeouts, retries and the quota message come from Settings."""
from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from .config import Credentials, Settings


class CloudflareError(RuntimeError):
    pass


class QuotaExceeded(CloudflareError):
    """The account hit its daily free allocation. Retrying does not help; the Workers Paid plan does."""


@dataclass
class Reply:
    text: str = ""
    finish_reason: str | None = None
    result: dict = field(default_factory=dict)
    usage: dict = field(default_factory=dict)
    seconds: float = 0.0


def _b64(path: str) -> str:
    return base64.b64encode(open(path, "rb").read()).decode()


class WorkersAI:
    def __init__(self, creds: Credentials, settings: Settings):
        self.creds, self.s = creds, settings
        self.base = settings.api_base.format(account_id=creds.account_id)

    def _post(self, url: str, body: dict) -> dict:
        data = json.dumps(body).encode()
        headers = {"Authorization": "Bearer " + self.creds.api_token, "Content-Type": "application/json"}
        last = ""
        for attempt in range(self.s.retries):
            req = urllib.request.Request(url, data=data, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=self.s.request_timeout_s) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                msg = e.read().decode(errors="replace")[:500]
                if e.code == 429 and self.s.quota_error_text in msg:
                    raise QuotaExceeded("Cloudflare free daily allocation used up; turn on Workers Paid") from None
                if e.code not in self.s.retry_statuses:
                    raise CloudflareError(f"HTTP {e.code}: {msg}") from None
                last = f"HTTP {e.code}: {msg}"
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                last = str(e)[:300]
            time.sleep(self.s.retry_wait_s * (attempt + 1))
        raise CloudflareError(f"failed after {self.s.retries} attempts: {last}")

    def chat(self, model: str, prompt: str, max_tokens: int) -> Reply:
        """Text-only chat; used by the readiness check."""
        body = {"model": model, "temperature": self.s.temperature, "max_tokens": max_tokens,
                "messages": [{"role": "user", "content": prompt}]}
        t0 = time.time()
        r = self._post(self.base + self.s.chat_path, body)
        choice = (r.get("choices") or [{}])[0]
        return Reply(text=(choice.get("message") or {}).get("content") or "", finish_reason=choice.get("finish_reason"),
                     usage=r.get("usage") or {}, seconds=round(time.time() - t0, 1))

    def chat_with_image(self, model: str, prompt: str, image_path: str, max_tokens: int) -> Reply:
        url = f"data:{self.s.image_type};base64,{_b64(image_path)}"
        body = {"model": model, "temperature": self.s.temperature, "max_tokens": max_tokens,
                "messages": [{"role": "user", "content": [{"type": "text", "text": prompt},
                                                          {"type": "image_url", "image_url": {"url": url}}]}]}
        t0 = time.time()
        r = self._post(self.base + self.s.chat_path, body)
        choice = (r.get("choices") or [{}])[0]
        return Reply(text=(choice.get("message") or {}).get("content") or "", finish_reason=choice.get("finish_reason"),
                     usage=r.get("usage") or {}, seconds=round(time.time() - t0, 1))

    def run_fields(self, model: str, model_name: str, fields: dict, image_path: str) -> Reply:
        body = {"model": model_name, "fields": fields, "images": [{"content_type": self.s.image_type, "base64": _b64(image_path)}]}
        t0 = time.time()
        r = self._post(self.base + self.s.run_path.format(model=model), body)
        if not r.get("success", True):
            raise CloudflareError(json.dumps(r.get("errors"))[:500])
        result = r.get("result") or {}
        return Reply(result=result, usage=result.get("usage") or {}, seconds=round(time.time() - t0, 1))
