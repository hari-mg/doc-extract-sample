// Runs the page's side of live reading (web/live.js) for tests/test_live_client.py. In: JSON on stdin, {"cases": [...]}.
// A case stands in for the server (status, text, cut into "bytes"-long pieces, or a fail), or names a real one ("base").
import { readFileSync } from "node:fs";
import * as live from "../web/live.js";

function standIn(c, sent) {
  return async (url, how) => {
    sent.push({ url, method: how.method ?? "GET", headers: how.headers ?? {}, body: how.body ?? null });
    if (c.fail === "connect") throw new TypeError("fetch failed");
    const stopped = new Promise((_, no) => how.signal.addEventListener("abort", () => no(how.signal.reason)));
    if (c.fail === "silent") return stopped;
    const all = new TextEncoder().encode(c.text ?? ""), size = c.bytes ?? Math.max(all.length, 1);
    let at = 0;
    const body = new ReadableStream({
      async pull(stream) {
        if (at < all.length) { stream.enqueue(all.slice(at, at += size)); return; }
        if (c.fail === "midway") throw new TypeError("terminated");
        if (c.fail === "hang") return stopped;
        stream.close();
      },
    });
    return new Response(body, { status: c.status ?? 200 });
  };
}

if (process.env.OLD_BROWSER) delete ReadableStream.prototype[Symbol.asyncIterator]; // as Safari was until lately

const results = [];
const awake = setInterval(() => {}, 1000); // Node, unlike a browser, would leave while only a time limit is pending
for (const c of JSON.parse(readFileSync(0, "utf8")).cases) {
  const sent = [], done = [];
  const real = (url, how) => fetch(url, { ...how, headers: { ...how.headers, origin: c.origin, "user-agent": "b" } });
  const how = { fetch: c.base ? real : standIn(c, sent), online: () => c.online !== false, ...(c.ms ? { ms: c.ms } : {}) };
  const base = c.base ?? "https://reader.example";
  const out = c.call === "patience" ? { ask: live.ASK_MS }
    : c.call === "status" ? await live.status(base, how)
    : await live.read(base, c.asked ?? { page: "h-inv" }, { ...how, token: c.token ?? "good", done: (who) => done.push(who) });
  results.push({ out, done, sent });
}
clearInterval(awake);
console.log(JSON.stringify(results));
