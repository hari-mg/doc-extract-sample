"""A stand-in model, run inside the container by tests/test_container.py: it answers as an OpenAI-compatible endpoint,
with what is printed on our invoice page, and only when the request carries a picture."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


def answer():
    truth = next(page for page in json.loads(Path("/app/examples/hard.json").read_text(encoding="utf-8")) if page["id"] == "h-inv")
    cell = lambda value: {"value": value, "words": value, "page": 1}
    said = {"type": truth["type"], "instructions": None,
            "values": {column: cell(value) for column, value in truth["values"].items()},
            "rows": [{column: cell(value) for column, value in row.items()} for row in truth["rows"]]}
    return {"choices": [{"message": {"content": json.dumps(said)}}], "usage": {"prompt_tokens": 100, "completion_tokens": 100}}


class Model(BaseHTTPRequestHandler):
    def do_POST(self):
        asked = self.rfile.read(int(self.headers["content-length"]))
        seen = b"data:image/png;base64," in asked
        body = json.dumps(answer() if seen else {}).encode()
        self.send_response(200 if seen else 400)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


HTTPServer(("127.0.0.1", 9100), Model).serve_forever()
