"""The accuracy test on the demo's own two models (SPEC section 6): the same documents, harness and checks as the
published run, gemma-4 first and Claude Haiku 5.5 second, one reading of each. Saved apart, in runs/<set>-demo.

gemma-4 is reached through a forwarder on this machine that uses the Cloudflare sign-in here, so no key is read:
  wrangler dev --config testset/demo_forwarder/wrangler.jsonc --port 8799      (in one terminal)
  .venv/bin/python -B testset/demo_run.py dev --ids d001,d002                  (in another)
  .venv/bin/python -B testset/demo_run.py heldout --release
Then count with testset/report.py and testset/figures.py, each with --demo. It stops before a day's Neurons pass STOP.
"""
import argparse
import json
import math
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import run  # noqa: E402
from doc_extract import adapters  # noqa: E402
from doc_extract.model import QuotaExceeded  # noqa: E402

FORWARDER = "http://127.0.0.1:8799/"
GEMMA = "@cf/google/gemma-4-26b-a4b-it"
HAIKU = "claude-haiku-5-5"
READERS = [f"workers-ai:{GEMMA}", f"claude-code:{HAIKU}"]
STOP = 3500  # of the 10,000 Neurons a day every demo on the account shares
IN_MOST, OUT_MOST = 6000, 2500  # a call's size, taken high: what a call with no answer is counted as
LOG = HERE / "runs" / "demo-neurons.jsonl"


def neurons(used_in, used_out):
    with open(HERE.parent / "config" / "settings.toml", "rb") as handle:
        price = tomllib.load(handle)["live"]["neurons_per_million"][GEMMA]
    return math.ceil((used_in * price["input"] + used_out * price["output"]) / 1_000_000)


def today():
    return datetime.now(timezone.utc).date().isoformat()  # Cloudflare's day


def spent(log, day):
    if not log.exists():
        return 0
    records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line]
    return sum(record["neurons"] for record in records if record["day"] == day)


class Counted:
    """A reader whose calls are written down in Neurons, and which refuses the call that could pass the day's stop."""

    def __init__(self, model, log, stop=STOP, day=today):
        self.model, self.log, self.stop, self.day, self.id = model, log, stop, day, model.id

    def chat(self, *args, **ask):
        most, day = neurons(IN_MOST, OUT_MOST), self.day()
        if spent(self.log, day) + most > self.stop:
            raise QuotaExceeded(f"this run stops at {self.stop} Neurons a day")
        used = None
        try:
            reply = self.model.chat(*args, **ask)
            used = reply["usage"]
            return reply
        except Exception as error:
            used = getattr(error, "usage", None)
            raise
        finally:
            count = neurons(used["inputTokens"], used["outputTokens"]) if used and used.get("inputTokens") else most
            self.log.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log, "a", encoding="utf-8") as log:
                log.write(json.dumps({"day": day, "neurons": count}) + "\n")


def forwarder(send):
    """The adapter believes it is calling Cloudflare; the call goes to the forwarder here, with no key on it."""
    def forward(url, headers, body, timeout):
        asked = {"model": url.split("/ai/run/", 1)[1], "input": json.loads(body)}
        return send(FORWARDER, {"content-type": "application/json"}, json.dumps(asked).encode(), timeout)
    return forward


def pair(log=LOG, send=None):
    first = adapters.WorkersAI(GEMMA, "this-machine", "none", send=forwarder(send or adapters.send))
    return Counted(first, log), adapters.ClaudeCode(HAIKU)


def main(args):
    parser = argparse.ArgumentParser()
    parser.add_argument("set", choices=("dev", "heldout"))
    parser.add_argument("--ids", type=lambda text: text.split(","))
    parser.add_argument("--release", action="store_true")
    given = parser.parse_args(args)
    saved = run.run(HERE, given.set, models=pair(), ids=given.ids, runs=1, release=given.release,
                    into=f"{given.set}-demo")
    print(saved, "readings saved;", spent(LOG, today()), "Neurons today")


if __name__ == "__main__":
    main(sys.argv[1:])
