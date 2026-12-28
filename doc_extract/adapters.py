"""The four adapters behind the model interface (SPEC section 8). No package is used: plain HTTPS, and the claude
command for Claude Code. Keys come from the environment and are never put in an error's words. Whatever a provider
sends back, only the four errors of model.py come out.
"""
import base64
import http.client
import json
import logging
import os
import re
import subprocess
import tempfile
import threading
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

from .model import BadOutput, ModelGone, QuotaExceeded, Timeout, once_each

SETTINGS = Path(__file__).resolve().parents[1] / "config" / "settings.toml"
METADATA = "http://metadata.google.internal/computeMetadata/v1/"  # answers only from inside Google's machines


class _Stay(urllib.request.HTTPRedirectHandler):
    """A redirect is not followed: it would carry the key to wherever it points."""

    def redirect_request(self, *args):
        return None


_OPENER = urllib.request.build_opener(_Stay)


def _all(reply, deadline):
    """The whole reply, given up when the call as a whole has taken too long: a socket's own limit is for each wait."""
    parts = []
    while part := reply.read1(65536):
        parts.append(part)
        if time.monotonic() > deadline:
            raise TimeoutError
    return b"".join(parts)


def send(url, headers, body, timeout):
    """(status, reply bytes) of one POST, or of one GET when there is no body."""
    deadline = time.monotonic() + timeout
    try:
        request = urllib.request.Request(url, data=body, headers={"user-agent": "doc-extract", **headers},
                                         method="GET" if body is None else "POST")
        try:
            with _OPENER.open(request, timeout=timeout) as reply:
                return reply.status, _all(reply, deadline)
        except urllib.error.HTTPError as error:
            with error:
                return error.code, _all(error, deadline)
    except (OSError, http.client.HTTPException) as error:
        raise Timeout(f"no reply: {type(error).__name__}") from None
    except ValueError:  # the library's own words would quote the header, key and all
        raise ValueError("the request could not be made: check the address and the key") from None


def _json(raw):
    try:
        return json.loads(raw, object_pairs_hook=once_each)
    except (ValueError, RecursionError):
        return None


def _key(secret):
    """A key as a header can carry it. The words of the error never hold it."""
    secret = secret.strip()
    if not secret or not all("!" <= character <= "~" for character in secret):
        raise ValueError("the key is empty, or holds a space, a line break or a character a header cannot carry")
    return secret


def _usage(found, names_in, name_out):
    """The provider's own count, or None: a count we make up would pass for a measured one."""
    if not isinstance(found, dict):
        return None
    given = [found.get(name) for name in names_in]
    out = found.get(name_out)
    if not isinstance(given[0], int) or not isinstance(out, int):
        return None
    return {"inputTokens": sum(n for n in given if isinstance(n, int)), "outputTokens": out}


def _openai_message(message):
    images = message.get("images")
    if not images:
        return {"role": message["role"], "content": message["content"]}
    pictures = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}
                for png in images]
    return {"role": message["role"], "content": [{"type": "text", "text": message["content"]}, *pictures]}


def _claude_message(message):
    images = message.get("images")
    if not images:
        return {"role": message["role"], "content": message["content"]}
    pictures = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(png).decode()}}
                for png in images]
    return {"role": message["role"], "content": [*pictures, {"type": "text", "text": message["content"]}]}


class _Http:
    """What the three web adapters share: one POST, and the latency of it."""

    def __init__(self, model, send, timeout, secret=None):
        self.model, self.send, self.timeout = model, send, timeout
        self.secret = None if secret is None else _key(secret)

    def _post(self, url, headers, body, timeout=None):
        started = time.monotonic()
        status, raw = self.send(url, {"content-type": "application/json", **headers}, json.dumps(body).encode(),
                                self.timeout if timeout is None else timeout)
        return status, raw, int((time.monotonic() - started) * 1000)

    def _words(self, status, raw, hide=None):
        text = raw.decode(errors="replace")
        for secret in (self.secret, hide):
            if secret:
                text = text.replace(secret, "[key]")
        return f"HTTP {status}: {text[:300]}"

    def _refused(self, status, raw, hide=None):
        """An error from an OpenAI-style or Anthropic endpoint, as one of the four types."""
        words, lower = self._words(status, raw, hide), raw.decode(errors="replace").lower()
        # Anthropic's words for a limit set by us, or by its tier: platform.claude.com/docs/en/api/rate-limits (read 2026-12-26)
        if status == 402 or re.search("insufficient_quota|exceeded your current quota|credit balance|daily free allocation|"
                                      "reached your specified (workspace )?api usage limits|enforced_spend_limit_reached", lower):
            return QuotaExceeded(words)
        if status in (401, 403, 410) or status == 404 and "model" in lower:  # not there, or not ours to use
            return ModelGone(words)
        if status in (408, 429) or status >= 500:
            return Timeout(words)
        return BadOutput(words)


class WorkersAI(_Http):
    """Cloudflare Workers AI over HTTPS: the live demo.
    Codes: https://developers.cloudflare.com/workers-ai/platform/errors/ (read 2026-12-24)."""

    def __init__(self, model, account, token, send=send, timeout=180):
        super().__init__(model, send, timeout, token)
        self.id = f"workers-ai:{model}"
        self.url = f"https://api.cloudflare.com/client/v4/accounts/{account.strip()}/ai/run/{model}"

    def chat(self, system, messages, max_output_tokens, temperature=None, json_schema=None):
        body = {"messages": [{"role": "system", "content": system}, *map(_openai_message, messages)], "max_tokens": max_output_tokens}
        if temperature is not None:
            body["temperature"] = temperature
        if "gemma-4" in self.model:  # it thinks by default, and can spend the whole reply on it (sample 1, 2026-12-17)
            body["chat_template_kwargs"] = {"enable_thinking": False}
        status, raw, latency = self._post(self.url, {"authorization": f"Bearer {self.secret}"}, body)
        data = _json(raw)
        if status != 200 or not isinstance(data, dict) or data.get("success") is False:
            raise self._cloudflare(status, data, raw)
        inner = data["result"] if isinstance(data.get("result"), dict) else data
        usage = _usage(inner.get("usage"), ["prompt_tokens"], "completion_tokens")
        try:
            text = inner["response"] if "response" in inner else inner["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            text = None
        if isinstance(text, (dict, list)):
            text = json.dumps(text)
        if not isinstance(text, str) or not text:
            raise BadOutput("Workers AI returned no text", usage)
        return {"text": text, "usage": usage, "latencyMs": latency}

    def _cloudflare(self, status, data, raw):
        errors = data.get("errors") if isinstance(data, dict) else None
        errors = errors if isinstance(errors, list) else []
        codes = {e["code"] for e in errors if isinstance(e, dict) and isinstance(e.get("code"), int)}
        words = self._words(status, raw)
        if codes & {3036, 4006} or "daily free allocation" in raw.decode(errors="replace").lower():
            return QuotaExceeded(words)
        if status in (401, 403, 410) or codes & {5028, 5007, 3042}:
            return ModelGone(words)
        if status in (408, 429) or status >= 500 or codes & {3007, 3008, 3040}:
            return Timeout(words)
        return BadOutput(words)


class OpenAICompatible(_Http):
    """OpenAI, Azure OpenAI, Ollama and anything else with /chat/completions."""

    def __init__(self, model, base_url, api_key=None, send=send, timeout=180):
        super().__init__(model, send, timeout, api_key or None)
        self.id = f"openai-compatible:{model}"
        self.url = base_url.rstrip("/") + "/chat/completions"
        # What this model has turned out to want. OpenAI's reasoning models reject max_tokens, and a temperature other
        # than their own (developers.openai.com, Chat Completions, read 2026-12-27); most other servers know only max_tokens.
        self.length, self.warmth = "max_tokens", True

    def chat(self, system, messages, max_output_tokens, temperature=None, json_schema=None):
        sent = [{"role": "system", "content": system}, *map(_openai_message, messages)]
        while True:  # at most twice more: each turn gives up one of the two settings
            body = {"model": self.model, "messages": sent, self.length: max_output_tokens}
            if temperature is not None and self.warmth:
                body["temperature"] = temperature
            status, raw, latency = self._post(self.url, {"authorization": f"Bearer {self.secret}"} if self.secret else {}, body)
            turned_away = _setting_turned_away(status, raw)
            if turned_away == "max_tokens" and "max_tokens" in body:
                self.length = "max_completion_tokens"
            elif turned_away == "temperature" and "temperature" in body:
                self.warmth = False
            else:
                break
        if status != 200:
            raise self._refused(status, raw)
        data = _json(raw)
        usage = _usage(data.get("usage") if isinstance(data, dict) else None, ["prompt_tokens"], "completion_tokens")
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            text = None
        if not isinstance(text, str) or not text:
            raise BadOutput("the endpoint returned no message text", usage)
        return {"text": text, "usage": usage, "latencyMs": latency}


def _setting_turned_away(status, raw):
    """The setting an OpenAI-style endpoint says it will not take, or None."""
    if status != 400:
        return None
    data = _json(raw)
    error = data.get("error") if isinstance(data, dict) else None
    param = error.get("param") if isinstance(error, dict) else None
    return "max_tokens" if param == "max_tokens" or b"max_completion_tokens" in raw else param


def _sign_in_failed(who, status, said=""):
    words = f"sign-in: {who} said HTTP {status}{said}"
    if status == 200:
        return BadOutput(words + " with nothing that can be used")
    return Timeout(words) if status in (408, 429) or status >= 500 else ModelGone(words)


class GoogleSignIn:
    """Claude with no stored key, from a Google machine only (workload identity federation). The machine's service
    account asks Google for a signed statement of who it is, and Anthropic trades it for a token that soon ends. Which
    account gets in, and into which workspace, is a rule kept in the Claude Console. None of the ids is a secret.

    The wire shape is that of Anthropic's Python SDK (anthropic/lib/credentials, read 2026-12-27); its setup guide
    leaves the two beta headers out: https://platform.claude.com/docs/en/manage-claude/wif-providers/gcp
    """
    AUDIENCE = "https://api.anthropic.com"
    BETA = "oauth-2025-04-20"  # goes with every call made with the token
    SECONDS = 5  # for each of the two calls
    SPARE = 60  # a token this close to its end is not used again

    def __init__(self, rule, organization, service_account=None, workspace=None, send=send, clock=time.monotonic):
        self.rule, self.organization = rule, organization
        self.service_account, self.workspace = service_account or None, workspace or None
        self.send, self.clock = send, clock
        self._held, self._until = None, 0
        self._failed, self._why = 0, None  # how many sign-ins have failed, and the last one's error
        self._lock = threading.Lock()  # those asking at once share one sign-in, or its failure

    def token(self, base_url, seconds):
        """A token to call with. seconds: what the whole call has; waiting for another's sign-in is part of it."""
        failed, began = self._failed, time.monotonic()
        if not self._lock.acquire(timeout=seconds):
            raise Timeout("signing in took all the time the call had")
        try:
            if self._held is None or self.clock() > self._until:
                if self._failed != failed:  # it failed while we waited: no use asking again at once
                    raise type(self._why)(str(self._why))
                left = seconds - round(time.monotonic() - began)
                if left <= 0:
                    raise Timeout("signing in took all the time the call had")
                try:
                    self._held, self._until = self._new(base_url, min(left, self.SECONDS))
                except (BadOutput, ModelGone, Timeout) as error:
                    self._failed, self._why = self._failed + 1, error
                    logging.warning("could not sign in to Anthropic: %s", error)  # its words hold nothing secret
                    raise
            return self._held
        finally:
            self._lock.release()

    def forget(self, token):
        """The API turned this token away: sign in again next time."""
        with self._lock:
            if self._held == token:
                self._held = None

    def _step(self, who, *call):
        try:
            return self.send(*call)
        except Timeout as error:  # say which of the two stayed silent: the first real call has to be read from a log
            raise Timeout(f"sign-in: {who}: {error}") from None

    def _new(self, base_url, seconds):
        status, raw = self._step("Google", f"{METADATA}instance/service-accounts/default/identity?audience={self.AUDIENCE}&format=full",
                                 {"metadata-flavor": "Google"}, None, seconds)
        statement = raw.decode("ascii", "replace").strip()
        if status != 200 or not statement or not all("!" <= character <= "~" for character in statement):
            raise _sign_in_failed("Google", status)
        asked = {"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": statement,
                 "federation_rule_id": self.rule, "organization_id": self.organization,
                 "service_account_id": self.service_account, "workspace_id": self.workspace}
        status, raw = self._step("Anthropic", f"{base_url}/oauth/token",
                                 {"content-type": "application/json", "anthropic-beta": f"{self.BETA},oidc-federation-2026-04-01"},
                                 json.dumps({name: value for name, value in asked.items() if value}).encode(), seconds)
        said = _json(raw)
        said = said if isinstance(said, dict) else {}
        if status == 200:
            token, lasts = said.get("access_token"), said.get("expires_in")
            if isinstance(token, str) and type(lasts) is int and 0 < lasts <= 86400:  # a day is the most it can be set to
                try:
                    return _key(token), self.clock() + lasts - self.SPARE
                except ValueError:
                    pass
        # Only the error's one-word type is repeated: its message could quote what was sent.
        kind = said.get("error", {}).get("type") if isinstance(said.get("error"), dict) else None
        raise _sign_in_failed("Anthropic", status, f" {kind}" if isinstance(kind, str) and kind.isidentifier() else "")


class Anthropic(_Http):
    """Anthropic's Messages API, with a key or signed in from a Google machine. Tested on recorded replies only.

    No temperature is sent: current Claude models refuse one. No fallback model is asked for either: the two readings
    must come from the two models we named, or agreeing would not mean what the report says it means.
    """

    def __init__(self, model, api_key, base_url="https://api.anthropic.com/v1", send=send, timeout=180, sign_in=None):
        """api_key, or sign_in (a GoogleSignIn) with None for the key."""
        if (api_key is None) == (sign_in is None):
            raise ValueError("give a key or a sign-in, one of the two")
        super().__init__(model, send, timeout, api_key)
        self.sign_in = sign_in
        self.id = f"anthropic:{model}"
        self.base = base_url.rstrip("/")
        self.url = self.base + "/messages"

    def _way_in(self):
        """(the headers that say who is calling, the token if one was signed in for, the seconds left to call in)."""
        if self.sign_in is None:
            return {"x-api-key": self.secret}, None, self.timeout
        started = self.sign_in.clock()
        token = self.sign_in.token(self.base, self.timeout)
        left = self.timeout - round(self.sign_in.clock() - started)  # signing in is part of the call's time
        if left <= 0:
            raise Timeout("signing in took all the time the call had")
        return {"authorization": f"Bearer {token}", "anthropic-beta": self.sign_in.BETA}, token, left

    def chat(self, system, messages, max_output_tokens, temperature=None, json_schema=None):
        body = {"model": self.model, "system": system, "messages": [_claude_message(m) for m in messages], "max_tokens": max_output_tokens}
        way_in, token, seconds = self._way_in()
        status, raw, latency = self._post(self.url, {**way_in, "anthropic-version": "2023-06-01"}, body, seconds)
        if status != 200:
            if status == 401 and token:
                self.sign_in.forget(token)
            raise self._refused(status, raw, token)
        data = _json(raw)
        if not isinstance(data, dict):
            raise BadOutput("Anthropic did not return JSON")
        usage = _usage(data.get("usage"), ["input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"], "output_tokens")
        if data.get("stop_reason") not in ("end_turn", "stop_sequence"):
            raise BadOutput(f"the reply stopped early: {data.get('stop_reason')}", usage)
        blocks = data.get("content") if isinstance(data.get("content"), list) else []
        text = "".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict) and b.get("type") == "text")
        if not text:
            raise BadOutput("Anthropic returned no text", usage)
        return {"text": text, "usage": usage, "latencyMs": latency}


class ClaudeCode:
    """Claude through the claude command, on the owner's Mac: the published results. From samples 1 and 2.

    No tools, settings, session or project files, and no key or cloud switch around it. Nothing is sent unless the
    command says a claude.ai plan is signed in (a key stored by /login would bill, and no flag turns it off), and a
    reply made with a key is refused. Use beyond the plan could still bill if the account has extra usage switched on.
    Claude Code adds its own short context block (the signed-in email address and the folder), so it is for made-up
    documents only.
    """

    def __init__(self, model, runner=subprocess.run, env=None, timeout=180, effort="medium"):
        self.model, self.runner, self.timeout, self.effort = model, runner, timeout, effort
        self.id = f"claude-code:{model}"
        env = os.environ if env is None else env
        stripped = ("ANTHROPIC_", "CLAUDE_CODE_USE_", "CLAUDE_CODE_API_KEY", "AWS_BEARER_TOKEN")
        self.env = {k: v for k, v in env.items() if not k.startswith(stripped)}
        self.plan = False  # not yet asked

    def chat(self, system, messages, max_output_tokens, temperature=None, json_schema=None):
        if len(messages) != 1 or messages[0]["role"] != "user":
            raise ValueError("this adapter asks one question at a time")
        command = ["claude", "-p", "--model", self.model, "--effort", self.effort, "--system-prompt", system, "--tools", "",
                   "--setting-sources", "", "--strict-mcp-config", "--input-format", "stream-json", "--output-format",
                   "stream-json", "--verbose", "--no-session-persistence", "--disable-slash-commands"]
        line = json.dumps({"type": "user", "message": _claude_message(messages[0])}) + "\n"
        if not self.plan:
            self._check_the_plan()
        started = time.monotonic()
        run = self._run(command, input=line)
        latency = int((time.monotonic() - started) * 1000)
        lines = [found for found in map(_json, run.stdout.splitlines()) if isinstance(found, dict)]
        init = next((found for found in lines if found.get("type") == "system" and found.get("subtype") == "init"), None)
        if init is not None and init.get("apiKeySource") != "none":
            raise ModelGone("claude used an API key, not the plan: ask nothing more until that is changed")
        results = [found for found in lines if found.get("type") == "result"]
        if not results:
            raise BadOutput(f"claude gave no result (exit {run.returncode}): {(run.stderr or '')[:200]}")
        if init is None:
            raise BadOutput("claude did not say how it was signed in")
        return {**self._read(results[-1]), "latencyMs": latency}

    def _run(self, command, **how):
        try:
            with tempfile.TemporaryDirectory(prefix="claude-code-") as empty:  # empty on purpose
                return self.runner(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   timeout=self.timeout, cwd=empty, env=self.env, **how)
        except subprocess.TimeoutExpired:
            raise Timeout(f"no answer in {self.timeout} s") from None
        except OSError as error:
            raise ModelGone(f"claude could not be run: {type(error).__name__}") from None

    def _check_the_plan(self):
        """Asked once, before anything is sent. The answer holds the account's details, so none of it is repeated."""
        said = _json(self._run(["claude", "auth", "status"]).stdout or "")
        if not isinstance(said, dict) or said.get("authMethod") != "claude.ai" or said.get("apiProvider") != "firstParty":
            raise ModelGone("claude is not signed in with a claude.ai plan here, so nothing was sent")
        self.plan = True

    def _read(self, data):
        text = str(data.get("result") or "")
        if data.get("is_error"):
            status, words = data.get("api_error_status"), f"claude: {text[:200]}"
            if status == 429 or re.search(r"usage limit|rate limit|quota|limit reached|hit your [a-z ]{0,20}limit", text, re.I):
                raise QuotaExceeded(words)
            if status in (401, 403, 404):
                raise ModelGone(words)
            if isinstance(status, int) and status >= 500 or "overloaded" in text.lower():
                raise Timeout(words)
            raise BadOutput(words)
        usage = _usage(data.get("usage"), ["input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"], "output_tokens")
        # A small helper model can be listed beside the one that answered; the answer cost the most.
        used = data.get("modelUsage")
        costs = {name: entry.get("costUSD") for name, entry in used.items() if isinstance(entry, dict)} if isinstance(used, dict) else {}
        if not costs:
            raise BadOutput("claude did not say which model answered", usage)
        by = max(costs, key=lambda name: costs[name] if isinstance(costs[name], (int, float)) else 0)
        if by != self.model:
            raise ModelGone(f"{by} answered, not {self.model}")
        if not text.strip():
            raise BadOutput("the reply is empty", usage)
        return {"text": text, "usage": usage}


def from_env(env, prefix="CHAT", timeout=None):
    """The adapter the environment names, or None when it names none. {prefix}_PROVIDER and {prefix}_MODEL choose it."""
    provider = env.get(f"{prefix}_PROVIDER")
    if not provider:
        return None

    def need(name):
        if not env.get(name):
            raise ValueError(f"{name} is not set")
        return env[name]

    if timeout is None:
        with open(SETTINGS, "rb") as handle:
            timeout = tomllib.load(handle)["model"]["timeout_seconds"]
    model = need(f"{prefix}_MODEL")
    if provider == "claude-code":
        return ClaudeCode(model, env=env, timeout=timeout)
    if provider == "workers-ai":
        return WorkersAI(model, need("CLOUDFLARE_ACCOUNT_ID"), need("CLOUDFLARE_API_TOKEN"), timeout=timeout)
    if provider == "openai-compatible":
        return OpenAICompatible(model, need("OPENAI_BASE_URL"), env.get("OPENAI_API_KEY"), timeout=timeout)
    if provider == "anthropic":
        if env.get("ANTHROPIC_API_KEY"):  # a key wins over signing in, as in Anthropic's own SDKs
            return Anthropic(model, env["ANTHROPIC_API_KEY"], timeout=timeout)
        ids = {name: env.get(f"ANTHROPIC_{name}", "").strip()
               for name in ("FEDERATION_RULE_ID", "ORGANIZATION_ID", "SERVICE_ACCOUNT_ID", "WORKSPACE_ID")}
        if not ids["FEDERATION_RULE_ID"]:
            raise ValueError("ANTHROPIC_API_KEY is not set (or, on a Google machine with no key, "
                             "ANTHROPIC_FEDERATION_RULE_ID and ANTHROPIC_ORGANIZATION_ID)")
        if not ids["ORGANIZATION_ID"]:
            raise ValueError("ANTHROPIC_ORGANIZATION_ID is not set")
        sign_in = GoogleSignIn(ids["FEDERATION_RULE_ID"], ids["ORGANIZATION_ID"], ids["SERVICE_ACCOUNT_ID"], ids["WORKSPACE_ID"])
        return Anthropic(model, None, timeout=timeout, sign_in=sign_in)
    raise ValueError(f"{prefix}_PROVIDER {provider!r} is not one of claude-code, workers-ai, openai-compatible, anthropic")
