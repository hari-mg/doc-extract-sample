"""SPEC section 8: the model interface and its four adapters. No test here reaches a real model or the internet.

What the code must offer, in doc_extract/model.py and doc_extract/adapters.py:
  model.id and model.chat(system=, messages=, max_output_tokens=, temperature=, json_schema=) -> {"text", "usage", "latencyMs"}
  a message is {"role", "content"} and may carry "images": the PNG pictures of pages
  errors ModelGone, QuotaExceeded, Timeout, BadOutput; the last two may carry the usage that was still billed
  adapters.from_env(env, prefix) -> an adapter, or None when the prefix is not set
"""
import base64
import importlib
import json
import logging
import subprocess
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from samples import ROOT

MODEL = importlib.import_module("doc_extract.model")
ADAPTERS = importlib.import_module("doc_extract.adapters")

PNG = b"\x89PNG\r\n\x1a\nnot a real picture"
B64 = base64.b64encode(PNG).decode()
ASK = {"system": "read", "messages": [{"role": "user", "content": "the page", "images": [PNG]}], "max_output_tokens": 500, "temperature": 0}


class Sent:
    """Stands for the network: keeps what was sent and gives back one recorded reply."""

    def __init__(self, reply, status=200):
        self.status, self.reply, self.calls = status, reply, []

    def __call__(self, url, headers, body, timeout):
        self.calls.append({"url": url, "headers": headers, "body": json.loads(body), "timeout": timeout})
        return self.status, self.reply if isinstance(self.reply, bytes) else json.dumps(self.reply).encode()


class WorkersAI(unittest.TestCase):
    def model(self, sent):
        return ADAPTERS.WorkersAI("@cf/google/gemma-4-26b-a4b-it", "acc123", "tok-secret", send=sent, timeout=20)

    def reply(self, **result):
        return {"success": True, "errors": [], "result": result}

    def test_what_is_sent(self):
        sent = Sent(self.reply(choices=[{"message": {"content": "{}"}}], usage={"prompt_tokens": 700, "completion_tokens": 9}))
        model = self.model(sent)
        out = model.chat(**ASK)
        call = sent.calls[0]
        self.assertEqual(call["url"], "https://api.cloudflare.com/client/v4/accounts/acc123/ai/run/@cf/google/gemma-4-26b-a4b-it")
        self.assertEqual(call["headers"]["authorization"], "Bearer tok-secret")
        self.assertEqual(call["body"], {"max_tokens": 500, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False}, "messages": [
            {"role": "system", "content": "read"},
            {"role": "user", "content": [{"type": "text", "text": "the page"},
                                         {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{B64}"}}]}]})
        self.assertEqual(call["timeout"], 20)
        self.assertEqual((out["text"], out["usage"]), ("{}", {"inputTokens": 700, "outputTokens": 9}))
        self.assertGreaterEqual(out["latencyMs"], 0)
        self.assertEqual(model.id, "workers-ai:@cf/google/gemma-4-26b-a4b-it")

    def test_only_a_model_that_thinks_is_told_not_to(self):
        for name, said in (("@cf/google/gemma-4-26b-a4b-it", {"enable_thinking": False}), ("@cf/meta/llama-4-scout-17b-16e-instruct", None)):
            sent = Sent(b'{"success": true, "result": {"response": "ok", "usage": {"prompt_tokens": 1, "completion_tokens": 1}}}')
            ADAPTERS.WorkersAI(name, "a", "t", send=sent).chat(**ASK)
            self.assertEqual(sent.calls[0]["body"].get("chat_template_kwargs"), said, name)

    def test_the_older_reply_shape_and_an_object_as_the_answer(self):
        self.assertEqual(self.model(Sent(self.reply(response="hello"))).chat(**ASK)["text"], "hello")
        self.assertEqual(json.loads(self.model(Sent(self.reply(response={"a": 1}))).chat(**ASK)["text"]), {"a": 1})

    def test_no_text_was_still_billed(self):
        sent = Sent(self.reply(choices=[{"message": {"content": ""}}], usage={"prompt_tokens": 700, "completion_tokens": 500}))
        with self.assertRaises(MODEL.BadOutput) as caught:
            self.model(sent).chat(**ASK)
        self.assertEqual(caught.exception.usage, {"inputTokens": 700, "outputTokens": 500})

    def test_usage_it_does_not_report_is_unknown(self):
        self.assertIsNone(self.model(Sent(self.reply(response="hi"))).chat(**ASK)["usage"])

    def test_errors(self):
        cases = [(410, 5028, MODEL.ModelGone), (400, 5007, MODEL.ModelGone), (404, 3042, MODEL.ModelGone),
                 (429, 3036, MODEL.QuotaExceeded), (429, 4006, MODEL.QuotaExceeded), (429, 3040, MODEL.Timeout),
                 (408, 3007, MODEL.Timeout), (500, 1000, MODEL.Timeout), (401, 10000, MODEL.ModelGone), (403, 5016, MODEL.ModelGone),
                 (400, 9999, MODEL.BadOutput)]
        for status, code, expected in cases:
            with self.subTest(code=code):
                reply = {"success": False, "errors": [{"code": code, "message": "no"}]}
                with self.assertRaises(expected) as caught:
                    self.model(Sent(reply, status)).chat(**ASK)
                self.assertNotIn("tok-secret", str(caught.exception))
        with self.assertRaises(MODEL.QuotaExceeded):
            self.model(Sent({"success": False, "errors": [{"message": "you have used up your daily free allocation"}]}, 429)).chat(**ASK)

    def test_a_reply_that_is_not_json(self):
        with self.assertRaises(MODEL.BadOutput):
            self.model(Sent(b"<html>")).chat(**ASK)
        with self.assertRaises(MODEL.Timeout):
            self.model(Sent(b"<html>", 502)).chat(**ASK)


class OpenAICompatible(unittest.TestCase):
    REPLY = {"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 2}}

    def test_what_is_sent(self):
        sent = Sent(self.REPLY)
        model = ADAPTERS.OpenAICompatible("gemma4:26b", "http://localhost:11434/v1/", send=sent)
        out = model.chat(**ASK)
        call = sent.calls[0]
        self.assertEqual(call["url"], "http://localhost:11434/v1/chat/completions")
        self.assertNotIn("authorization", call["headers"])
        self.assertEqual(call["body"]["model"], "gemma4:26b")
        self.assertEqual(call["body"]["messages"][1]["content"][1]["image_url"]["url"], f"data:image/png;base64,{B64}")
        self.assertEqual((out["text"], out["usage"], model.id), ("ok", {"inputTokens": 10, "outputTokens": 2}, "openai-compatible:gemma4:26b"))
        ADAPTERS.OpenAICompatible("m", "https://x.example/v1", api_key="k1", send=sent).chat(**ASK)
        self.assertEqual(sent.calls[1]["headers"]["authorization"], "Bearer k1")

    def refusing(self, *names):
        """An endpoint that turns away each of these settings as OpenAI's reasoning models do, one at a time."""
        bodies = []

        def send(url, headers, body, timeout):
            bodies.append(json.loads(body))
            for name in names:
                if name in bodies[-1]:
                    words = f"Unsupported parameter: '{name}' is not supported with this model."
                    return 400, json.dumps({"error": {"message": words, "param": name}}).encode()
            return 200, json.dumps(self.REPLY).encode()

        return send, bodies

    def test_a_model_that_wants_the_newer_length_setting_gets_it(self):
        send, bodies = self.refusing("max_tokens")
        model = ADAPTERS.OpenAICompatible("o-model", "http://localhost:1/v1", send=send)
        self.assertEqual(model.chat(**ASK)["text"], "ok")
        self.assertEqual(bodies[-1]["max_completion_tokens"], bodies[0]["max_tokens"])
        self.assertNotIn("max_tokens", bodies[-1])
        model.chat(**ASK)
        self.assertEqual(len(bodies), 3, "once told, the next call is right the first time")

    def test_a_model_that_takes_no_temperature_is_asked_without_one(self):
        send, bodies = self.refusing("max_tokens", "temperature")
        model = ADAPTERS.OpenAICompatible("o-model", "http://localhost:1/v1", send=send)
        self.assertEqual(model.chat(**{**ASK, "temperature": 0})["text"], "ok")
        self.assertEqual((len(bodies), "temperature" in bodies[-1], "max_completion_tokens" in bodies[-1]), (3, False, True))
        model.chat(**{**ASK, "temperature": 0})
        self.assertEqual(len(bodies), 4)

    def test_any_other_refusal_is_not_tried_again(self):
        for status, words in ((400, "the picture is too large"), (400, "max_tokens is too large for this model"), (401, "max_completion_tokens")):
            sent = Sent({"error": {"message": words, "param": "messages"}}, status)
            with self.subTest(words), self.assertRaises((MODEL.BadOutput, MODEL.ModelGone)):
                ADAPTERS.OpenAICompatible("m", "http://localhost:1/v1", send=sent).chat(**ASK)
            self.assertEqual(len(sent.calls), 1)

    def test_a_model_that_refuses_both_names_is_not_asked_for_ever(self):
        sent = Sent({"error": {"message": "Use 'max_completion_tokens' instead", "param": "max_tokens"}}, 400)
        with self.assertRaises(MODEL.BadOutput):
            ADAPTERS.OpenAICompatible("m", "http://localhost:1/v1", send=sent).chat(**ASK)
        self.assertEqual(len(sent.calls), 2)

    def test_a_message_without_pictures_stays_plain_text(self):
        sent = Sent(self.REPLY)
        ADAPTERS.OpenAICompatible("m", "http://x/v1", send=sent).chat(system="s", messages=[{"role": "user", "content": "hi"}], max_output_tokens=5)
        self.assertEqual(sent.calls[0]["body"], {"model": "m", "max_tokens": 5,
                                                 "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "hi"}]})

    def test_errors(self):
        cases = [(404, "model 'x' not found", MODEL.ModelGone), (410, "gone", MODEL.ModelGone),
                 (429, "insufficient_quota", MODEL.QuotaExceeded), (429, "slow down", MODEL.Timeout),
                 (503, "busy", MODEL.Timeout), (400, "bad request", MODEL.BadOutput)]
        for status, body, expected in cases:
            with self.subTest(status=status, body=body):
                with self.assertRaises(expected):
                    ADAPTERS.OpenAICompatible("m", "http://x/v1", send=Sent(body.encode(), status)).chat(**ASK)
        for reply in ({"choices": []}, {"choices": [{"message": {"content": None}}]}, [1], b"oops"):
            with self.subTest(reply=reply), self.assertRaises(MODEL.BadOutput):
                ADAPTERS.OpenAICompatible("m", "http://x/v1", send=Sent(reply)).chat(**ASK)


class Anthropic(unittest.TestCase):
    def model(self, sent):
        return ADAPTERS.Anthropic("claude-sonnet-5-6", "sk-ant-secret", send=sent)

    def reply(self, **more):
        return {"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "{\"a\""}, {"type": "text", "text": ":1}"}],
                "stop_reason": "end_turn", "usage": {"input_tokens": 100, "output_tokens": 7}, **more}

    def test_what_is_sent(self):
        sent = Sent(self.reply())
        out = self.model(sent).chat(**ASK)
        call = sent.calls[0]
        self.assertEqual(call["url"], "https://api.anthropic.com/v1/messages")
        self.assertEqual((call["headers"]["x-api-key"], call["headers"]["anthropic-version"]), ("sk-ant-secret", "2023-06-01"))
        self.assertEqual(call["body"], {"model": "claude-sonnet-5-6", "system": "read", "max_tokens": 500, "messages": [
            {"role": "user", "content": [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": B64}},
                                         {"type": "text", "text": "the page"}]}]})  # no temperature: these models refuse one
        self.assertEqual((out["text"], out["usage"]), ('{"a":1}', {"inputTokens": 100, "outputTokens": 7}))

    def test_a_cut_off_or_refused_reply_is_not_used(self):
        for reason in ("max_tokens", "refusal"):
            with self.subTest(reason=reason), self.assertRaises(MODEL.BadOutput) as caught:
                self.model(Sent(self.reply(stop_reason=reason))).chat(**ASK)
            self.assertEqual(caught.exception.usage, {"inputTokens": 100, "outputTokens": 7})

    def test_errors(self):
        for status, body, expected in ((529, "overloaded", MODEL.Timeout), (400, "credit balance is too low", MODEL.QuotaExceeded),
                                       (404, "model: x not_found_error", MODEL.ModelGone), (401, "invalid x-api-key", MODEL.ModelGone),
                                       (403, "permission_error", MODEL.ModelGone), (400, "bad image", MODEL.BadOutput),
                                       # platform.claude.com/docs/en/api/rate-limits, read 2026-12-26
                                       (400, "You have reached your specified API usage limits. You will regain access",
                                        MODEL.QuotaExceeded),
                                       (400, "You have reached your specified workspace API usage limits.", MODEL.QuotaExceeded),
                                       (429, '{"error":{"type":"rate_limit_error","details":{"error_code":'
                                             '"enforced_spend_limit_reached"}}}', MODEL.QuotaExceeded),
                                       (429, '{"error":{"type":"rate_limit_error","message":"per minute"}}', MODEL.Timeout),
                                       (402, '{"error":{"type":"billing_error"}}', MODEL.QuotaExceeded)):
            with self.subTest(status=status), self.assertRaises(expected) as caught:
                self.model(Sent(body.encode(), status)).chat(**ASK)
            self.assertNotIn("sk-ant-secret", str(caught.exception))


GOT = {"access_token": "sk-ant-oat01-SHORT", "token_type": "Bearer", "expires_in": 600}
ID_TOKEN = b"eyJGOOGLE.eyJWHO.SIGNED"


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class OnGoogle:
    """Stands for the three places a call with no key goes: Google's metadata server, the exchange, and the messages.
    Each answer is (status, reply); a list is taken one at a time and its last is kept."""

    def __init__(self, identity=(200, ID_TOKEN), exchange=(200, GOT), message=None, takes=0, clock=None):
        said = {"content": [{"type": "text", "text": "{}"}], "stop_reason": "end_turn",
                "usage": {"input_tokens": 5, "output_tokens": 1}}
        self.answers = {"identity": identity, "exchange": exchange, "message": message or (200, said)}
        self.takes, self.clock, self.calls = takes, clock, []

    def __call__(self, url, headers, body, timeout):
        at = "identity" if "metadata.google.internal" in url else "exchange" if url.endswith("/oauth/token") else "message"
        self.calls.append({"at": at, "url": url, "headers": headers, "body": body and json.loads(body), "timeout": timeout})
        if at != "message" and self.clock:
            self.clock.now += self.takes
        answer = self.answers[at]
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        if isinstance(answer, Exception):
            raise answer
        status, reply = answer
        return status, reply if isinstance(reply, bytes) else json.dumps(reply).encode()

    def asked(self, at):
        return [call for call in self.calls if call["at"] == at]


class NoKey(unittest.TestCase):
    """Claude signed in to with no stored key, from a Google machine (workload identity federation). The wire shape is
    the official Python SDK's (anthropic/lib/credentials, read 2026-12-27)."""

    def model(self, sent, clock=None, timeout=30, **ids):
        ids = {"rule": "fdrl_1", "organization": "org-uuid", "service_account": "svac_2", "workspace": "wrkspc_3", **ids}
        sign_in = ADAPTERS.GoogleSignIn(send=sent, clock=clock or Clock(), **ids)
        return ADAPTERS.Anthropic("claude-haiku-5-5", None, send=sent, timeout=timeout, sign_in=sign_in)

    def test_what_is_sent(self):
        sent = OnGoogle()
        model = self.model(sent)
        self.assertEqual(model.chat(**ASK)["text"], "{}")
        identity, exchange, message = sent.calls
        self.assertEqual(identity["url"], "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/"
                                          "identity?audience=https://api.anthropic.com&format=full")
        self.assertEqual((identity["headers"], identity["body"]), ({"metadata-flavor": "Google"}, None))
        self.assertEqual(exchange["url"], "https://api.anthropic.com/v1/oauth/token")
        self.assertEqual(exchange["headers"], {"content-type": "application/json",
                                               "anthropic-beta": "oauth-2025-04-20,oidc-federation-2026-04-01"})
        self.assertEqual(exchange["body"], {"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                            "assertion": ID_TOKEN.decode(), "federation_rule_id": "fdrl_1",
                                            "organization_id": "org-uuid", "service_account_id": "svac_2",
                                            "workspace_id": "wrkspc_3"})
        self.assertEqual(message["url"], "https://api.anthropic.com/v1/messages")
        self.assertEqual(message["headers"], {"content-type": "application/json", "authorization": "Bearer sk-ant-oat01-SHORT",
                                              "anthropic-beta": "oauth-2025-04-20", "anthropic-version": "2023-06-01"})
        self.assertEqual(model.id, "anthropic:claude-haiku-5-5")

    def test_an_id_not_given_is_not_sent(self):
        sent = OnGoogle()
        self.model(sent, service_account=None, workspace="").chat(**ASK)
        self.assertEqual(set(sent.asked("exchange")[0]["body"]),
                         {"grant_type", "assertion", "federation_rule_id", "organization_id"})

    def test_the_short_token_is_kept_until_shortly_before_its_end(self):
        clock, sent = Clock(), OnGoogle()
        model = self.model(sent, clock=clock)
        model.chat(**ASK)
        clock.now += 539  # 61 seconds left of 600
        model.chat(**ASK)
        self.assertEqual((len(sent.asked("identity")), len(sent.asked("exchange"))), (1, 1))
        clock.now += 2  # 59 left
        model.chat(**ASK)
        self.assertEqual((len(sent.asked("identity")), len(sent.asked("exchange"))), (2, 2))

    def test_a_token_the_api_turns_away_is_fetched_again_next_time(self):
        sent = OnGoogle(message=[(401, b'{"error": "bad sk-ant-oat01-SHORT"}'), OnGoogle().answers["message"]])
        model = self.model(sent)
        with self.assertRaises(MODEL.ModelGone) as caught:
            model.chat(**ASK)
        self.assertNotIn("SHORT", str(caught.exception))
        model.chat(**ASK)
        self.assertEqual(len(sent.asked("exchange")), 2)

    def test_the_apis_other_refusals_are_the_same_as_with_a_key(self):
        sent = OnGoogle(message=(400, b"You have reached your specified workspace API usage limits."))
        with self.assertRaises(MODEL.QuotaExceeded):
            self.model(sent).chat(**ASK)

    def test_a_sign_in_that_fails_is_one_of_our_errors_and_no_message_is_sent(self):
        echo = {"error": {"type": "authentication_error", "message": "Authentication failed " + ID_TOKEN.decode()}}
        cases = (("identity", (404, b"no account"), MODEL.ModelGone), ("identity", (503, b""), MODEL.Timeout),
                 ("identity", (200, b""), MODEL.BadOutput), ("identity", (200, b"two words"), MODEL.BadOutput),
                 ("identity", (200, b"\xff\xfe"), MODEL.BadOutput), ("identity", MODEL.Timeout("no reply"), MODEL.Timeout),
                 ("exchange", (401, echo), MODEL.ModelGone), ("exchange", (400, echo), MODEL.ModelGone),
                 ("exchange", (403, echo), MODEL.ModelGone), ("exchange", (429, echo), MODEL.Timeout),
                 ("exchange", (500, ID_TOKEN), MODEL.Timeout), ("exchange", MODEL.Timeout("no reply"), MODEL.Timeout),
                 ("exchange", (200, {"expires_in": 600}), MODEL.BadOutput),
                 ("exchange", (200, {**GOT, "expires_in": "600"}), MODEL.BadOutput),
                 ("exchange", (200, {**GOT, "access_token": "sk\nant"}), MODEL.BadOutput),
                 ("exchange", (200, {**GOT, "access_token": 7}), MODEL.BadOutput),
                 ("exchange", (200, b"[1]"), MODEL.BadOutput), ("exchange", (200, b"not json"), MODEL.BadOutput),
                 ("exchange", (401, {"error": {"type": ["x"]}}), MODEL.ModelGone),
                 *(("exchange", (200, {**GOT, "expires_in": odd}), MODEL.BadOutput) for odd in (10 ** 400, True, 0, -5, 86401)))
        for at, answer, expected in cases:
            sent = OnGoogle(**{at: answer})
            with self.subTest(at=at, answer=str(answer)[:60]), self.assertLogs(level="WARNING"), \
                    self.assertRaises(expected) as caught:
                self.model(sent).chat(**ASK)
            self.assertNotIn("GOOGLE", str(caught.exception))
            self.assertEqual(sent.asked("message"), [])

    def test_a_refused_exchange_says_the_status_and_googles_side_is_named(self):
        sent = OnGoogle(exchange=(401, {"error": {"type": "authentication_error", "message": "Authentication failed"}}))
        with self.assertRaisesRegex(MODEL.ModelGone, "sign-in.*401.*authentication_error"):
            self.model(sent).chat(**ASK)
        with self.assertRaisesRegex(MODEL.ModelGone, "Google.*404"):
            self.model(OnGoogle(identity=(404, b""))).chat(**ASK)

    def test_a_failed_sign_in_is_written_down_once_with_nothing_secret(self):
        sent = OnGoogle(exchange=(401, {"error": {"type": "authentication_error", "message": ID_TOKEN.decode()}}))
        with self.assertLogs(level="WARNING") as logs, self.assertRaises(MODEL.ModelGone):
            self.model(sent).chat(**ASK)
        self.assertEqual(len(logs.output), 1)
        self.assertRegex(logs.output[0], "could not sign in.*401 authentication_error")
        self.assertNotIn("GOOGLE", logs.output[0])

    def test_a_step_that_stays_silent_is_named(self):
        for at, who in (("identity", "Google"), ("exchange", "Anthropic")):
            sent = OnGoogle(**{at: MODEL.Timeout("no reply: TimeoutError")})
            with self.subTest(at=at), self.assertLogs(level="WARNING") as logs, self.assertRaises(MODEL.Timeout):
                self.model(sent).chat(**ASK)
            self.assertIn(f"sign-in: {who}: no reply", logs.output[0])

    def test_signing_in_takes_its_time_out_of_the_calls_own(self):
        clock = Clock()
        sent = OnGoogle(takes=4, clock=clock)
        self.model(sent, clock=clock, timeout=30).chat(**ASK)
        self.assertEqual([call["timeout"] for call in sent.calls], [5, 5, 22])

    def test_a_short_call_gives_the_sign_in_no_more_than_the_call(self):
        sent = OnGoogle()
        self.model(sent, timeout=2).chat(**ASK)
        self.assertEqual([call["timeout"] for call in sent.calls], [2, 2, 2])

    def test_a_sign_in_that_used_all_the_time_sends_no_message(self):
        clock = Clock()
        sent = OnGoogle(takes=5, clock=clock)
        with self.assertRaises(MODEL.Timeout):
            self.model(sent, clock=clock, timeout=10).chat(**ASK)
        self.assertEqual(sent.asked("message"), [])

    def test_those_asking_at_once_share_one_sign_in(self):
        sent = OnGoogle()
        slow = sent.__call__

        def send(url, headers, body, timeout):
            time.sleep(0.02)
            return slow(url, headers, body, timeout)

        model = self.model(send)
        asking = [threading.Thread(target=model.chat, kwargs=ASK) for _ in range(4)]
        for one in asking:
            one.start()
        for one in asking:
            one.join()
        self.assertEqual((len(sent.asked("exchange")), len(sent.asked("message"))), (1, 4))

    def test_one_waiting_behind_a_slow_sign_in_gives_up_at_its_own_time(self):
        going, let_go, sent = threading.Event(), threading.Event(), OnGoogle()

        def send(url, headers, body, timeout):
            if "metadata" in url:
                going.set()
                let_go.wait(5)
            return sent(url, headers, body, timeout)

        sign_in = ADAPTERS.GoogleSignIn("fdrl_1", "org", send=send)
        slow, short = (ADAPTERS.Anthropic("m", None, send=send, sign_in=sign_in, timeout=seconds) for seconds in (30, 0.3))
        first = threading.Thread(target=slow.chat, kwargs=ASK)
        first.start()
        going.wait(5)
        began = time.monotonic()
        with self.assertRaises(MODEL.Timeout):
            short.chat(**ASK)
        waited = time.monotonic() - began
        let_go.set()
        first.join()
        self.assertLess(waited, 2)

    def test_those_waiting_share_a_failure_instead_of_each_trying_in_turn(self):
        sent = OnGoogle(identity=(503, b""))

        def send(url, headers, body, timeout):
            time.sleep(0.3 if "metadata" in url else 0)
            return sent(url, headers, body, timeout)

        model, ended = self.model(send), []

        def ask():
            try:
                model.chat(**ASK)
            except MODEL.ModelError as error:
                ended.append(type(error))

        with self.assertLogs(level="WARNING"):
            asking = [threading.Thread(target=ask) for _ in range(4)]
            for one in asking:
                one.start()
            for one in asking:
                one.join()
            self.assertEqual((ended, len(sent.asked("identity"))), ([MODEL.Timeout] * 4, 1))
            ask()  # one who comes later tries afresh
        self.assertEqual(len(sent.asked("identity")), 2)

    def test_one_way_in_and_only_one(self):
        sign_in = ADAPTERS.GoogleSignIn("fdrl_1", "org")
        for key, given in ((None, None), ("k", sign_in)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                ADAPTERS.Anthropic("m", key, sign_in=given)


SIGNED_IN = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "email": "someone@example.invalid"}


class Ran:
    """Stands for running the claude command: first the sign-in check, then the questions (kept in calls)."""

    def __init__(self, result=None, out=None, fail=None, signed_in=SIGNED_IN, source="none"):
        lines = [{"type": "system", "subtype": "init", "apiKeySource": source}, {"type": "assistant"}, result]
        self.out = out if out is not None else "\n".join(json.dumps(line) for line in lines)
        self.fail, self.calls, self.checks, self.signed_in = fail, [], [], signed_in

    def __call__(self, command, **how):
        if command[1:3] == ["auth", "status"]:
            self.checks.append((command, how))
            said = self.signed_in if isinstance(self.signed_in, str) else json.dumps(self.signed_in)
            return subprocess.CompletedProcess(command, 0, said, "")
        self.calls.append((command, how))
        if self.fail:
            raise self.fail
        return subprocess.CompletedProcess(command, 0, self.out, "")


def result(**more):
    return {"type": "result", "is_error": False, "result": "{}", "usage": {"input_tokens": 3, "cache_creation_input_tokens": 10,
            "cache_read_input_tokens": 100, "output_tokens": 8},
            "modelUsage": {"claude-haiku-4-5": {"costUSD": 0.0001}, "claude-sonnet-5-6": {"costUSD": 0.01}}, **more}


class ClaudeCode(unittest.TestCase):
    def model(self, ran):
        env = {"PATH": "/bin", "HOME": "/h", "ANTHROPIC_API_KEY": "sk-live", "CLAUDE_CODE_USE_BEDROCK": "1", "AWS_BEARER_TOKEN_BEDROCK": "t",
               "CLAUDE_CODE_API_KEY_FILE_DESCRIPTOR": "3"}
        return ADAPTERS.ClaudeCode("claude-sonnet-5-6", runner=ran, env=env)

    def test_it_runs_with_nothing_but_the_plan_sign_in(self):
        ran = Ran(result())
        model = self.model(ran)
        out = model.chat(**ASK)
        command, how = ran.calls[0]
        self.assertEqual(command[:2], ["claude", "-p"])
        for flag, value in (("--model", "claude-sonnet-5-6"), ("--system-prompt", "read"), ("--tools", ""), ("--setting-sources", ""),
                            ("--input-format", "stream-json"), ("--output-format", "stream-json"), ("--effort", "medium")):
            self.assertEqual(command[command.index(flag) + 1], value, flag)
        for flag in ("--verbose", "--no-session-persistence", "--disable-slash-commands", "--strict-mcp-config"):
            self.assertIn(flag, command)
        self.assertEqual(sorted(how["env"]), ["HOME", "PATH"])  # no key and no cloud switch, so nothing can bill
        self.assertNotEqual(how["cwd"], str(ROOT))
        self.assertEqual(json.loads(how["input"]), {"type": "user", "message": {"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": B64}},
            {"type": "text", "text": "the page"}]}})
        self.assertEqual((out["text"], out["usage"]), ("{}", {"inputTokens": 113, "outputTokens": 8}))
        self.assertEqual(model.id, "claude-code:claude-sonnet-5-6")

    def test_errors(self):
        cases = [(Ran(result(is_error=True, result="You have hit your usage limit")), MODEL.QuotaExceeded),
                 (Ran(result(is_error=True, result="You've hit your session limit, resets 3pm")), MODEL.QuotaExceeded),
                 (Ran(result(is_error=True, result="You've hit your weekly limit")), MODEL.QuotaExceeded),
                 (Ran(result(is_error=True, result="x", api_error_status=429)), MODEL.QuotaExceeded),
                 (Ran(result(is_error=True, result="API error 500", api_error_status=500)), MODEL.Timeout),
                 (Ran(result(modelUsage={"claude-haiku-5-5": {"costUSD": 1}})), MODEL.ModelGone),  # not the model we named
                 (Ran(result(result="  ")), MODEL.BadOutput),
                 (Ran(out="not json"), MODEL.BadOutput),
                 (Ran(fail=subprocess.TimeoutExpired("claude", 1)), MODEL.Timeout),
                 (Ran(fail=FileNotFoundError("claude")), MODEL.ModelGone)]
        for number, (ran, expected) in enumerate(cases):
            with self.subTest(case=number), self.assertRaises(expected):
                self.model(ran).chat(**ASK)

    def test_nothing_is_asked_unless_the_plan_is_what_is_signed_in(self):
        for signed_in in ({**SIGNED_IN, "authMethod": "console"}, {**SIGNED_IN, "apiProvider": "bedrock"},
                          {"loggedIn": False}, "not json", "[1]"):
            ran = Ran(result(), signed_in=signed_in)
            with self.subTest(signed_in=signed_in), self.assertRaises(MODEL.ModelGone) as caught:
                self.model(ran).chat(**ASK)
            self.assertEqual(ran.calls, [])
            self.assertNotIn("example.invalid", str(caught.exception))

    def test_the_sign_in_is_checked_once_and_the_key_source_every_time(self):
        ran = Ran(result())
        model = self.model(ran)
        model.chat(**ASK)
        model.chat(**ASK)
        self.assertEqual((len(ran.checks), len(ran.calls)), (1, 2))
        self.assertEqual(sorted(ran.checks[0][1]["env"]), ["HOME", "PATH"])
        for source in ("/login managed key", "ANTHROPIC_API_KEY", None):
            with self.subTest(source=source), self.assertRaises(MODEL.ModelGone):
                self.model(Ran(result(), source=source)).chat(**ASK)
        with self.assertRaises(MODEL.ModelGone):  # a key named and no result: still not worth a second try
            self.model(Ran(None, source="ANTHROPIC_API_KEY")).chat(**ASK)

    def test_a_result_that_names_no_model_is_not_called_a_missing_model(self):
        for used in ({}, None, [], {"claude-x": 7}):
            with self.subTest(used=used), self.assertRaises(MODEL.BadOutput):
                self.model(Ran(result(modelUsage=used))).chat(**ASK)

    def test_one_question_at_a_time(self):
        with self.assertRaises(ValueError):
            self.model(Ran(result())).chat(system="s", messages=[{"role": "user", "content": "a"}] * 2, max_output_tokens=5)


class Handler(BaseHTTPRequestHandler):
    seen = []

    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        Handler.seen.append((self.path, self.headers.get("authorization")))
        if self.path == "/slow/chat/completions":
            time.sleep(1.0)
        if self.path == "/trickle/chat/completions":
            self.send_response(200)
            self.send_header("content-length", "40")
            self.end_headers()
            try:
                for _ in range(40):
                    self.wfile.write(b" ")
                    self.wfile.flush()
                    time.sleep(0.2)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        if self.path == "/moved/chat/completions":
            self.send_response(307)
            self.send_header("location", "/elsewhere")
            self.send_header("content-length", "0")
            self.end_headers()
            return
        status = 503 if self.path == "/busy/chat/completions" else 200
        body = json.dumps(OpenAICompatible.REPLY).encode()
        try:
            self.send_response(status)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *args):
        pass


class TheRealSender(unittest.TestCase):
    """The one part the recorded replies leave out, against a server on this computer."""

    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def model(self, path, **how):
        return ADAPTERS.OpenAICompatible("m", self.url + path, api_key="k-secret", **how)

    def test_a_reply_and_a_refusal(self):
        self.assertEqual(self.model("/ok").chat(**ASK)["text"], "ok")
        with self.assertRaises(MODEL.Timeout):
            self.model("/busy").chat(**ASK)

    def test_a_redirect_is_not_followed_so_the_key_stays(self):
        Handler.seen.clear()
        with self.assertRaises(MODEL.BadOutput):
            self.model("/moved").chat(**ASK)
        self.assertEqual([path for path, _ in Handler.seen], ["/moved/chat/completions"])

    def test_the_time_limit_is_for_the_whole_call(self):
        started = time.monotonic()
        with self.assertRaises(MODEL.Timeout):
            self.model("/trickle", timeout=0.6).chat(**ASK)  # a byte every 0.2 s for 8 s
        self.assertLess(time.monotonic() - started, 3)

    def test_too_slow_and_nobody_there(self):
        with self.assertRaises(MODEL.Timeout):
            self.model("/slow", timeout=0.2).chat(**ASK)
        with self.assertRaises(MODEL.Timeout):
            ADAPTERS.OpenAICompatible("m", "http://127.0.0.1:1/v1").chat(**ASK)


class Untidy(unittest.TestCase):
    """Whatever a provider sends back, only the four errors come out."""

    def test_every_adapter_and_every_odd_reply(self):
        deep = b"[" * 200000 + b"]" * 200000
        replies = [b"", b"null", b"7", b'"x"', b"[1]", b"{}", deep, {"errors": 5}, {"errors": [{"code": [1]}]},
                   {"errors": [7]}, {"success": False, "errors": {"code": 1}}, {"result": 5}, {"result": {"choices": 5}},
                   {"result": {"response": None, "usage": 5}}, {"choices": {"0": 1}}, {"choices": [5]}, {"choices": [{"message": 5}]},
                   {"content": 5}, {"content": [5], "stop_reason": "end_turn"}, {"stop_reason": ["end_turn"]},
                   {"choices": [{"message": {"content": ["a"]}}], "usage": {"prompt_tokens": "many"}}]
        makers = [lambda sent: ADAPTERS.WorkersAI("m", "a", "t", send=sent),
                  lambda sent: ADAPTERS.OpenAICompatible("m", "http://x/v1", send=sent),
                  lambda sent: ADAPTERS.Anthropic("m", "k", send=sent)]
        for number, make in enumerate(makers):
            for status in (200, 400, 500):
                for index, reply in enumerate(replies):
                    with self.subTest(adapter=number, status=status, reply=index):
                        try:
                            make(Sent(reply, status)).chat(**ASK)
                        except MODEL.ModelError:
                            pass
        lines = [{"type": "result", "modelUsage": [1]}, {"type": "result", "modelUsage": {"m": {"costUSD": "x"}, "n": {}}},
                 {"type": "result", "result": [1], "usage": 5}, {"type": "result", "is_error": True, "api_error_status": "x", "result": 5}]
        for line in [deep.decode(), "[1]", *map(json.dumps, lines)]:
            with self.subTest(claude=line[:60]), self.assertRaises(MODEL.ModelError):
                ADAPTERS.ClaudeCode("m", runner=Ran(out=line), env={}).chat(**ASK)

    def test_every_odd_reply_while_signing_in(self):
        replies = [b"", b"null", b"7", b"[1]", b"{}", b"[" * 200000 + b"]" * 200000, {"error": 5}, {"error": {"type": 5}},
                   {"access_token": "t", "expires_in": 10 ** 400}, {"access_token": ["t"], "expires_in": 5}]
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        for at in ("identity", "exchange", "message"):
            for status in (200, 400, 500):
                for index, reply in enumerate(replies):
                    with self.subTest(at=at, status=status, reply=index):
                        sent = OnGoogle(**{at: (status, reply)})
                        sign_in = ADAPTERS.GoogleSignIn("fdrl_1", "org", send=sent)
                        try:
                            ADAPTERS.Anthropic("m", None, send=sent, sign_in=sign_in).chat(**ASK)
                        except MODEL.ModelError:
                            pass

    def test_a_key_given_twice_in_a_provider_reply_is_not_settled_by_us(self):
        raw = b'{"success": true, "result": {"response": {"values": 1, "values": 2}}}'
        with self.assertRaises(MODEL.BadOutput):
            ADAPTERS.WorkersAI("m", "a", "t", send=Sent(raw)).chat(**ASK)

    def test_the_quota_wording_is_found_wherever_it_stands(self):
        for words in ("You have used up your Daily Free Allocation", "x" * 500 + " daily free allocation"):
            reply = {"success": False, "errors": [{"message": words}]}
            with self.subTest(words=words[-40:]), self.assertRaises(MODEL.QuotaExceeded):
                ADAPTERS.WorkersAI("m", "a", "t", send=Sent(reply, 429)).chat(**ASK)


class Keys(unittest.TestCase):
    """A key is never put in an error's words, however it was pasted."""

    MAKERS = (lambda key: ADAPTERS.WorkersAI("m", "a", key, send=Sent(b"")),
              lambda key: ADAPTERS.OpenAICompatible("m", "http://127.0.0.1:1/v1", api_key=key),
              lambda key: ADAPTERS.Anthropic("m", key, send=Sent(b"")))

    def test_a_space_or_line_end_around_it_is_dropped(self):
        for number, make in enumerate(self.MAKERS):
            with self.subTest(adapter=number):
                self.assertEqual(make("  SECRET-1 \r\n").secret, "SECRET-1")

    def test_anything_a_header_cannot_carry_is_refused_without_showing_it(self):
        for number, make in enumerate(self.MAKERS):
            for key in ("SECRET\nSECRET", "SECRET SECRET", "SECRET\u00e9", "SECRET\u2603", "SECRET\x00", "   "):
                with self.subTest(adapter=number, key=repr(key)), self.assertRaises(ValueError) as caught:
                    make(key)
                self.assertNotIn("SECRET", repr(caught.exception))

    def test_the_sender_itself_shows_nothing_of_a_header(self):
        with self.assertRaises(ValueError) as caught:
            ADAPTERS.send("http://127.0.0.1:1/", {"authorization": "Bearer SECRET\n"}, b"{}", 1)
        self.assertNotIn("SECRET", repr(caught.exception))


class FromTheEnvironment(unittest.TestCase):
    def test_each_provider(self):
        env = {"CHAT_PROVIDER": "claude-code", "CHAT_MODEL": "claude-sonnet-5-6",
               "SECOND_CHAT_PROVIDER": "claude-code", "SECOND_CHAT_MODEL": "claude-haiku-5-5"}
        self.assertEqual(ADAPTERS.from_env(env).id, "claude-code:claude-sonnet-5-6")
        self.assertEqual(ADAPTERS.from_env(env, "SECOND_CHAT").id, "claude-code:claude-haiku-5-5")
        self.assertIsNone(ADAPTERS.from_env({}, "SECOND_CHAT"))
        for provider, more in (("workers-ai", {"CLOUDFLARE_ACCOUNT_ID": "a", "CLOUDFLARE_API_TOKEN": "t"}),
                               ("openai-compatible", {"OPENAI_BASE_URL": "http://localhost:11434/v1"}),
                               ("anthropic", {"ANTHROPIC_API_KEY": "k"})):
            self.assertEqual(ADAPTERS.from_env({"CHAT_PROVIDER": provider, "CHAT_MODEL": "m", **more}).id, f"{provider}:m")

    def test_claude_with_no_key_from_google(self):
        env = {"CHAT_PROVIDER": "anthropic", "CHAT_MODEL": "m", "ANTHROPIC_FEDERATION_RULE_ID": " fdrl_1\n",
               "ANTHROPIC_ORGANIZATION_ID": "org ", "ANTHROPIC_WORKSPACE_ID": "wrkspc_3"}
        made = ADAPTERS.from_env(env)
        self.assertEqual((made.id, made.secret), ("anthropic:m", None))
        self.assertEqual((made.sign_in.rule, made.sign_in.organization, made.sign_in.service_account, made.sign_in.workspace),
                         ("fdrl_1", "org", None, "wrkspc_3"))
        keyed = ADAPTERS.from_env({**env, "ANTHROPIC_API_KEY": "k"})  # a key wins, as in Anthropic's own SDKs
        self.assertEqual((keyed.secret, keyed.sign_in), ("k", None))
        with self.assertRaisesRegex(ValueError, "ANTHROPIC_ORGANIZATION_ID"):
            ADAPTERS.from_env({**env, "ANTHROPIC_ORGANIZATION_ID": " "})
        with self.assertRaisesRegex(ValueError, "ANTHROPIC_API_KEY.*ANTHROPIC_FEDERATION_RULE_ID"):
            ADAPTERS.from_env({"CHAT_PROVIDER": "anthropic", "CHAT_MODEL": "m"})

    def test_what_is_missing_is_named_and_no_value_is_shown(self):
        for env, word in (({"CHAT_PROVIDER": "nobody", "CHAT_MODEL": "m"}, "nobody"),
                          ({"CHAT_PROVIDER": "anthropic"}, "CHAT_MODEL"),
                          ({"CHAT_PROVIDER": "anthropic", "CHAT_MODEL": "m"}, "ANTHROPIC_API_KEY"),
                          ({"CHAT_PROVIDER": "workers-ai", "CHAT_MODEL": "m", "CLOUDFLARE_API_TOKEN": "t-secret"}, "CLOUDFLARE_ACCOUNT_ID")):
            with self.subTest(env=env), self.assertRaises(ValueError) as caught:
                ADAPTERS.from_env(env)
            self.assertIn(word, str(caught.exception))
            self.assertNotIn("t-secret", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
