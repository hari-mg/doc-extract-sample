# Running it on AWS, Azure or a plain server

**First, what the server is.** It serves one screen of the demo, "Try a hard page": it spoils one of the demo's own pages and reads it live. **It takes no files from anyone.** To read your own documents you need no server: use the command line in the [README](../README.md#read-your-own-files).

**What has been tried.** AWS, Azure and a plain server have not been tried. The demo's server runs on Google Cloud Run with the Cloudflare forwarder in front of it; readings have gone through both. Otherwise the server and container were run on one Mac, mostly with stand-in models.

## The parts

| Part | What it is | Tied to | On another host |
| --- | --- | --- | --- |
| Pages, `web/` | Static files, not in the container | Nothing | Any static host |
| Server, `doc_extract/serve.py` | Plain HTTP, `GET /live` and `POST /live` | Nothing | Any linux/amd64 container host, with HTTPS in front |
| Day's counts | How many readings are left | Firestore (Google) on Cloud Run | A file on one machine, or PostgreSQL |
| Claude sign-in with no key | `doc_extract/adapters.py` | Google machines only | `ANTHROPIC_API_KEY` |
| Secrets | Environment variables | Secret Manager (Google), used by the demo | Your host's secret store, handing them to the container as variables |
| Robot check | Turnstile (Cloudflare) | A Cloudflare account, any host | Keep it, or change `doc_extract/live.py` and `web/app.js` |
| Forwarder, `edge/worker.js`, `wrangler.jsonc` | Keeps out countries Anthropic does not serve | Cloudflare | Your own reverse proxy |
| Daily check, `deploy/daily_check.py` | Reads one fixed page live; a failure emails the owner. Runs once a day | GitHub Actions | Any scheduler that reports a failed run. Set `DEMO_URL` and `CHECK_KEY` |

`deploy/store_cloudflare_key.sh` is for Google's secret store only. `wrangler.jsonc` holds a Cloudflare account ID and a domain: put yours there.

The daily check passes only when the page's `live-server` line is the same address as `DEMO_URL` and `live-bot-check` is filled in, so the server has to answer at the page's own address, behind your proxy.

## Container

From the `Dockerfile`. The image was built, and run by `tests/test_container.py`, on one Mac with an Apple chip (emulating x86-64) only. These lines were not run again for this page.

```
docker build --platform linux/amd64 -t doc-extract:local .
docker run --rm -p 127.0.0.1:8080:8080 doc-extract:local
```

Started like that, live reading is off. To check that it is up, add `-e PAGE_ORIGINS=http://127.0.0.1:8001` before the image name, then `curl -H 'Origin: http://127.0.0.1:8001' http://127.0.0.1:8080/live` answers `{"state":"off"}`; without that header it refuses.

To switch reading on, put the settings below in a file and add `--env-file live.env` before the image name (not tried). Inside a container, `127.0.0.1` is the container itself, so give the model service's real address. The image does not hold the `claude` command, so `claude-code` does not work in it.

Give it 1 GiB of memory: with a stand-in model, four readings at once did not fit 512 MB. To keep the day's counts when the container is replaced, add `-v doc-extract-data:/data -e LIVE_DB=/data/live.db` before the image name.

## Try it on one machine

Tried with a stand-in model. Use your own model names and address. Start the server:

```
export VISITOR_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
LIVE_READING=on BOT_CHECK=local PAGE_ORIGINS=http://127.0.0.1:8001 \
LIVE_FIRST_PROVIDER=openai-compatible LIVE_FIRST_MODEL=your-first-model \
LIVE_SECOND_PROVIDER=openai-compatible LIVE_SECOND_MODEL=your-second-model \
OPENAI_BASE_URL=http://127.0.0.1:9100/v1 \
.venv/bin/python -B -m doc_extract.serve
```

Ask it whether it is ready:

```
curl -H 'Origin: http://127.0.0.1:8001' http://127.0.0.1:8000/live
```

To use the page too, set the `live-server` line in `web/index.html` to `http://127.0.0.1:8000`, leave `live-bot-check` empty (put both back before publishing), and serve the pages:

```
python3 -m http.server --directory web --bind 127.0.0.1 8001
```

`BOT_CHECK=local` lets in anyone who can reach the port. Never use it on a public address.

## Settings

The server reads the environment; limits and prices are in `config/settings.toml`.

| Setting | Meaning |
| --- | --- |
| `LIVE_READING` | `on` to switch live reading on. Anything else: off, and nothing below is needed |
| `LIVE_FIRST_PROVIDER`, `LIVE_FIRST_MODEL` | First reader: `claude-code` (not in the container), `anthropic`, `openai-compatible` or `workers-ai` |
| `LIVE_SECOND_PROVIDER`, `LIVE_SECOND_MODEL` | Second reader, a different model |
| `OPENAI_BASE_URL`, `OPENAI_API_KEY` | For `openai-compatible` |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | For `workers-ai` |
| `ANTHROPIC_API_KEY` | For `anthropic` |
| `ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID`, `ANTHROPIC_SERVICE_ACCOUNT_ID`, `ANTHROPIC_WORKSPACE_ID` | In place of the key, from a Google machine only. The demo's server signs in this way |
| `VISITOR_SECRET` | A long random value; hides visitors' addresses in the counts. Required |
| `TURNSTILE_SECRET` | The robot check's secret. Required unless `BOT_CHECK` is `local` |
| `BOT_CHECK` | `local`: no robot check, for one machine only |
| `CHECK_KEY` | Lets the daily check in without the robot check |
| `FORWARDER_KEY` | When set, only a proxy that sends it is answered |
| `LIVE_DB` | A file for the day's counts. Without it they are lost on restart |
| `LIVE_DATABASE_URL` | A PostgreSQL database for the counts, in place of the file. Not used on Cloud Run |
| `PAGE_ORIGINS` | Addresses of your page, comma separated, no path. **Set it**: the default is the author's, and other pages are refused |
| `HOST`, `PORT` | Where to listen. Default 127.0.0.1 and 8000; the container sets 0.0.0.0 and 8080 |

A `workers-ai` model needs its price under `[live.neurons_per_million]`, and an `anthropic` second reader under `[report.usd_per_million]`, or the server will not start.

## Outside Cloud Run, some guards are off

The server knows it is on Cloud Run by `K_SERVICE`. Elsewhere it **does not**:

- refuse `BOT_CHECK=local` or Turnstile's test keys;
- require `FORWARDER_KEY`;
- require a shared counter;
- limit which providers cost money, or check that a full day stays under the money limit.

So set these yourself, and set a spending limit at your model provider. The server still allows 3 readings a visitor and 75 a day.

**More than one machine.** A file or memory counts per machine. Run one instance, or write a shared store: an object with `read(day)` and `update(day, change)`, where the update is all or nothing (see `doc_extract/limits.py`), and use it in `_counter` in `doc_extract/serve.py`. For PostgreSQL one is written, `doc_extract/postgres.py`: install its driver with `.venv/bin/python -m pip install --require-hashes --no-deps -r requirements-postgres.txt` and set `LIVE_DATABASE_URL` as a secret, since it holds the password. It was tried against PostgreSQL 17 on one Mac, not on a hosted database, and the container does not hold the driver.

**On Cloud Run**, as the demo runs: the server uses Firestore by itself and needs a role that can read and write it. A read-only role passes the start check and fails at the first reading.

**A proxy in front.** Without `FORWARDER_KEY`, everyone behind it has one address, so they all share the 3 readings. With it, your proxy must send `x-forwarder-key` and `x-visitor-address` (replacing anything the visitor sent), pass on `content-type`, `user-agent`, `origin`, `x-bot-token` and `x-check-key`, add `origin` (your page's address) when a browser leaves it out, as it does when asking its own site, and pass the answer back line by line. `edge/worker.js` does all of this, and is what the demo uses.

**Visitor addresses.** The app writes no access log. Your proxy or platform probably does.

## Robot check

Make a Turnstile widget for your page's address. Put its site key in the `live-bot-check` line of `web/index.html`, the server's address in `live-server`, and its secret in `TURNSTILE_SECRET`. The demo has passed Cloudflare's real check; a refusal by it has not been seen.

## Sending results to your own system

`doc_extract/webhook.py` posts the JSON download, signed as the Standard Webhooks spec says. Set `WEBHOOK_URL` (https, or http to the same machine) and `WEBHOOK_SECRET` (`whsec_` and 24 to 64 random bytes in base64), then run it. Tried against a receiver on the same machine only:

```
.venv/bin/python -B -m doc_extract.webhook results/results.json
```

It sends even if values still wait for a check, and there is no queue.

## If you use the results

- **If you lend on the output, have a qualified person review it, and say that AI was used.** Anthropic's Usage Policy requires both for decisions that approve, refuse or size a loan. Do the same with any model, and check your own law.
- Anthropic's terms bind your end users to its Supported Regions Policy, the list of countries it serves. No clause says how to do that; this project's reading is that a public page calling Claude should keep other countries out. The server itself does not check countries.

## Known limits

Act on these:

- If you take files from strangers, set `max_memory` in `config/settings.toml` below the container's memory divided by the files opened at once, and run that part closed off. The 2 GB limit works on Linux only and has not been seen to hold on a real x86-64 machine.
- The token limits under `[live]` are starting figures. Measure a call with your model and set them again.

Good to know:

- The `openai-compatible` adapter sends `max_tokens` and temperature 0. When a model turns either away, as OpenAI's reasoning models do, it is asked again with `max_completion_tokens` or without the temperature. Tried against stand-ins only.
- A live model call is given 30 seconds. A reply that trickles in is cut off then; a server slow to send its first headers can hold it longer.
- With a paid second reader, a spent limit or used-up credit counts as the day's allowance being gone: each new day one reading gets through on the first reader alone, then reading pauses.
- With a dead key for the first reader, the second is still asked and billed, up to the day's 75.
- A failed reading is given back to the visitor at most three times a day, and its Workers AI cost stays counted.
- All of one IPv6 /48 together get 15 readings a day (`block_per_day`), so phones or offices that share one also share that count, and one of them can use it all up, on purpose or not. Someone with five such blocks, or 25 IPv4 addresses, can still use up the day; the money limits hold either way.
- Stopping the server during a reading loses that visitor's reading.
