"""Offline tests of the Workers AI client: requests are answered by mock transports inside each SDK,
so these check what goes over the wire and how each reply is mapped, without the network."""
import json
import os
import sys
import tempfile
import unittest
from dataclasses import replace

import httpx
import httpx2

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from extraction_pipeline.cloudflare import QuotaExceeded, WorkersAI, WorkersAIError  # noqa: E402
from extraction_pipeline.config import Credentials, Settings  # noqa: E402

S = replace(Settings(), retries=0)          # no SDK retries in tests: one request per call
CREDS = Credentials("acc123", "scoped-token")
QUOTA = {"errors": [{"message": "AiError: you have used up your daily free allocation of 10,000 neurons"}], "success": False}
CHAT_OK = {"id": "x", "object": "chat.completion", "created": 0, "model": "m",
           "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": '{"blocks": []}'}}],
           "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
RUN_OK = {"success": True, "result": {"answers": {"probe": {"value": {"text": None}}}, "usage": {"input_tokens": 9}}}


def client(chat_handler=None, run_handler=None) -> WorkersAI:
    w = WorkersAI(CREDS, S)
    if chat_handler:
        w.chat_client = w.chat_client.copy(http_client=httpx2.Client(transport=httpx2.MockTransport(chat_handler)))
    if run_handler:
        w.cf_client = w.cf_client.copy(http_client=httpx.Client(transport=httpx.MockTransport(run_handler)))
        w.cf_client.api_key = w.cf_client.api_email = w.cf_client.user_service_key = None
    return w


def png() -> str:
    f = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    f.write(b"\x89PNG\r\n\x1a\n")
    f.close()
    return f.name


class PageReader(unittest.TestCase):
    def test_reasoning_effort_is_sent_only_when_set(self):
        seen = []

        def handler(req):
            seen.append(json.loads(req.content))
            return httpx2.Response(200, json=CHAT_OK)
        w = client(chat_handler=handler)
        w.chat_with_image(S.page_reader_model, "p", png(), 10, None)
        w.chat_with_image(S.page_reader_model, "p", png(), 10, "medium")
        self.assertNotIn("reasoning_effort", seen[0])
        self.assertEqual(seen[1]["reasoning_effort"], "medium")

    def test_url_and_token(self):
        seen = []

        def handler(req):
            seen.append(req)
            return httpx2.Response(200, json=CHAT_OK)
        client(chat_handler=handler).chat(S.page_reader_model, "p", 5)
        self.assertEqual(str(seen[0].url), f"{S.api_root}/accounts/acc123/ai/v1/chat/completions")
        self.assertEqual(seen[0].headers["authorization"], "Bearer scoped-token")

    def test_daily_quota_stops_the_run(self):
        w = client(chat_handler=lambda req: httpx2.Response(429, json=QUOTA))
        with self.assertRaises(QuotaExceeded):
            w.chat(S.page_reader_model, "p", 5)

    def test_server_error_is_a_page_failure(self):
        w = client(chat_handler=lambda req: httpx2.Response(500, json={"errors": [{"message": "boom"}]}))
        with self.assertRaises(WorkersAIError) as e:
            w.chat(S.page_reader_model, "p", 5)
        self.assertNotIsInstance(e.exception, QuotaExceeded)

    def test_reply_without_choices_is_a_page_failure_not_a_crash(self):
        w = client(chat_handler=lambda req: httpx2.Response(200, json=dict(CHAT_OK, choices=[])))
        with self.assertRaises(WorkersAIError):
            w.chat(S.page_reader_model, "p", 5)


class ValueReader(unittest.TestCase):
    def test_model_path_keeps_its_slashes(self):
        seen = []

        def handler(req):
            seen.append(req)
            return httpx.Response(200, json=RUN_OK)
        r = client(run_handler=handler).run_fields(S.value_reader_model, S.value_reader_name, {"probe": {}}, png())
        self.assertEqual(seen[0].url.raw_path.decode(), f"/client/v4/accounts/acc123/ai/run/{S.value_reader_model}")
        self.assertEqual(seen[0].headers["authorization"], "Bearer scoped-token")
        self.assertEqual(r.usage["input_tokens"], 9)

    def test_daily_quota_stops_the_run(self):
        w = client(run_handler=lambda req: httpx.Response(429, json=QUOTA))
        with self.assertRaises(QuotaExceeded):
            w.run_fields(S.value_reader_model, S.value_reader_name, {}, png())

    def test_unsuccessful_envelope_is_a_failure(self):
        w = client(run_handler=lambda req: httpx.Response(200, json={"success": False, "errors": [{"message": "x"}]}))
        with self.assertRaises(WorkersAIError):
            w.run_fields(S.value_reader_model, S.value_reader_name, {}, png())

    def test_environment_cannot_change_host_or_credentials(self):
        env = {"CLOUDFLARE_BASE_URL": "https://proxy.example.test/v4", "CLOUDFLARE_API_KEY": "global-key",
               "CLOUDFLARE_EMAIL": "someone@example.test", "CLOUDFLARE_API_USER_SERVICE_KEY": "svc"}
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        try:
            w = WorkersAI(CREDS, S)
            self.assertEqual(str(w.cf_client.base_url).rstrip("/"), S.api_root)
            self.assertEqual(list(w.cf_client.auth_headers), ["Authorization"])
        finally:
            for k, v in old.items():
                os.environ.pop(k) if v is None else os.environ.__setitem__(k, v)


if __name__ == "__main__":
    unittest.main()
