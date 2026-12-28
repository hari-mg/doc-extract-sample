"""Live reading on the web (SPEC sections 7, 9 and 10): live.Service behind FastAPI. Run it with
.venv/bin/python -B -m doc_extract.serve

GET /live says what a visitor can be told. POST /live takes a page number and the spoiling settings as a small piece of
JSON, never a picture, and answers one JSON line as each reader finishes and one with the outcome. Only our own pages
are answered (and the daily check, by its key). No access log is written: it would hold the visitors' addresses.

On Cloud Run only the forwarder is answered (edge/worker.js: Cloudflare, on the page's own address). It keeps out the
countries Anthropic does not serve, proves itself with FORWARDER_KEY, and names the visitor's address.

Everything is set by the environment:
  LIVE_READING=on                      off unless this is set; nothing below is then needed
  LIVE_FIRST_PROVIDER, LIVE_FIRST_MODEL, LIVE_SECOND_PROVIDER, LIVE_SECOND_MODEL   the two readers (adapters.py)
  ANTHROPIC_API_KEY                    for the anthropic provider; or, on Cloud Run and with no key,
  ANTHROPIC_FEDERATION_RULE_ID, ANTHROPIC_ORGANIZATION_ID, ANTHROPIC_SERVICE_ACCOUNT_ID, ANTHROPIC_WORKSPACE_ID
                                       the ids the Claude Console gives for signing in (none is a secret)
  VISITOR_SECRET                       hides visitors' addresses in the counts
  TURNSTILE_SECRET                     the bot check; on this machine BOT_CHECK=local takes the token "local" instead
  CHECK_KEY                            lets the daily check in without a bot check, for its one page
  FORWARDER_KEY                        the forwarder's secret; needed on Cloud Run
  LIVE_DB                              a file for the day's counts; in memory without it. On Cloud Run the counts
                                       are in Firestore (firestore.py) and this is not used
  LIVE_DATABASE_URL                    a PostgreSQL database for the day's counts, shared by several machines
                                       (postgres.py, requirements-postgres.txt); used before LIVE_DB, not on Cloud Run
  PAGE_ORIGINS, PORT
  HOST                                 where to listen; our container sets 0.0.0.0, else this machine only
"""
import asyncio
import hmac
import json
import logging
import os
import re

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from . import adapters, firestore, limits, live, postgres
from .model import Timeout

MOST_BODY = 1000  # bytes; the largest real request is about 150
BODY_SECONDS = 5  # for all of it to arrive: a request that stalls would hold one of the few places
ORIGIN = re.compile(r"(https?)://[a-z0-9.-]+(?::([0-9]{1,5}))?")  # as a browser sends it
PLAIN = {"cache-control": "no-store", "x-content-type-options": "nosniff"}
TEST_KEYS = ("1x0000", "2x0000", "3x0000")  # Turnstile's published test keys: the answer is fixed, whoever asks
NO_MONITORING = dict.fromkeys(("tracing", "metrics", "logs", "operation_spans", "auto_configure"), False)


class Off:
    """Live reading switched off: our pages are told so, and no reader, store or secret is needed."""

    def __init__(self, settings):
        self.settings = settings

    def status(self, caller):
        if caller.origin not in self.settings["origins"]:
            return 403, {"outcome": "refused"}
        return 200, {"state": "off"}

    def read(self, caller, request):
        ours = caller.origin in self.settings["origins"]
        return (503, iter([{"outcome": "off"}])) if ours else (403, iter([{"outcome": "refused"}]))


def build(env, store=None):
    """The service this environment asks for, or ValueError. store: a counter to use in place of the one the
    environment asks for."""
    settings = live.settings(env)
    for origin in settings["origins"] or [""]:
        found = ORIGIN.fullmatch(origin)
        if not found or (found[1], found[2]) in (("https", "443"), ("http", "80")):  # a browser leaves these out
            raise ValueError(f"PAGE_ORIGINS holds {origin!r}: give each as https://name, with no path and no *")
    if not settings["on"]:
        return Off(settings)
    cloud = bool(env.get("K_SERVICE"))  # set by Cloud Run
    secret, visitors, check_key = (env.get(name, "").strip()  # a pasted line break would match nothing
                                   for name in ("TURNSTILE_SECRET", "VISITOR_SECRET", "CHECK_KEY"))
    local = env.get("BOT_CHECK") == "local"
    if cloud and (local or secret.startswith(TEST_KEYS)):
        raise ValueError("on Cloud Run the bot check must be a real Turnstile secret: no stand-in and no test key")
    if local:
        passes = lambda token, address: token == "local"
    elif secret:
        passes = live.turnstile(secret)
    else:
        raise ValueError("TURNSTILE_SECRET is not set (or BOT_CHECK=local, on this machine only)")

    # A reader whose cost nothing counts would read as costing nothing. The day's budget counts Workers AI's Neurons;
    # a paid second reader is bounded by the day's count of readings, checked below against its price.
    if cloud and (env.get("LIVE_FIRST_PROVIDER") not in (None, "", "workers-ai")
                  or env.get("LIVE_SECOND_PROVIDER") not in (None, "", "workers-ai", "anthropic")):
        raise ValueError("on Cloud Run the first reader must be workers-ai and the second workers-ai or anthropic: "
                         "no other cost is counted")
    readers = []
    for prefix in ("LIVE_FIRST", "LIVE_SECOND"):
        reader = adapters.from_env(env, prefix, timeout=settings["timeout_seconds"])
        if reader is None:
            raise ValueError(f"{prefix}_PROVIDER is not set")
        readers.append(reader)
    worst = settings["readings_per_day"] * live.most_usd(readers[1], settings)
    if cloud and worst > settings["paid_usd_per_day_most"]:
        raise ValueError(f"the second reader could cost US${worst:.2f} a day, more than the US$"
                         f"{settings['paid_usd_per_day_most']:.2f} allowed (config/settings.toml)")
    if not visitors:
        raise ValueError("VISITOR_SECRET is not set")
    if cloud and not env.get("FORWARDER_KEY", "").strip():
        raise ValueError("FORWARDER_KEY is not set: on Cloud Run only the forwarder may be answered, or a visitor "
                         "from a country Anthropic does not serve could come straight here")
    limit = limits.Limits(store or _counter(env, cloud), settings, visitors)
    return live.Service(settings, limit, passes, *readers, check_key)


def _counter(env, cloud):
    if not cloud:
        url = env.get("LIVE_DATABASE_URL", "").strip()
        if url:
            return _database(url)
        return limits.SqliteStore(env["LIVE_DB"]) if env.get("LIVE_DB") else limits.MemoryStore()
    try:  # each machine would count on its own, and forget when it stops
        return firestore.FirestoreStore()
    except (firestore.StoreError, Timeout, ValueError) as error:
        raise ValueError(f"live reading on Cloud Run needs the shared counter, and it cannot be reached: {error}") from None


def _database(url):
    try:
        return postgres.PostgresStore(url)
    except ImportError:
        raise ValueError("LIVE_DATABASE_URL needs psycopg: install requirements-postgres.txt") from None
    except Exception as error:  # its words can repeat the address, password and all: only its kind is told
        raise ValueError(f"the database at LIVE_DATABASE_URL cannot be used ({type(error).__name__})") from None


def app(service, forwarder_key=""):
    """forwarder_key: when given, only the forwarder that sends it is answered, and the address it names is the
    visitor's. A visitor's own headers cannot reach that far: the forwarder passes none of these on."""
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, telemetry=NO_MONITORING)
    api.add_middleware(CORSMiddleware, allow_origins=service.settings["origins"], allow_methods=["GET", "POST"],
                       allow_headers=["content-type", "x-bot-token", "x-check-key"])

    def forwarded(request):
        return not forwarder_key or hmac.compare_digest(request.headers.get("x-forwarder-key", "").encode(),
                                                        forwarder_key.encode())

    def address(request):
        if forwarder_key:
            return request.headers.get("x-visitor-address", "")
        return request.client.host if request.client else ""

    def caller(request):
        return live.Caller(origin=request.headers.get("origin"), address=address(request),
                           token=request.headers.get("x-bot-token"),
                           check_key=request.headers.get("x-check-key"))

    def lines(code, events, headers=PLAIN):
        return StreamingResponse((json.dumps(event) + "\n" for event in events), code,
                                 headers=headers, media_type="application/x-ndjson")

    def refused(code):
        return lines(code, [{"outcome": "refused"}])

    def cut_off(code):  # answered before the whole body came: hang up, or a sender that goes on keeps the connection
        return lines(code, [{"outcome": "refused"}], {**PLAIN, "connection": "close"})

    @api.get("/live")
    def status(request: Request):
        if not forwarded(request):
            return JSONResponse({"outcome": "refused"}, 403, headers=PLAIN)
        try:
            code, said = service.status(caller(request))
        except Exception:  # answered here, so that our page may read the answer
            logging.exception("live reading: the status could not be told")
            code, said = 500, {"outcome": "failed"}
        return JSONResponse(said, code, headers=PLAIN)

    @api.post("/live")
    async def read(request: Request):
        if not forwarded(request):  # before anything of it is read
            return cut_off(403)
        # Only JSON, which a browser must ask about first from another site; and only a little of it, never a picture.
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            return cut_off(415)
        body = b""
        try:
            async with asyncio.timeout(BODY_SECONDS):
                async for part in request.stream():
                    body += part
                    if len(body) > MOST_BODY:
                        return cut_off(413)
        except TimeoutError:
            return cut_off(408)
        except ClientDisconnect:  # gone before the request was whole: nobody to answer, and nothing to report
            return refused(400)
        try:
            asked = json.loads(body)
        except (ValueError, RecursionError):
            return refused(400)
        try:
            code, events = await run_in_threadpool(service.read, caller(request), asked)
        except Exception:
            logging.exception("live reading could not be started")
            return lines(500, [{"outcome": "failed"}])
        return lines(code, events)

    return api


def create(env):
    return app(build(env), forwarder_key=env.get("FORWARDER_KEY", "").strip())


def main(env=os.environ):
    host = env.get("HOST", "").strip() or ("0.0.0.0" if env.get("K_SERVICE") else "127.0.0.1")
    uvicorn.run(create(env), host=host, port=int(env.get("PORT", "8000")),
                access_log=False, proxy_headers=False, server_header=False)


if __name__ == "__main__":
    main()
