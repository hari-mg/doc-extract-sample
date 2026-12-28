"""The server's container (SPEC sections 9 and 10): one image for Cloud Run, and the same one elsewhere.

The first class reads the files that make it and always runs. The second runs the built image, so it needs Docker:

  docker build --platform linux/amd64 -t doc-extract:local .
  CONTAINER_TEST=1 .venv/bin/python -B -m unittest discover -s tests -p "test_container.py"
"""
import hashlib
import http.client
import json
import os
import re
import subprocess
import threading
import time
import uuid
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMAGE = os.environ.get("CONTAINER_IMAGE", "doc-extract:local")
MEMORY = os.environ.get("CONTAINER_MEMORY", "1g")  # what Cloud Run is to be given: four readings at once must fit
OURS = "https://doc-extract.hariharanmohan.com"
INSIDE = ["doc_extract/**", "config/**", "examples/hard.json", "examples/files/hard/**"]  # all the server opens
# The tests of what runs in the image, run again on Linux with the image's packages. They import the project's files, so
# they speak for the image only together with the test that compares every file in it with the project's.
THERE = ["test_checks", "test_pages", "test_hard", "test_hard_server", "test_spoil", "test_locate", "test_live",
         "test_limits", "test_firestore", "test_serve", "test_reader", "test_second_reader", "test_model"]


def lines(name):
    path = ROOT / name
    if not path.exists():
        raise AssertionError(f"there is no {name}")
    return [line.strip() for line in path.read_text(encoding="utf-8").replace("\\\n", " ").splitlines()
            if line.strip() and not line.strip().startswith("#")]


class TheFiles(unittest.TestCase):
    def all_of(self, word):
        return [line.split(None, 1)[1] for line in lines("Dockerfile") if line.split()[0] == word]

    def test_the_base_is_one_exact_python(self):
        (base,) = self.all_of("FROM")
        self.assertRegex(base, r"^python:3\.15\.2-slim@sha256:[0-9a-f]{64}$")

    def test_only_the_pinned_packages_are_installed(self):
        installs = [run for run in self.all_of("RUN") if "pip install" in run]
        self.assertEqual(len(installs), 1)
        for flag in ("--require-hashes", "--no-deps", "--only-binary=:all:", "-r requirements.txt"):
            self.assertIn(flag, installs[0])

    def test_it_does_not_run_as_root(self):
        self.assertRegex(self.all_of("USER")[-1], r"^[1-9][0-9]*$")

    def test_it_starts_the_server_itself_and_listens_from_outside(self):
        self.assertEqual(json.loads(self.all_of("CMD")[-1]), ["python", "-m", "doc_extract.serve"])
        said = " ".join(self.all_of("ENV"))
        self.assertIn("HOST=0.0.0.0", said)
        self.assertIn("PORT=8080", said)

    def test_no_setting_that_is_secret_or_turns_reading_on_is_baked_in(self):
        said = " ".join(self.all_of("ENV") + [""])
        for word in ("LIVE_", "SECRET", "KEY", "TOKEN", "BOT_CHECK", "K_SERVICE"):
            self.assertNotIn(word, said)

    def test_nothing_is_sent_to_the_build_unless_named(self):
        rules = lines(".dockerignore")
        self.assertEqual(rules[0], "*")
        self.assertEqual(sorted(r for r in rules if r.startswith("!")),
                         sorted(["!requirements.txt", *(f"!{path}" for path in INSIDE)]))
        self.assertEqual([r for r in rules[1:] if not r.startswith("!")], ["**/__pycache__", "**/.DS_Store"])


def docker(*args, timeout=600):
    run = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)
    if run.returncode:
        raise AssertionError(f"docker {args[0]} failed: {run.stderr[-3000:] or run.stdout[-3000:]}")
    return run.stdout


class Running:
    """One container from the image, gone afterwards."""

    def __init__(self, *flags, **env):
        self.flags, self.env = flags, env

    def __enter__(self):
        flags = [part for name, value in self.env.items() for part in ("-e", f"{name}={value}")]
        self.id = docker("run", "-d", "--platform", "linux/amd64", "-p", "127.0.0.1::8080",
                         "-v", f"{ROOT / 'tests'}:/standin:ro", *self.flags, *flags, IMAGE).strip()
        self.port = int(docker("port", self.id, "8080/tcp").splitlines()[0].rsplit(":", 1)[1])
        end = time.monotonic() + 90  # an x86 image is emulated on this Mac, so it starts slowly
        while True:
            try:
                self.ask("GET")
                return self
            except (OSError, http.client.HTTPException):
                if time.monotonic() > end:
                    said = subprocess.run(["docker", "logs", self.id], capture_output=True, text=True)
                    self.__exit__()
                    raise AssertionError(f"the container did not answer: {said.stderr[-3000:]}") from None
                time.sleep(0.5)

    def __exit__(self, *error):
        subprocess.run(["docker", "rm", "-f", self.id], capture_output=True, timeout=60)

    def ask(self, method, body=None, headers=None, origin=OURS):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=180)
        try:
            connection.request(method, "/live", body, {"origin": origin, **(headers or {})})
            reply = connection.getresponse()
            return reply.status, reply.read().decode()
        finally:
            connection.close()


READING = {"LIVE_READING": "on", "VISITOR_SECRET": "a test value", "BOT_CHECK": "local",
           "OPENAI_BASE_URL": "http://127.0.0.1:9100/v1",
           "LIVE_FIRST_PROVIDER": "openai-compatible", "LIVE_FIRST_MODEL": "stand-in-one",
           "LIVE_SECOND_PROVIDER": "openai-compatible", "LIVE_SECOND_MODEL": "stand-in-two"}  # two names, or refused


def stand_in(server):
    """A model that answers inside the container itself, so nothing leaves this machine."""
    docker("exec", "-d", server.id, "python", "/standin/container_standin.py")
    docker("exec", server.id, "python", "-c",
           "import socket, time\nfor _ in range(200):\n    try: socket.create_connection(('127.0.0.1', 9100), 1); break\n"
           "    except OSError: time.sleep(0.2)\nelse: raise SystemExit('no stand-in')")


def reading(server, headers=None):
    code, said = server.ask("POST", json.dumps({"page": "h-inv", "blur": 2, "smudge": "values.total"}),
                            {"content-type": "application/json", "x-bot-token": "local", **(headers or {})})
    return code, [json.loads(line) for line in said.splitlines()]


@unittest.skipUnless(os.environ.get("CONTAINER_TEST") == "1", "set CONTAINER_TEST=1, with the image built")
class TheImage(unittest.TestCase):
    def test_it_is_built_for_cloud_run_and_holds_no_secret(self):
        said = json.loads(docker("image", "inspect", IMAGE))[0]
        self.assertEqual((said["Os"], said["Architecture"]), ("linux", "amd64"))
        self.assertRegex(said["Config"]["User"], r"^[1-9][0-9]*$")
        for word in ("SECRET", "KEY", "TOKEN", "LIVE_"):
            names = [setting.split("=")[0] for setting in said["Config"]["Env"]]
            self.assertEqual([n for n in names if word in n and n != "GPG_KEY"], [])  # GPG_KEY: the base's public key id

    def test_it_holds_what_the_server_opens_as_it_is_now_and_nothing_else(self):
        inside = json.loads(docker("run", "--rm", "--platform", "linux/amd64", IMAGE, "python", "-c",
                                   "import hashlib, json, os; print(json.dumps({os.path.relpath(os.path.join(d, f), '/app'): "
                                   "hashlib.sha256(open(os.path.join(d, f), 'rb').read()).hexdigest() "
                                   "for d, _, files in os.walk('/app') for f in files if '__pycache__' not in d}))"))
        wanted = {"requirements.txt"}
        for pattern in INSIDE:
            found = ROOT.glob(pattern.replace("**", "**/*"))
            wanted |= {str(p.relative_to(ROOT)) for p in found
                       if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store"}
        self.assertEqual(set(inside), wanted)
        stale = [name for name in wanted if inside[name] != hashlib.sha256((ROOT / name).read_bytes()).hexdigest()]
        self.assertEqual(sorted(stale), [], "build the image again")

    def test_started_plainly_it_answers_that_live_reading_is_off(self):
        with Running() as server:
            code, said = server.ask("GET")
            self.assertEqual((code, json.loads(said)), (200, {"state": "off"}))
            self.assertEqual(server.ask("GET", origin="https://somewhere.example")[0], 403)

    def test_it_stops_when_asked(self):
        with Running() as server:
            began = time.monotonic()
            docker("stop", "-t", "30", server.id)
            self.assertLess(time.monotonic() - began, 20)
            self.assertNotEqual(docker("inspect", "-f", "{{.State.ExitCode}}", server.id).strip(), "137")  # not killed

    def test_a_whole_reading_runs_inside_it(self):
        with Running(**READING) as server:
            stand_in(server)
            code, events = reading(server)
            self.assertEqual((code, events[-1].get("outcome")), (200, "read"), events[-1])
            self.assertIn("result", events[-1])

    def test_four_readings_at_once_fit_the_memory_we_deploy_with(self):
        # No processor limit: under emulation one processor times out on opening the pages, which says nothing of memory.
        # Four visitors: one address has three readings a day, so each comes from its own, named as the demo's forwarder does.
        with Running("--memory", MEMORY, "--memory-swap", MEMORY, FORWARDER_KEY="a test forwarder", **READING) as server:
            stand_in(server)
            got = {}

            def one(n):
                try:
                    who = {"x-forwarder-key": "a test forwarder", "x-visitor-address": f"203.0.113.{n}"}
                    got[n] = reading(server, who)[1][-1].get("outcome")
                except (OSError, http.client.HTTPException, IndexError, ValueError) as error:
                    got[n] = type(error).__name__

            asked = [threading.Thread(target=one, args=(n,)) for n in range(4)]
            for thread in asked:
                thread.start()
            for thread in asked:
                thread.join(300)
            if got != dict.fromkeys(range(4), "read"):
                said = subprocess.run(["docker", "logs", "--tail", "20", server.id], capture_output=True, text=True).stderr
                self.fail(f"{got}; out of memory: {docker('inspect', '-f', '{{.State.OOMKilled}}', server.id).strip()}\n{said}")

    def test_a_count_kept_in_a_file_survives_in_a_volume(self):
        volume = f"doc-extract-test-{uuid.uuid4().hex[:8]}"
        kept = ("-v", f"{volume}:/data")
        try:
            with Running(*kept, LIVE_DB="/data/live.db", **READING) as server:
                stand_in(server)
                self.assertEqual(reading(server)[1][-1].get("outcome"), "read")
            with Running(*kept, LIVE_DB="/data/live.db", **READING) as second:  # a new container, the same volume
                said = json.loads(second.ask("GET", headers={"user-agent": "a browser"})[1])
                self.assertEqual((said["state"], said["left"]), ("ready", 2), "the day's count was not kept")
        finally:
            subprocess.run(["docker", "volume", "rm", volume], capture_output=True, timeout=60)

    def test_the_memory_limit_on_opening_a_file_holds(self):
        run = docker("run", "--rm", "--platform", "linux/amd64", IMAGE, "python", "-c",
                     "import resource\nfrom doc_extract import pages\npages._limit_memory({'max_memory': 300_000_000})\n"
                     "if resource.getrlimit(resource.RLIMIT_AS)[0] != 300_000_000: print('ignored'); raise SystemExit\n"
                     "try: bytearray(10**9); print('got it')\nexcept MemoryError: print('held')")
        if run.strip() == "ignored":
            self.skipTest("this machine's emulator ignores the limit: try it on a real x86_64 Linux")
        self.assertEqual(run.strip(), "held")

    def test_the_server_s_own_tests_pass_on_linux(self):
        run = subprocess.run(["docker", "run", "--rm", "--platform", "linux/amd64", "-v", f"{ROOT}:/src:ro", "-w", "/src",
                              "-e", "PYTHONPATH=/src/tests:/src", IMAGE, "python", "-B", "-m", "unittest", *THERE],
                             capture_output=True, text=True, timeout=3000)
        self.assertEqual(run.returncode, 0, run.stderr[-6000:])


if __name__ == "__main__":
    unittest.main()
