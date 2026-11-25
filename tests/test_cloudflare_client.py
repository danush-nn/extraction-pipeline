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
def chunk(**kw):
    return dict({"id": "x", "object": "chat.completion.chunk", "created": 0, "model": "m", "choices": []}, **kw)


CHAT_OK = [chunk(choices=[{"index": 0, "delta": {"role": "assistant", "content": '{"blocks"'}, "finish_reason": None}]),
           chunk(choices=[{"index": 0, "delta": {"content": ": []}"}, "finish_reason": None}]),
           chunk(choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}]),
           chunk(usage={"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10})]


def stream(chunks):
    """A streamed reply as Workers AI sends it: server-sent events, then [DONE]."""
    body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    return httpx2.Response(200, content=body.encode(), headers={"content-type": "text/event-stream"})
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
            return stream(CHAT_OK)
        w = client(chat_handler=handler)
        w.chat_with_image(S.page_reader_model, "p", png(), 10, None)
        w.chat_with_image(S.page_reader_model, "p", png(), 10, "medium")
        self.assertNotIn("reasoning_effort", seen[0])
        self.assertEqual(seen[1]["reasoning_effort"], "medium")
        self.assertTrue(seen[0]["stream"])

    def test_streamed_reply_is_joined_with_its_finish_reason_and_usage(self):
        r = client(chat_handler=lambda req: stream(CHAT_OK)).chat(S.page_reader_model, "p", 5)
        self.assertEqual((r.text, r.finish_reason, r.usage["prompt_tokens"]), ('{"blocks": []}', "stop", 7))

    def test_stream_that_stops_without_a_finish_reason_is_an_error(self):
        w = client(chat_handler=lambda req: stream(CHAT_OK[:2]))        # the connection ends in the middle of the reply
        with self.assertRaises(WorkersAIError):
            w.chat(S.page_reader_model, "p", 5)

    def test_url_and_token(self):
        seen = []

        def handler(req):
            seen.append(req)
            return stream(CHAT_OK)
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

    def test_empty_reply_is_a_page_failure_not_a_crash(self):
        w = client(chat_handler=lambda req: stream([]))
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

    def test_decision_request_carries_state_questions_and_image(self):
        seen = []

        def handler(req):
            seen.append(req)
            return httpx.Response(200, json={"success": True, "result": {"answers": {"reading": {"probabilities": {"a": 1.0}}}, "usage": {"input_tokens": 5}}})
        w = client(run_handler=handler)
        r = w.run_decision(S.decision_model, S.decision_model_name, "state", {"reading": {"type": "choice"}}, png())
        body = json.loads(seen[0].content)
        self.assertEqual(seen[0].url.raw_path.decode(), f"/client/v4/accounts/acc123/ai/run/{S.decision_model}")
        self.assertEqual((body["model"], body["state"], sorted(body)), ("clef", "state", ["images", "model", "questions", "state"]))
        self.assertEqual(r.result["answers"]["reading"]["probabilities"]["a"], 1.0)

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
