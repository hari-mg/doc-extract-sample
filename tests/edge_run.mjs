// Runs the forwarder (edge/worker.js) for tests/test_edge.py. In: JSON on stdin, {"env": {...}, "cases": [...]}.
// A case is a request as Cloudflare hands it over: method, path, headers, body, cf (where the visitor is). What the
// forwarder sends on is recorded, not sent, unless "real" is set; "down" makes the server unreachable.
import { readFileSync } from "node:fs";
import worker from "../edge/worker.js";
import { COUNTRIES, TERRITORIES } from "../edge/served.js";

const { env = {}, cases = [], names = false } = JSON.parse(readFileSync(0, "utf8"));
const send = globalThis.fetch;
const results = [];
for (const c of cases) {
  const sent = [];
  let given; // what the server answered, to see that it is handed on as it is, still arriving
  globalThis.fetch = async (url, how) => {
    sent.push({ url: String(url), method: how.method, headers: Object.fromEntries(how.headers), redirect: how.redirect,
      body: how.body ? await new Response(how.body).text() : null });
    if (c.down) throw new TypeError("fetch failed");
    if (c.real) return (given = await send(url, { ...how, body: sent.at(-1).body }));
    return (given = new Response(c.reply ?? "from the server", { status: c.status ?? 200 }));
  };
  const request = new Request(c.url ?? `https://doc-extract.hariharanmohan.com${c.path ?? "/live"}`,
    { method: c.method ?? "GET", headers: c.headers ?? {}, ...(c.body != null ? { body: c.body } : {}) });
  if (c.cf !== null) Object.defineProperty(request, "cf", { value: c.cf ?? { country: "SG" } });
  const reply = await worker.fetch(request, c.env ?? env);
  results.push({ status: reply.status, headers: Object.fromEntries(reply.headers), same: reply === given, text: await reply.text(), sent });
}
const shown = new Intl.DisplayNames(["en"], { type: "region" });
console.log(JSON.stringify(names === "territories" ? TERRITORIES : names ? COUNTRIES.map((code) => [code, shown.of(code)]) : results));
