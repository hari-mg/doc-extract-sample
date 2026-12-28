// node design/tools/live.mjs -> the live screens under Try a hard page, against a stand-in server and a stand-in robot
// check on this Mac. The answers it serves are in live-states.json (tests/test_live_page.py makes them).
// With SHOTS=<folder> it also keeps a picture of every state.
import { chromium } from "playwright-core";
import { blank } from "./serve.mjs";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

const WEB = resolve(fileURLToPath(new URL("../../web", import.meta.url)));
const CASES = JSON.parse(await readFile(new URL("live-states.json", import.meta.url), "utf8"));
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png", ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".woff2": "font/woff2" };
const RESETS = new Date(new Date().setUTCHours(48, 0, 0, 0)).toISOString().replace(".000", ""); // midnight UTC, always ahead: a past one is rightly ignored
const BOT = `window.__renders = 0; window.__removed = []; window.turnstile = { remove(id) { window.__removed.push(id); }, render(box, o) {
  const n = ++window.__renders; window.__first ??= o; window.__asked = o; box.innerHTML = '<div style="width:300px;height:65px">check</div>';
  if (window.__bot !== "hold") setTimeout(() => (window.__bot === "fail" ? o["error-callback"]() : o.callback("tok-" + n)), 30);
  window.__pass = () => o.callback("tok-held");
  return n;
} };`;

/* ---- the stand-in server: it serves web/ too, so the page asks its own address */
let cfg;
const fresh = (more = {}) => ({ status: { state: "ready", left: 3, resets_at: RESETS }, post: "saved", counted: true, left: 2, live: true, siteKey: "", posts: [], asks: 0, ...more });
let release = () => {}, releaseStatus = () => {};
const line = (event) => `${JSON.stringify(event)}\n`;
const done = (res, name) => {
  const outcome = CASES[name] ? { outcome: "read", counted: cfg.counted, left: cfg.left, resets_at: RESETS, result: CASES[name].result } : { resets_at: RESETS, left: cfg.left, ...name };
  res.end(line(outcome));
  /* as the real one would: the next time it is asked, it says what is left */
  if (outcome.left != null && !cfg.fixedStatus) cfg.status = { state: outcome.left ? "ready" : "used", left: outcome.left, resets_at: RESETS };
};
const server = createServer(async (req, res) => {
  const path = new URL(req.url, "http://x").pathname;
  if (path === "/live" && req.method === "GET") {
    cfg.asks++;
    if (cfg.status === "hold") return;
    if (cfg.status === "down") return req.socket.destroy();
    const say = () => { res.writeHead(200, { "content-type": "application/json" }); res.end(JSON.stringify(cfg.status)); };
    if (cfg.holdStatus) return (releaseStatus = (status) => { cfg.status = status; cfg.holdStatus = false; say(); });
    return say();
  }
  if (path === "/live") {
    let body = "";
    for await (const part of req) body += part;
    cfg.posts.push({ body: JSON.parse(body), token: req.headers["x-bot-token"] });
    if (cfg.post === "cut") return req.socket.destroy(); // nothing comes back at all
    const answer = cfg.post;
    res.writeHead(answer.outcome === "elsewhere" ? 403 : 200, { "content-type": "application/x-ndjson" });
    if (answer.outcome === "elsewhere") return res.end(line(answer)); // the forwarder's own answer: nothing before it
    res.write(line({ done: "first" }));
    if (answer === "drop") return setTimeout(() => req.socket.destroy(), 100);
    if (answer === "hang") return (release = (name = "saved") => { res.write(line({ done: "second" })); done(res, name); });
    res.write(line({ done: "second" }));
    return done(res, answer);
  }
  const file = resolve(join(WEB, path === "/" ? "index.html" : path));
  try {
    if (!file.startsWith(WEB + sep)) throw new Error("outside");
    let bytes = await readFile(file);
    if (file.endsWith("index.html")) bytes = blank(bytes);
    if (file.endsWith("index.html") && cfg.live) {
      bytes = String(bytes)
        .replace('name="live-server" content=""', `name="live-server" content="${base}"`)
        .replace('name="live-bot-check" content=""', `name="live-bot-check" content="${cfg.siteKey}"`);
    }
    res.writeHead(200, { "content-type": TYPES[extname(file)] ?? "application/octet-stream", "cache-control": "no-store" });
    res.end(bytes);
  } catch {
    res.writeHead(404);
    res.end("not here");
  }
});
await new Promise((up) => server.listen(0, "127.0.0.1", up));
const base = `http://127.0.0.1:${server.address().port}`;

const bad = [];
let n = 0;
const is = (what, got, want) => { n++; if (got !== want) bad.push(`${what}: ${JSON.stringify(got)}, wanted ${JSON.stringify(want)}`); };
const has = (what, got, want) => { n++; if (!String(got).includes(want)) bad.push(`${what}: ${JSON.stringify(String(got).slice(0, 300))} lacks ${JSON.stringify(want)}`); };
const lacks = (what, got, want) => { n++; if (String(got).includes(want)) bad.push(`${what}: has ${JSON.stringify(want)}`); };

const browser = await chromium.launch({ channel: "chrome" });
/* one case on a clean page. run(p) gets the page and short helpers */
async function part(name, set, run, { width = 1440, height = 900, at = "hard", scheme = "light" } = {}) {
  if (process.env.ONLY && !new RegExp(process.env.ONLY).test(name)) return;
  cfg = fresh(set);
  const context = await browser.newContext({ viewport: { width, height }, reducedMotion: "reduce", colorScheme: scheme, timezoneId: "Europe/London", serviceWorkers: "block" });
  context.setDefaultTimeout(4000);
  const outside = [];
  await context.route(/^https:\/\//, (route) => { // nothing leaves this Mac
    outside.push(route.request().url());
    return route.request().url().startsWith("https://challenges.cloudflare.com/turnstile/v0/api.js")
      ? cfg.stalled ? void (cfg.held = route) : route.fulfill({ contentType: "text/javascript", body: cfg.blocked ? "" : BOT })
      : route.abort();
  });
  const page = await context.newPage();
  page.on("pageerror", (e) => bad.push(`${name}: page error: ${e.message}`));
  const text = async (selector) => ((await page.$(selector)) ? (await page.innerText(selector)).replace(/\s+/g, " ").trim() : "");
  const p = {
    page, context, outside, text,
    ctl: () => text(".ctl"),
    head: () => text(".ctl h2"),
    click: async (selector) => { await page.waitForTimeout(370); await page.click(selector); },
    read: async () => { await p.click('[data-act="read"]'); },
    focus: () => page.evaluate(() => document.activeElement === document.body ? "nothing" : document.activeElement.dataset?.act || document.activeElement.id || document.activeElement.tagName),
    seen: (selector) => page.$eval(selector, (e) => { const r = e.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }),
    until: (selector, has_) => page.waitForFunction(([s, h]) => document.querySelector(s)?.textContent.includes(h), [selector, has_]),
    shot: async (label) => { if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${label}-${width}-${scheme}.png`, fullPage: true }); },
  };
  try {
    await page.goto(`${base}/#${at}`);
    await page.waitForSelector("main");
    await page.evaluate(() => document.fonts.ready);
    await run(p);
  } catch (e) {
    bad.push(`${name}: ${e.message.split("\n")[0]}`);
  }
  await context.close();
}

await part("no server", { live: false }, async (p) => {
  has("with no server it says it is off", await p.ctl(), "Live reading is off for now");
  lacks("and warns of no live reading", await p.ctl(), "AI can misread");
  is("and offers no reading", await p.page.$('[data-act="read"]'), null);
  is("and asks no server", cfg.asks, 0);
  await p.shot("none");
});

await part("asking", { status: "hold" }, async (p) => {
  has("the drawn line", await p.ctl(), "Two AI models read it live, and you see what gets flagged.");
  has("and that a reading can be wrong", await p.ctl(), "AI can misread, so check a value against the page before relying on it.");
  await p.page.waitForSelector('[data-act="read"]');
  lacks("no count before the answer", await p.ctl(), "left today");
  lacks("no message before the answer", await p.ctl(), "off for now");
  await p.shot("asking");
});

await part("ready", { siteKey: "key" }, async (p) => {
  await p.until(".ctl", "3 live readings left today");
  has("the note", await p.ctl(), "The page is read on its own, not checked against the rest of the loan file.");
  is("the robot check is not loaded before a reading is asked for", p.outside.length, 0);
  await p.shot("ready");
});

await part("a reading", { siteKey: "key", post: "hang" }, async (p) => {
  await p.click('[data-h="blur"][data-v="2"]');
  await p.click('[data-sm="values.subtotal"]'); // the page opens with the total smudged: move the smudge, and back
  await p.click('[data-sm="values.total"]');
  await p.read();
  await p.until(".ctl h2", "Reading the page");
  has("how long", await p.ctl(), "so far. If nobody has used it for a while, this can take up to a minute.");
  await p.until(".who li:first-child", "Done");
  has("the second is still at it", await p.text(".who li:nth-child(2)"), "Reading");
  has("the checks wait", await p.text(".who li:nth-child(3)"), "Waiting for both");
  is("no controls while reading", await p.page.$("#smudge"), null);
  is("no dotted numbers while reading", await p.page.locator(".spot").count(), 0);
  is("the smudge stays drawn", await p.page.locator(".blot").count(), 1);
  is("sent once", cfg.posts.length, 1);
  is("what was sent", JSON.stringify(cfg.posts[0].body), JSON.stringify({ page: "h-inv", blur: 2, tilt: 0, smudge: "values.total", change: "", to: "" }));
  is("with the check's token", cfg.posts[0].token, "tok-1");
  is("the check is asked to stay out of sight", await p.page.evaluate(() => window.__asked.appearance), "interaction-only");
  await p.page.waitForTimeout(1100);
  has("the seconds count", await p.text("#secs"), "1");
  await p.shot("reading");
  await p.click('[data-view="how"]');
  await p.page.waitForSelector(".how");
  await p.click('[data-view="hard"]');
  await p.until(".ctl h2", "Reading the page"); // leaving does not lose it
  await p.click('[data-view="how"]');
  release("saved");
  await p.page.waitForTimeout(400);
  is("an answer that arrives elsewhere does not take over the screen", await p.page.locator(".how").count(), 1);
  await p.click('[data-view="hard"]');
  await p.until(".ctl h2", "1 of 24 values needs a check");
  has("what it means", await p.ctl(), "It would go to a person. The rest passed.");
  has("the blank", await p.text(".got li"), "Total Blank");
  has("the sure ones", await p.ctl(), "Sure");
  has("what is left", await p.ctl(), "2 live readings left today");
  has("a result names who read it", await p.page.innerText(".ctl"), "Read by a free model and Claude Haiku 5.5.");
  is("one mark, over the smudge", await p.page.locator(".sheetp .hit.dk").count(), 1);
  lacks("it is not called a saved reading", await p.ctl(), "saved reading");
  await p.shot("result");
  await p.click('[data-act="set"]');
  await p.page.waitForSelector("#smudge");
  is("the settings are kept", await p.page.$eval("#smudge", (e) => e.value), "values.total");
  has("and the count", await p.ctl(), "2 live readings left today");
});

/* a country Anthropic does not serve: saved readings only, and one line why */
const WHY = "Claude, one of its two AI readers, is offered only in certain countries. Everything else works.";
await part("elsewhere", { status: { state: "elsewhere" }, siteKey: "key" }, async (p) => {
  await p.until(".msg h2", "No live reading where you are");
  has("why", await p.ctl(), WHY);
  has("the line above no longer promises a live reading", await p.ctl(), "Spoil one of our pages to see what two AI models are up against.");
  lacks("nor says they read it live", await p.ctl(), "read it live");
  is("no reading offered", await p.page.$('[data-act="read"]'), null);
  is("no robot check is loaded", p.outside.length, 0);
  await p.shot("elsewhere");
  await p.click('.msg [data-act="saved"]');
  has("the saved one opens", await p.ctl(), "not your settings");
  await p.click('[data-act="unsaved"]');
  await p.until(".msg h2", "No live reading where you are");
  is("nothing was asked for", cfg.posts.length, 0);
});

await part("elsewhere, found on reading", { post: { outcome: "elsewhere" }, siteKey: "key" }, async (p) => {
  await p.until(".ctl", "3 live readings left today");
  await p.read();
  await p.until(".msg h2", "No live reading where you are");
  has("why, when the answer comes to a reading", await p.ctl(), WHY);
  lacks("and the line above follows", await p.ctl(), "read it live");
  lacks("no count is left standing", await p.ctl(), "left today");
  is("no reading offered again", await p.page.$('[data-act="read"]'), null);
});

const results = [
  ["half", "11 of 24 values need a check", ["The second reader did not answer. Only the values that a sum proves are sure.", "Read only once", "values in its table", "Total Blank"]],
  ["poor", "All 24 values need a check", ["The page is too blurred to trust any value on it, even where the two readings match.", "Read, but not trusted"]],
  ["clean", "Nothing was flagged", ["The two readings match on every value. Spoil the page a little more and read it again."]],
  ["sum", "3 of 24 values need a check", ["These would go to a person. The rest passed.", "Both readings: 325.90", "A sum it belongs to does not add up."]],
  ["two", "1 of 24 values needs a check", ["First reading: LM-20391", "Second reading: LM-2O391"]],
  ["many", "The readers saw more than one document here", ["So no value was taken from it. A person would look at the whole page. This try was counted."]],
  ["unknown", "The readers could not tell what this page is", ["They could not settle what kind of document it is, so no value was taken from it. A person would look at the whole page. This try was counted."]],
];
for (const [name, head, words] of results) {
  await part(name, { post: name }, async (p) => {
    if (["poor", "unknown", "many"].includes(name)) await p.click('[data-h="blur"][data-v="3"]');
    await p.read();
    await p.until(".ctl h2", head);
    is(`${name}: heading`, await p.head(), head);
    for (const one of words) has(`${name}: words`, await p.ctl(), one);
    has(`${name}: again`, await p.ctl(), "Spoil it differently");
    const marks = await p.page.$$eval(".sheetp .hit", (all) => all.map((e) => e.style.inset || e.style.left));
    if (["poor", "unknown", "many"].includes(name)) is(`${name}: one mark round the whole page`, JSON.stringify(marks), JSON.stringify(["8px"]));
    if (name === "clean") is("clean: no mark", marks.length, 0);
    const close = await p.page.$$eval(".ctl > h2.gap", (all) => all.filter((h) => h.previousElementSibling?.matches(".note") && parseFloat(getComputedStyle(h).marginTop) < 24).map((h) => h.textContent));
    is(`${name}: no heading crowds the line above it`, close.join(), "");
    if (name === "half") is("half: marks in one colour", await p.page.locator(".sheetp .hit:not(.one)").count(), 0);
    if (name === "half" || name === "poor") is(`${name}: the long tail is a list, not cards`, (await p.page.locator(".got li").count()) < 5, true);
    await p.shot(name);
  });
}

/* the marks point at a number, so they must not lie on it (DESIGN.md), at every width where they are boxes */
for (const name of ["two", "sum", "half"]) for (const width of [700, 768, 1024, 1280, 1440, 1920]) {
  await part(`marks clear of the print: ${name} at ${width}`, { post: name }, async (p) => {
    await p.read();
    await p.page.waitForSelector(".sheetp .hit");
    await p.page.waitForTimeout(300);
    const sheet = p.page.locator(".sheetp").first();
    const marked = (await sheet.screenshot({ animations: "disabled" })).toString("base64");
    await p.page.addStyleTag({ content: ".sheetp .hit:not(.dk){visibility:hidden}" });
    const bare = (await sheet.screenshot({ animations: "disabled" })).toString("base64");
    const covered = await p.page.evaluate(async ([a, b]) => {
      const dots = async (data) => {
        const image = new Image();
        image.src = `data:image/png;base64,${data}`;
        await image.decode();
        const canvas = new OffscreenCanvas(image.width, image.height).getContext("2d");
        canvas.drawImage(image, 0, 0);
        return canvas.getImageData(0, 0, image.width, image.height).data;
      };
      const [x, y] = [await dots(a), await dots(b)];
      let count = 0;
      for (let i = 0; i < y.length; i += 4) // a dot of print (dark grey) that the mark paints over
        if (Math.max(y[i], y[i + 1], y[i + 2]) < 140 && Math.abs(x[i] - y[i]) + Math.abs(x[i + 1] - y[i + 1]) + Math.abs(x[i + 2] - y[i + 2]) > 90) count++;
      return count;
    }, [marked, bare]);
    is(`${name} at ${width}: dots of print under a mark`, covered, 0);
    if (process.env.SHOTS) await (await import("node:fs/promises")).writeFile(`${process.env.SHOTS}/marks-${name}-${width}.png`, marked, "base64");
  }, { width, height: width > 1000 ? 900 : 1024 });
}

await part("unknown, not counted", { post: "unknown", counted: false }, async (p) => {
  await p.read();
  await p.until(".ctl h2", "could not tell");
  lacks("it does not say counted when it was not", await p.ctl(), "This try was counted");
  has("and still says who read", await p.ctl(), "Read by a free model and Claude Haiku 5.5.");
});

for (const [name, set, words] of [
  ["failed", { post: { outcome: "failed", counted: false } }, "No reading came back. Nothing was filled in, and this try was not counted."],
  ["failed counted", { post: { outcome: "failed", counted: true } }, "No reading came back. Nothing was filled in. This try was counted, because three failed ones have already been given back today."],
  ["failed unsettled", { post: { outcome: "failed" } }, "The answer did not arrive. This try may have been counted."],
  ["dropped", { post: "drop" }, "The answer did not arrive. This try may have been counted."],
]) {
  await part(name, set, async (p) => {
    await p.read();
    await p.until(".ctl h2", "Could not be read");
    has(`${name}: words`, await p.ctl(), words);
    await p.shot(name.replace(" ", "-"));
    await p.click('.ctl [data-act="read"]');
    await p.page.waitForFunction(() => document.querySelector(".ctl h2")?.textContent === "Could not be read");
    await p.page.waitForTimeout(300);
    is(`${name}: try again sends again`, cfg.posts.length, 2);
    await p.click('.ctl [data-act="set"]');
    await p.page.waitForSelector("#smudge");
  });
}

for (const [name, set, head, words, buttons] of [
  ["busy", { post: { outcome: "busy" } }, "Busy just now", "Other people's pages are being read. Your settings are kept. Try again in a minute.", ["Try again", "See a saved reading"]],
  ["bot", { post: { outcome: "bot" } }, "We could not check you are a person", "Nothing was read and no try was used. If it keeps failing, reload the page.", ["Try again", "See a saved reading"]],
]) {
  await part(name, set, async (p) => {
    await p.click('[data-h="blur"][data-v="2"]');
    await p.read();
    await p.until(".ctl h2", head);
    has(`${name}: words`, await p.ctl(), words);
    for (const b of buttons) has(`${name}: buttons`, await p.text(".msg"), b);
    is(`${name}: the settings stay`, await p.page.$eval('[data-h="blur"][data-v="2"]', (e) => e.getAttribute("aria-pressed")), "true");
    await p.shot(name);
    cfg.post = "saved";
    await p.click('.msg [data-act="read"]');
    await p.until(".ctl h2", "values needs a check");
  });
}

await part("bot check fails", { siteKey: "key" }, async (p) => {
  await p.page.evaluate(() => { window.__bot = "fail"; });
  await p.read();
  await p.until(".ctl h2", "We could not check you are a person");
  is("nothing was sent", cfg.posts.length, 0);
  await p.page.evaluate(() => { window.__bot = ""; });
  await p.click('.msg [data-act="read"]');
  await p.until(".ctl h2", "values needs a check");
});

await part("bot check blocked", { siteKey: "key", blocked: true }, async (p) => {
  await p.read();
  await p.until(".ctl h2", "We could not check you are a person");
  is("nothing was sent", cfg.posts.length, 0);
});

await part("bot check waits for a click", { siteKey: "key" }, async (p) => {
  await p.page.evaluate(() => { window.__bot = "hold"; });
  await p.until(".ctl", "left today");
  await p.read();
  await p.page.waitForSelector("#bot div");
  const box = await p.page.$eval("#bot", (e) => e.getBoundingClientRect().bottom);
  is("the box sits above the button", box <= (await p.page.$eval('[data-act="read"]', (e) => e.getBoundingClientRect().top)), true);
  is("the button waits", await p.page.$eval('[data-act="read"]', (e) => e.getAttribute("aria-disabled")), "true");
  has("and says why", await p.text("#act .go2"), "Checking you are a person");
  lacks("in place of the count", await p.text("#act"), "left today");
  const ground = () => p.page.$eval('[data-act="read"]', (e) => getComputedStyle(e).backgroundColor);
  await p.page.mouse.move(0, 0);
  const rest = await ground();
  await p.page.hover('[data-act="read"]', { force: true });
  await p.page.waitForTimeout(250);
  is("a waiting button does not answer the pointer", await ground(), rest);
  await p.shot("check");
  await p.click('[data-act="theme"]'); // a redraw must not lose the check
  await p.page.waitForSelector("#bot div");
  await p.page.evaluate(() => window.__pass());
  await p.until(".ctl h2", "values needs a check");
  is("sent once, with the token", `${cfg.posts.length} ${cfg.posts[0].token}`, "1 tok-held");
});

await part("another try waits for the check", { siteKey: "key", post: { outcome: "failed", counted: false } }, async (p) => {
  await p.read();
  await p.until(".ctl h2", "Could not be read");
  lacks("no check, no words", await p.ctl(), "Checking you are a person");
  await p.page.evaluate(() => { window.__bot = "hold"; });
  await p.click('.ctl [data-act="read"]');
  await p.page.waitForSelector("#bot div");
  has("it says why", await p.text(".msg .go2"), "Checking you are a person");
  await p.shot("check-again");
  cfg.post = "saved";
  await p.page.evaluate(() => window.__pass());
  await p.until(".ctl h2", "values needs a check");
  lacks("and no longer", await p.ctl(), "Checking you are a person");
});

/* every other "Try again" that can wait: a server that says it is busy, and a page that was offline when it asked */
for (const route of ["busy", "offline"]) {
  await part(`try again waits: ${route}`, { siteKey: "key", status: route === "busy" ? { state: "busy", left: 3, resets_at: RESETS } : "down" }, async (p) => {
    if (route === "offline") {
      await p.until(".msg h2", "Live reading is off for now");
      await p.page.context().setOffline(true);
      await p.click('[data-h="blur"][data-v="1"]');
      await p.until(".msg h2", "You are offline");
      await p.page.context().setOffline(false);
    }
    await p.page.waitForSelector('.msg [data-act="read"]');
    await p.page.evaluate(() => { window.__bot = "hold"; });
    await p.click('.msg [data-act="read"]');
    await p.page.waitForSelector("#bot div");
    is("the button waits", await p.page.$eval('[data-act="read"]', (e) => e.getAttribute("aria-disabled")), "true");
    has("it says why", await p.text(".msg .go2"), "Checking you are a person");
  });
}

await part("no robot check, no words about one", {}, async (p) => {
  await p.until(".ctl", "left today");
  await p.page.evaluate(() => new MutationObserver(() => { if (document.querySelector("main")?.textContent.includes("Checking you are a person")) window.__saw = true; })
    .observe(document.body, { subtree: true, childList: true, characterData: true }));
  await p.read();
  await p.until(".ctl h2", "values needs a check");
  is("never shown", await p.page.evaluate(() => !!window.__saw), false);
});

await part("leaving during the check", { siteKey: "key" }, async (p) => {
  await p.page.evaluate(() => { window.__bot = "hold"; });
  await p.read();
  await p.page.waitForSelector("#bot div");
  await p.click('[data-view="how"]');
  await p.click('[data-view="hard"]');
  await p.page.waitForSelector('[data-act="read"]:not([disabled])');
  lacks("no false failure", await p.ctl(), "could not check");
  lacks("no check still said", await p.ctl(), "Checking you are a person");
  is("nothing was sent", cfg.posts.length, 0);
});

for (const [name, status, head, words] of [
  ["used", { state: "used", left: 0, resets_at: RESETS }, "You have used today's three live readings", "They come back at 08:00 Singapore time (00:00 GMT+0 where you are). Everything else works."],
  ["paused", { state: "paused", left: 3, resets_at: RESETS }, "Live reading is paused", "It starts again at 08:00 Singapore time (00:00 GMT+0 where you are). Everything else works."],
  ["off", { state: "off" }, "Live reading is off for now", "Everything else works."],
  ["down", "down", "Live reading is off for now", "Everything else works."],
  ["busy-status", { state: "busy", left: 3, resets_at: RESETS }, "Busy just now", "Try again in a minute."],
]) {
  await part(name, { status }, async (p) => {
    await p.until(".msg h2", head);
    has(`${name}: words`, await p.ctl(), words);
    has(`${name}: a saved reading is offered`, await p.text(".msg"), "See a saved reading");
    if (name !== "busy-status") is(`${name}: no reading offered`, await p.page.$('[data-act="read"]'), null);
    await p.shot(name);
    await p.click('.msg [data-act="saved"]');
    has(`${name}: the saved one opens`, await p.ctl(), "not your settings");
    await p.click('[data-act="unsaved"]');
    await p.until(".msg h2", head);
  });
}

await part("offline", {}, async (p) => {
  await p.until(".ctl", "left today");
  await p.context.setOffline(true);
  await p.read();
  await p.until(".msg h2", "You are offline");
  has("words", await p.ctl(), "Your settings are kept. Read the page when you are back online.");
  await p.shot("offline");
  await p.context.setOffline(false);
  await p.click('.msg [data-act="read"]');
  await p.until(".ctl h2", "values needs a check");
});

await part("the last reading", { left: 0 }, async (p) => {
  await p.read();
  await p.until(".ctl h2", "values needs a check");
  has("none left", await p.ctl(), "0 live readings left today");
  await p.click('[data-act="set"]');
  await p.until(".msg h2", "You have used today's three live readings");
});

await part("the amount", {}, async (p) => {
  await p.page.selectOption("#chg", "values.total");
  await p.read();
  await p.page.waitForSelector("#terr");
  has("an empty amount is asked for", await p.text("#terr"), "Type an amount, such as 358.49");
  is("and nothing is sent", cfg.posts.length, 0);
  await p.page.fill("#to", "358.49");
  await p.page.press("#to", "Tab");
  await p.until("#terr", "That is the amount already printed. Type a different one.");
  await p.shot("printed");
  await p.read();
  await p.page.waitForTimeout(400);
  is("the printed amount is not sent", cfg.posts.length, 0);
  await p.page.fill("#to", "358.00");
  is("the refusal goes", await p.page.locator("#terr").count(), 0);
  await p.read();
  await p.until(".ctl h2", "values needs a check");
  is("sent as typed", `${cfg.posts[0].body.change} ${cfg.posts[0].body.to}`, "values.total 358.00");
  is("no site key, so the local token", cfg.posts[0].token, "local");
});

await part("what is kept", { live: false }, async (p) => {
  await p.page.waitForSelector("#run");
  const kept = await p.text("#run");
  has("the agreed words", kept, "For live reading, Cloudflare checks that you are a person, and a scrambled code made from your address counts three readings a day. The code changes daily, and we never store the address itself.");
  lacks("not in the future tense", kept, "will count");
}, { at: "how" });

/* a phone and a laptop: nothing scrolls sideways and every button is big enough to press */
for (const [width, height] of [[390, 844], [360, 740], [1024, 768], [1920, 1080]]) {
  for (const scheme of ["light", "dark"]) {
    for (const [name, post] of [["result", "saved"], ["poor", "poor"], ["half", "half"], ["two", "two"], ["unknown", "unknown"]]) {
      await part(`${name} at ${width} ${scheme}`, { post }, async (p) => {
        await p.until(".ctl", "left today");
        await p.shot("ready");
        await p.read();
        await p.until(".ctl h2", " ");
        await p.page.waitForTimeout(200);
        is(`${name} ${width}: nothing sideways`, await p.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
        await p.shot(name);
      }, { width, height, scheme });
    }
  }
}

/* ---- what the fresh review found (2026-12-26) ---- */
await part("an older browser", {}, async (p) => {
  await p.page.evaluate(() => delete ReadableStream.prototype[Symbol.asyncIterator]);
  await p.read();
  await p.until(".ctl h2", "values needs a check");
});

await part("the check never loads", { siteKey: "key", stalled: true }, async (p) => {
  await p.page.clock.install();
  await p.page.click('[data-act="read"]');
  await p.page.clock.fastForward(31000);
  await p.page.waitForSelector("text=We could not check you are a person"); // a test clock stops the other kind of wait
  cfg.stalled = false;
  await cfg.held.abort(); // the dead request ends, as one does in the end
  await p.page.click('.msg [data-act="read"]');
  await p.page.waitForSelector("text=values needs a check"); // the script is asked for again
});

await part("the check says it cannot run", { siteKey: "key" }, async (p) => {
  for (const name of ["timeout-callback", "unsupported-callback"]) {
    await p.page.evaluate(() => { window.__bot = "hold"; });
    await p.read();
    await p.page.waitForSelector("#bot div");
    await p.page.evaluate((n) => window.__asked[n](), name);
    await p.until(".ctl h2", "We could not check you are a person");
    await p.page.click('[data-h="blur"][data-v="1"]');
  }
});

await part("the keyboard keeps its place", { siteKey: "key", post: "hang" }, async (p) => {
  await p.page.evaluate(() => { window.__bot = "hold"; });
  await p.page.focus('[data-act="read"]');
  await p.page.keyboard.press("Enter");
  await p.page.waitForSelector("#bot div");
  await p.page.waitForTimeout(150);
  is("still on the button while the check runs", await p.focus(), "read");
  has("and it is said", await p.text("#live"), "Checking you are a person");
  await p.page.evaluate(() => window.__asked["before-interactive-callback"]());
  await p.page.waitForTimeout(150);
  has("a box to tick is said", await p.text("#live"), "Tick the box to show you are a person");
  await p.page.keyboard.press("Enter");
  is("pressing again does nothing", cfg.posts.length, 0);
  await p.page.evaluate(() => window.__pass());
  await p.until(".who li:first-child", "Done");
  await p.page.waitForTimeout(150);
  is("on the heading while reading", await p.focus(), "reading-head");
  has("the first reader is said", await p.text("#live"), "First reader done");
  await p.page.click('[data-act="theme"]');
  await p.page.focus("#reading-head");
  await p.page.setViewportSize({ width: 800, height: 900 });
  await p.page.waitForTimeout(200);
  is("and stays there when the width changes", await p.focus(), "reading-head");
  release("saved");
});

await part("a new width during the check", { siteKey: "key" }, async (p) => {
  await p.page.evaluate(() => { window.__bot = "hold"; });
  await p.read();
  await p.page.waitForSelector("#bot div");
  await p.page.setViewportSize({ width: 1200, height: 900 });
  await p.page.waitForTimeout(200);
  is("the old check is removed", await p.page.evaluate(() => window.__removed.join()), "1");
  await p.page.evaluate(() => window.__first["error-callback"]());
  lacks("an old check cannot fail the new one", await p.ctl(), "could not check");
  await p.page.evaluate(() => window.__pass());
  await p.until(".ctl h2", "values needs a check");
});

await part("try again on a phone", { siteKey: "key", post: { outcome: "failed", counted: false } }, async (p) => {
  await p.read();
  await p.until(".ctl h2", "Could not be read");
  await p.page.evaluate(() => { window.__bot = "hold"; });
  await p.click('.ctl [data-act="read"]');
  await p.page.waitForSelector("#bot div");
  is("the screen stays", await p.head(), "Could not be read");
  await p.page.evaluate(() => window.__asked["before-interactive-callback"]());
  await p.page.waitForTimeout(150);
  is("the box is on the screen", await p.seen("#bot"), true);
  cfg.post = "saved";
  await p.page.evaluate(() => window.__pass());
  await p.until(".ctl h2", "values needs a check");
}, { width: 390, height: 844 });

await part("busy on a phone", { post: { outcome: "busy" } }, async (p) => {
  await p.read();
  await p.until(".ctl h2", "Busy just now");
  await p.page.waitForTimeout(200);
  is("the whole message is on the screen", await p.seen(".msg"), true);
  await p.shot("busy-phone");
}, { width: 390, height: 844 });

for (const state of ["used", "off"]) {
  await part(`${state} arrives during the check`, { siteKey: "key", holdStatus: true }, async (p) => {
    await p.page.evaluate(() => { window.__bot = "hold"; });
    await p.read();
    await p.page.waitForSelector("#bot div");
    releaseStatus({ state, left: 0, resets_at: RESETS });
    await p.page.waitForSelector(".msg h2");
    await p.page.evaluate(() => window.__pass());
    await p.page.waitForTimeout(300);
    is(`${state}: nothing is sent from a screen that says so`, cfg.posts.length, 0);
    is(`${state}: and it stays`, await p.page.locator(".who").count(), 0);
    await p.page.waitForTimeout(150);
    is(`${state}: the keyboard is on the message`, await p.page.evaluate(() => document.activeElement.closest(".msg") ? "msg" : document.activeElement.tagName), "msg");
    has(`${state}: and it is said`, await p.text("#live"), state === "used" ? "You have used" : "Live reading is off");
  });
}

await part("offline with the check on", { siteKey: "key" }, async (p) => {
  await p.until(".ctl", "left today");
  await p.context.setOffline(true);
  await p.read();
  await p.until(".msg h2", "You are offline");
});

await part("a blip", { post: "cut" }, async (p) => {
  await p.until(".ctl", "3 live readings left today");
  cfg.status = { state: "ready", left: 2, resets_at: RESETS }; // the server has taken this one, though no answer comes
  await p.read();
  await p.until(".msg h2", "Live reading is off for now");
  cfg.post = "saved";
  await p.click('[data-h="blur"][data-v="1"]');
  await p.until(".ctl", "2 live readings left today");
  await p.read();
  await p.until(".ctl h2", "values needs a check");
});

await part("the first ask fails", { status: "down" }, async (p) => {
  await p.until(".msg h2", "Live reading is off for now");
  cfg.status = { state: "ready", left: 3, resets_at: RESETS };
  await p.click('[data-h="blur"][data-v="1"]');
  await p.until(".ctl", "3 live readings left today");
});

await part("the count after a lost answer", { post: "drop", fixedStatus: true }, async (p) => {
  await p.until(".ctl", "3 live readings left today");
  await p.read();
  await p.until(".ctl h2", "Could not be read");
  cfg.status = { state: "ready", left: 2, resets_at: RESETS };
  await p.click('.ctl [data-act="set"]');
  await p.until(".ctl", "2 live readings left today");
});

await part("no count when it cannot be asked", { post: "drop" }, async (p) => {
  await p.until(".ctl", "3 live readings left today");
  cfg.status = "down";
  await p.read();
  await p.until(".ctl h2", "Could not be read");
  await p.click('.ctl [data-act="set"]');
  await p.until(".msg h2", "Live reading is off for now");
  cfg.status = "hold";
  await p.click('[data-h="blur"][data-v="1"]');
  await p.page.waitForSelector('[data-act="read"]');
  lacks("an old count is not repeated", await p.ctl(), "left today");
});

await part("change the page during another try", { siteKey: "key", post: { outcome: "failed", counted: false } }, async (p) => {
  await p.read();
  await p.until(".ctl h2", "Could not be read");
  await p.page.evaluate(() => { window.__bot = "hold"; });
  await p.click('.ctl [data-act="read"]');
  await p.page.waitForSelector("#bot div");
  await p.click('.ctl [data-act="set"]');
  await p.page.waitForSelector("#smudge");
  await p.page.evaluate(() => window.__pass());
  await p.page.waitForTimeout(300);
  is("nothing more is sent", cfg.posts.length, 1);
  is("the button is ready", await p.page.$eval('[data-act="read"]', (e) => e.getAttribute("aria-disabled")), null);
});

await part("the day turns over", { status: { state: "used", left: 0, resets_at: "2000-01-01T00:00:00Z" } }, async (p) => {
  await p.until(".msg h2", "You have used");
  cfg.status = { state: "ready", left: 3, resets_at: RESETS };
  await p.click('[data-h="blur"][data-v="1"]');
  await p.until(".ctl", "3 live readings left today");
});

await part("the day is paused by this reading", { post: "half", fixedStatus: true }, async (p) => {
  await p.read();
  await p.until(".ctl h2", "values need a check");
  cfg.status = { state: "paused", left: 2, resets_at: RESETS };
  await p.click('[data-act="set"]');
  await p.until(".msg h2", "Live reading is paused");
});

await part("counted is not said", { post: { outcome: "read", result: { problem: "type_unknown" } } }, async (p) => {
  await p.read();
  await p.until(".ctl h2", "could not tell");
  lacks("then it is not claimed", await p.ctl(), "This try was counted");
});

await part("failed with none left", { post: { outcome: "failed", counted: true }, left: 0 }, async (p) => {
  await p.read();
  await p.until(".ctl h2", "Could not be read");
  is("no try that cannot work", await p.page.$('.ctl [data-act="read"]'), null);
});

await browser.close();
server.close();
console.log(bad.length ? `${bad.length} of ${n} failed\n${bad.join("\n")}` : `all passed (${n} checks)`);
process.exit(bad.length ? 1 : 0);
