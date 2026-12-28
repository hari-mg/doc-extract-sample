"""The script the owner runs to put the Cloudflare key into Google's secret store: the key is pasted hidden, tried once, and
stored only if Cloudflare takes it. curl and gcloud are stand-ins; nothing leaves the machine."""
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from samples import ROOT

SCRIPT = ROOT / "deploy" / "store_cloudflare_key.sh"
ACCOUNT = "0123456789abcdef0123456789abcdef"
KEY = "cfat_MADE-UP_key_0123456789abcdefghij"


class StoreTheCloudflareKey(unittest.TestCase):
    def run_it(self, pasted, status="200", account=ACCOUNT, gcloud_exit=0):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            for name, body in (("curl", f'cat > "{folder}/curl.in"\nprintf %s "{status}"\n'),
                               ("gcloud", f'cat > "{folder}/gcloud.in"\nexit {gcloud_exit}\n')):
                (folder / name).write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{folder}/{name}.args"\n{body}')
                (folder / name).chmod(stat.S_IRWXU)
            env = {**os.environ, "PATH": f"{folder}:{os.environ['PATH']}", "GCLOUD": str(folder / "gcloud")}
            run = subprocess.run(["bash", str(SCRIPT), account], input=pasted, env=env, capture_output=True,
                                 text=True, timeout=20)
            seen = {path.name: path.read_text() for path in folder.iterdir() if path.suffix in (".in", ".args")}
        return run, seen

    def test_a_key_cloudflare_takes_is_stored_as_it_is_and_shown_nowhere(self):
        run, seen = self.run_it(f"  {KEY}  \n")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(seen["gcloud.in"], KEY)
        self.assertEqual(seen["gcloud.args"].split(),
                         ["secrets", "versions", "add", "cloudflare-ai-key", "--project", "your-project-id",
                          "--data-file=-"])
        self.assertIn(f"/accounts/{ACCOUNT}/ai/models/search", seen["curl.args"])
        self.assertEqual(seen["curl.in"], f"Authorization: Bearer {KEY}\n")
        for shown in (run.stdout, run.stderr, seen["curl.args"], seen["gcloud.args"]):
            self.assertNotIn(KEY, shown)
        self.assertIn("Stored", run.stdout)

    def test_a_key_cloudflare_refuses_is_not_stored(self):
        for status in ("401", "403", "000", "500"):
            with self.subTest(status=status):
                run, seen = self.run_it(KEY + "\n", status=status)
                self.assertNotEqual(run.returncode, 0)
                self.assertNotIn("gcloud.args", seen)
                self.assertIn(f"Nothing was stored", run.stdout)
                self.assertNotIn(KEY, run.stdout + run.stderr)

    def test_something_that_is_not_a_key_goes_nowhere(self):
        for pasted in ("", "\n", "curl https://api.cloudflare.com -H 'x'\n", "short\n", "a" * 500 + "\n"):
            with self.subTest(pasted=pasted[:20]):
                run, seen = self.run_it(pasted)
                self.assertNotEqual(run.returncode, 0)
                self.assertEqual(seen, {})
                self.assertIn("Nothing was stored", run.stdout)

    def test_no_account_number_no_start(self):
        for account in ("", "not-an-account"):
            with self.subTest(account=account):
                run, seen = self.run_it(KEY + "\n", account=account)
                self.assertNotEqual(run.returncode, 0)
                self.assertEqual(seen, {})

    def test_when_google_does_not_take_it_that_is_said(self):
        run, _ = self.run_it(KEY + "\n", gcloud_exit=1)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("Nothing was stored", run.stdout)
        self.assertNotIn("Stored", run.stdout)


if __name__ == "__main__":
    unittest.main()
