"""Cloudflare Workers AI client: OpenAI-compatible chat (page reader) and model run (Clairic)."""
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


def image_data_url(png_path: str) -> str:
    return "data:image/png;base64," + base64.b64encode(open(png_path, "rb").read()).decode()


def image_b64(png_path: str) -> str:
    return base64.b64encode(open(png_path, "rb").read()).decode()


class WorkersAI:
    def __init__(self, creds: Credentials, settings: Settings):
        self.creds, self.s = creds, settings
        self.base = f"https://api.cloudflare.com/client/v4/accounts/{creds.account_id}/ai"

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
                if e.code == 429 and "daily free allocation" in msg:
                    raise QuotaExceeded("Cloudflare free daily allocation used up; turn on Workers Paid") from None
                if e.code < 500 and e.code != 429:
                    raise CloudflareError(f"HTTP {e.code}: {msg}") from None
                last = f"HTTP {e.code}: {msg}"
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                last = str(e)[:300]
            time.sleep(5 * (attempt + 1))
        raise CloudflareError(f"failed after {self.s.retries} attempts: {last}")

    def chat_with_image(self, model: str, prompt: str, png_path: str, max_tokens: int) -> Reply:
        body = {"model": model, "temperature": 0, "max_tokens": max_tokens,
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": image_data_url(png_path)}}]}]}
        t0 = time.time()
        r = self._post(f"{self.base}/v1/chat/completions", body)
        choice = (r.get("choices") or [{}])[0]
        return Reply(text=(choice.get("message") or {}).get("content") or "", finish_reason=choice.get("finish_reason"),
                     usage=r.get("usage") or {}, seconds=round(time.time() - t0, 1))

    def run_fields(self, model: str, fields: dict, png_path: str) -> Reply:
        body = {"model": model.split("/")[-1], "fields": fields,
                "images": [{"content_type": "image/png", "base64": image_b64(png_path)}]}
        t0 = time.time()
        r = self._post(f"{self.base}/run/{model}", body)
        if not r.get("success", True):
            raise CloudflareError(json.dumps(r.get("errors"))[:500])
        result = r.get("result") or {}
        return Reply(result=result, usage=result.get("usage") or {}, seconds=round(time.time() - t0, 1))
