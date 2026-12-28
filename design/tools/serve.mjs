// Opens the built screens in Chrome with no server running: every request under http://app.test/ is read from web/.
import { readFile } from "node:fs/promises";
import { extname, join, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

const WEB = resolve(fileURLToPath(new URL("../../web", import.meta.url)));
/* ROWS=<folder>: that folder stands in for web/data, for the table-row screens (design/tools/rowcase.py) */
const DATA = process.env.ROWS ? resolve(process.env.ROWS) : join(WEB, "data");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png", ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".woff2": "font/woff2" };
export const HOME = "http://app.test/";

/* the page as if not deployed, so no tool ever calls the real server whatever the two lines say */
export const blank = (html) => String(html).replace(/(name="live-(?:server|bot-check)" content=")[^"]*"/g, '$1"');

/* answer every request under HOME from web/ */
export async function serve(context, data = DATA) {
  await context.route(`${HOME}**`, async (route) => {
    const asked = new URL(route.request().url()).pathname;
    const root = asked.startsWith("/data/") ? data : WEB, path = resolve(join(root, root === data ? asked.slice(5) : asked));
    const file = path === WEB ? join(WEB, "index.html") : path;
    try {
      if (!file.startsWith(root + sep)) throw new Error("outside");
      const bytes = await readFile(file);
      await route.fulfill({ body: file === join(WEB, "index.html") ? blank(bytes) : bytes, contentType: TYPES[extname(file)] ?? "application/octet-stream" });
    } catch {
      await route.fulfill({ status: 404, body: "not here" });
    }
  });
}

/* "hard@name" in a state: the page with a server named, standing in for that state of live reading */
const CASES = JSON.parse(await readFile(new URL("live-states.json", import.meta.url), "utf8"));
const RESETS = new Date(new Date().setUTCHours(48, 0, 0, 0)).toISOString().replace(".000", ""); // midnight UTC, always ahead: a past one is rightly ignored
const TURNSTILE = /challenges\.cloudflare\.com/;
export async function standIn(page, name) {
  await page.unroute(HOME);
  await page.unroute(`${HOME}api/**`);
  if (!name) return;
  /* "busywaiting": the server says it is busy, and the check for another try never answers */
  const status = name === "elsewhere" ? { state: "elsewhere" } : name === "used" ? { state: "used", left: 0 } : ["paused", "off"].includes(name) ? { state: name, left: 3 } : { state: name === "busywaiting" ? "busy" : "ready", left: 3 };
  /* "checking": the robot check never answers. "rechecking": it answers once, then not again. */
  const checked = ["checking", "rechecking", "busywaiting"].includes(name);
  await page.route(HOME, async (route) => route.fulfill({ contentType: "text/html",
    body: blank(await readFile(join(WEB, "index.html"), "utf8")).replace('name="live-server" content=""', `name="live-server" content="${HOME}api"`)
      .replace('name="live-bot-check" content=""', `name="live-bot-check" content="${checked ? "key" : ""}"`) }));
  await page.unroute(TURNSTILE);
  if (checked) await page.route(TURNSTILE, (route) => route.fulfill({ contentType: "text/javascript",
    body: `let passed = ${name !== "rechecking"}; window.turnstile = { remove() {}, render(box, o) { if (!passed) { passed = true; setTimeout(() => o.callback("tok"), 30); } return 1; } };` }));
  await page.route(`${HOME}api/**`, (route) => {
    if (route.request().method() === "GET") return route.fulfill({ contentType: "application/json", body: JSON.stringify({ ...status, resets_at: RESETS }) });
    if (name === "ready") return; // never answered: the reading screen
    const outcome = CASES[name] ? { outcome: "read", counted: true, result: CASES[name].result }
      : name === "counted" ? { outcome: "failed", counted: true } : ["failed", "rechecking"].includes(name) ? { outcome: "failed", counted: false } : { outcome: name };
    return route.fulfill({ contentType: "application/x-ndjson", body: `${JSON.stringify({ left: 2, resets_at: RESETS, ...outcome })}\n` });
  });
}

export async function open(chromium, { width, height, scheme = "light" }) {
  const browser = await chromium.launch({ channel: "chrome" });
  const context = await browser.newContext({ viewport: { width, height }, colorScheme: scheme, reducedMotion: "reduce", acceptDownloads: true, hasTouch: width < 700, isMobile: width < 700 });
  await serve(context);
  const page = await context.newPage(), errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.goto(HOME);
  await page.waitForSelector("main");
  await page.evaluate(() => document.fonts.ready);
  return { browser, context, page, errors };
}
