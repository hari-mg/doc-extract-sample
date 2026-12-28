"""A stand-in for the two Google services the shared counter talks to: the metadata server of a Cloud Run machine and
Firestore's REST API, as their documents describe them (read 2026-12-26). It is strict about what is asked of it, and it
is our own reading of those documents: Google's real answers are first seen at the deploy."""
import json
import threading

from samples import ROOT  # noqa: F401  (puts the project on the path)

from doc_extract.model import Timeout

METADATA = "http://metadata.google.internal/computeMetadata/v1/"
BASE = "projects/a-project/databases/(default)"
API = f"https://firestore.googleapis.com/v1/{BASE}/documents:"


class Google:
    def __init__(self):
        self.documents, self.asked, self.tokens, self.commits = {}, [], 0, 0
        self.before_commit = []  # each is called once, before one commit: another machine getting there first
        # "batchGet", "commit" or "metadata": (HTTP status, Google's status word), "silent" (never arrives) or "lost"
        # (a write that lands and whose answer does not). A list of these is used up one call at a time; None is no fault.
        self.fail = {}
        self._lock, self._version = threading.Lock(), 0

    def put(self, day, record):
        """As another machine would."""
        with self._lock:
            self._write(f"{BASE}/documents/live_days/{day}", {"record": {"stringValue": json.dumps(record)}})

    def record(self, day):
        found = self.documents.get(f"{BASE}/documents/live_days/{day}")
        if not found:
            return None
        record = json.loads(found["fields"]["record"]["stringValue"])
        record.pop("written", None)  # the store's own note of which writes landed
        return record

    def _write(self, name, fields):
        self._version += 1
        self.documents[name] = {"name": name, "fields": fields, "updateTime": f"2026-12-26T00:00:00.{self._version:06d}Z"}

    def __call__(self, url, headers, body, timeout):
        self.asked.append((url, dict(headers), body, timeout))
        headers = {name.lower(): value for name, value in headers.items()}
        if url.startswith(METADATA):
            return self._metadata(url[len(METADATA):], headers, body)
        assert url.startswith(API), url
        assert body is not None and headers["content-type"] == "application/json", headers
        if headers.get("authorization") != f"Bearer token-{self.tokens}":
            return self._error(401, "UNAUTHENTICATED")
        verb, asked = url[len(API):], json.loads(body)
        failure = self.fail.get(verb)
        if isinstance(failure, list):
            failure = failure.pop(0) if failure else None
        if failure == "silent":
            raise Timeout("no reply: TimeoutError")
        if failure and failure != "lost":
            return self._error(*failure)
        if verb == "batchGet":
            [name] = asked["documents"]
            with self._lock:
                found = self.documents.get(name)
                said = {"found": found} if found else {"missing": name}
                return 200, json.dumps([{**said, "readTime": "2026-12-26T00:00:00Z"}]).encode()
        assert verb == "commit", verb
        if self.before_commit:
            self.before_commit.pop(0)()
        [write] = asked["writes"]
        assert set(write) == {"update", "currentDocument"}, write
        name, unchanged = write["update"]["name"], write["currentDocument"]
        assert name.startswith(f"{BASE}/documents/live_days/"), name
        with self._lock:
            found = self.documents.get(name)
            if unchanged == {"exists": False}:
                if found:
                    return self._error(409, "ALREADY_EXISTS")
            else:
                assert set(unchanged) == {"updateTime"}, unchanged
                if not found or found["updateTime"] != unchanged["updateTime"]:
                    return self._error(400, "FAILED_PRECONDITION")
            self._write(name, write["update"]["fields"])
            self.commits += 1
        if failure == "lost":
            raise Timeout("no reply: TimeoutError")
        return 200, b'{"writeResults": [{}], "commitTime": "2026-12-26T00:00:00Z"}'

    def _metadata(self, path, headers, body):
        failure = self.fail.get("metadata")
        if failure == "silent":
            raise Timeout("no reply: URLError")
        if failure:
            return failure[0], b"not here"
        assert body is None and headers == {"metadata-flavor": "Google"}, (headers, body)
        if path == "project/project-id":
            return 200, b"a-project"
        assert path == "instance/service-accounts/default/token", path
        self.tokens += 1
        return 200, json.dumps({"access_token": f"token-{self.tokens}", "expires_in": 3599, "token_type": "Bearer"}).encode()

    @staticmethod
    def _error(code, word):
        said = {"error": {"code": code, "status": word, "message": "no"}}
        return code, json.dumps(said).encode()
