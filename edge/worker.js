/* The forwarder, a Cloudflare Worker on the page's own address (SPEC sections 9 and 10). It runs for /live only; every
   other file is served without it. A visitor from a country Anthropic does not serve is answered here, so nothing of
   theirs reaches the server or a model. Everyone else's request goes to the server with the key that proves it came
   through here and the visitor's address, which the server takes from nowhere else.
   Settings: ORIGIN, the server's address (none: live reading is off); FORWARDER_KEY, a secret the server holds too. */
import { served } from "./served.js";

const PASSED = ["content-type", "user-agent", "origin", "x-bot-token", "x-check-key"]; // of the visitor's, nothing else
const PLAIN = { "content-type": "application/json", "cache-control": "no-store", "x-content-type-options": "nosniff" };
const said = (status, body) => new Response(`${JSON.stringify(body)}\n`, { status, headers: PLAIN });

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname !== "/live") return new Response("Not found", { status: 404 });
    const looks = request.method === "GET";
    if (!looks && request.method !== "POST") return said(405, { outcome: "refused" });
    if (!served(request.cf)) return looks ? said(200, { state: "elsewhere" }) : said(403, { outcome: "elsewhere" });
    if (!env.ORIGIN || !env.FORWARDER_KEY) return looks ? said(200, { state: "off" }) : said(503, { outcome: "off" });
    const headers = new Headers();
    for (const name of PASSED) if (request.headers.has(name)) headers.set(name, request.headers.get(name));
    if (looks && !headers.has("origin")) headers.set("origin", url.origin); // a browser leaves it out on its own site
    headers.set("x-forwarder-key", env.FORWARDER_KEY);
    headers.set("x-visitor-address", request.headers.get("cf-connecting-ip") ?? "");
    try {
      return await fetch(new URL("/live", env.ORIGIN), // the answer is passed back as it comes, line by line
        { method: request.method, headers, body: looks ? null : request.body, redirect: "manual", duplex: "half" });
    } catch { // words the page does not take for the server's own: it says live reading is off, and asks again later
      return new Response("The reading server did not answer.\n", { status: 502, headers: { ...PLAIN, "content-type": "text/plain" } });
    }
  },
};
