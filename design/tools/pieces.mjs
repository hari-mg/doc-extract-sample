// node design/tools/pieces.mjs -> a person sets aside a file that can only be set aside, and is told of hidden words.
// It makes its own data (design/tools/rowcase.py <folder> pieces).
import { chromium } from "playwright-core";
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("../..", import.meta.url)), made = mkdtempSync(join(tmpdir(), "pieces-"));
execFileSync(join(ROOT, ".venv/bin/python"), ["-B", join(ROOT, "design/tools/rowcase.py"), made, "pieces"]);
process.env.ROWS = made;
const { HOME, serve } = await import("./serve.mjs");

const bad = [];
let n = 0;
const is = (what, got, want) => { n++; if (JSON.stringify(got) !== JSON.stringify(want)) bad.push(`${what}: ${JSON.stringify(got)}, wanted ${JSON.stringify(want)}`); };
const has = (what, got, want) => { n++; if (!got.includes(want)) bad.push(`${what}: ${JSON.stringify(got.slice(0, 300))} lacks ${JSON.stringify(want)}`); };

const browser = await chromium.launch({ channel: "chrome" });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true, reducedMotion: "reduce" });
await serve(context);
const page = await context.newPage();
page.on("pageerror", (e) => bad.push(`page error: ${e.message} ${e.stack.split("\n").slice(1, 4).join(" | ")}`));
page.on("console", (m) => { if (m.type() === "error") bad.push(`console: ${m.text()}`); });

const text = async (selector) => ((await page.$(selector)) ? (await page.innerText(selector)).replace(/\s+/g, " ").trim() : "");
const head = () => text("main h1");
const queue = () => text("aside .steps");
const press = async (key) => { await page.waitForTimeout(370); await page.keyboard.press(key); };
const click = async (selector) => { await page.waitForTimeout(370); await page.click(selector); };
const acts = async () => (await page.$$eval("main .acts button span", (all) => all.map((e) => e.textContent.trim())));
const left = async () => +(await text("main .where")).match(/(\d+) left to check/)?.[1];
const go = async (hash) => { await page.goto("about:blank"); await page.goto(`${HOME}#${hash}`); await page.waitForSelector("main"); };
const fresh = async (hash) => { await go(hash); await page.evaluate(() => localStorage.clear()); await go(hash); };
async function download() {
  await click('[data-view="results"]');
  const [file] = await Promise.all([page.waitForEvent("download"), page.click('[data-dl="json"]')]);
  return JSON.parse((await readFile(await file.path())).toString());
}
const doc = (data, name) => data.documents.find((d) => d.document === name);
const answers = (data, name) => data.exceptions.filter((e) => e.document === name).map((e) => [e.label, e.reasons, e.answer]);

for (const [n, name, why, code] of [[4, "scan-0042.jpg", "More than one document is in this file.", "more_than_one"],
  [3, "invoice-fixings.pdf", "could not be read", "unreadable"]]) {
  const at = `review/joinery/${n}%3Atype`;
  await fresh(at);
  has(`${code}: why`, await text("main .why"), why);
  is(`${code}: its one answer`, await acts(), ["Set aside"]);
  let data = await download();
  is(`${code}: waits`, doc(data, name).waiting, true);

  await go(at);
  const before = await left();
  await press("s");
  has(`${code}: the key settles it`, await text(".toast"), "set aside");
  await go(at);
  is(`${code}: one fewer to check`, await left(), before - 1);
  is(`${code}: the screen says so`, await text("main .was"), "Settled: set aside.");
  is(`${code}: the one answer is not offered twice`, await acts(), []);
  const changes = await page.evaluate(() => JSON.stringify(localStorage));
  await press("s");
  is(`${code}: nor taken twice by its key`, await page.evaluate(() => JSON.stringify(localStorage)), changes);
  data = await download();
  is(`${code}: no longer waits`, doc(data, name).waiting, false);
  is(`${code}: listed with the answer`, answers(data, name).map((e) => [e[1], e[2]]), [[[code], "Set aside"]]);

  await go(at);
  await click('[data-act="undo"]');
  data = await download();
  is(`${code}: undo brings it back`, doc(data, name).waiting, true);

  await go(at);
  await click('main .acts [data-type=""]');
  data = await download();
  is(`${code}: the button does the same`, doc(data, name).waiting, false);

  await page.setViewportSize({ width: 390, height: 844 });
  await fresh(at);
  is(`${code}: on a phone too`, await acts(), ["Set aside"]);
  await page.setViewportSize({ width: 1440, height: 900 });
}

/* one press sets one document aside: the next one is never answered unseen */
const waits = async () => { const data = await download(); return ["invoice-fixings.pdf", "scan-0042.jpg"].map((name) => doc(data, name).waiting); };
for (const [way, twice] of [
  ["two quick presses", async () => { await page.keyboard.press("s"); await page.keyboard.press("s"); }],
  ["a held key", async () => { await page.keyboard.down("s"); await page.waitForTimeout(400); await page.keyboard.down("s"); await page.keyboard.up("s"); }],
  ["a double click", async () => { await page.dblclick('main .acts [data-type=""]'); }]]) {
  await fresh("review/joinery/3%3Atype");
  await page.waitForTimeout(370);
  await twice();
  is(`${way}: only the one seen`, await waits(), [false, true]);
}
await fresh("results/joinery");
has("the results say why, not ask what it is", await text("main #panel"), "Nothing was read from it. See why");
is("no type is asked for", (await text("main #panel")).includes("Say what it is"), false);

/* the number keys name a type only on the screen that asks for one */
await fresh("review/joinery/4%3Atype");
const open = await left();
await press("1");
await press("a");
is("no other key answers it", await left(), open);

/* the whole file can be finished */
await fresh("review/joinery");
for (let step = 0; step < 60; step++) {
  const one = await page.$('.acts [data-act="accept"], .acts [data-act="none"], .mis [data-act="ours"], .acts [data-type=""]');
  if (!one) break;
  await page.waitForTimeout(370);
  await one.click();
}
has("nothing is left", await text("main h1"), "Nothing left to check");

const line = "has words that are hidden, very small, covered or slanted. No value was confirmed from them.";
await fresh("review/bakery/1%3Arows.6.amount");
has("hidden words are told of", await text("main .note.flag"), `Page 1 ${line}`);
is("under the document's name, above the picture", await page.$eval("main .note.flag", (e) => !!e.previousElementSibling?.matches(".where")), true);
await click('[data-act="full"]');
has("on the whole document too", await text("main .note.flag"), `Page 1 ${line}`);
await fresh("review/bakery/3%3Arows.0.unit_price");
const two = await text("main .note.flag");
has("two pages", two, "Pages 1 and 2 have words that are hidden");
const flags = () => page.$$eval("main .note.flag", (all) => all.map((e) => e.textContent.replace(/\s+/g, " ").trim()));
await fresh("review/bakery/0%3Avalues.owner_yearly_pay");
is("both sides of a disagreement, by name", await flags(), [`application-form.pdf: Page 1 ${line}`, `payslip-october.jpg: Page 1 ${line}`]);
await fresh("results/bakery");
is("on the results each line names its document", await flags(), [`application-form.pdf: Page 1 ${line}`, `statement-october.pdf: Page 1 ${line}`,
  `payslip-october.jpg: Page 1 ${line}`, `invoice-october.pdf: Pages 1 and 2 ${line.replace("has", "have")}`]);
await fresh("review/cycles");
is("not on a document without them", await flags(), []);
await browser.close();
rmSync(made, { recursive: true, force: true });
console.log(`${n} checks, ${bad.length} to fix`);
for (const one of bad) console.log(`  ${one}`);
process.exit(bad.length ? 1 : 0);
