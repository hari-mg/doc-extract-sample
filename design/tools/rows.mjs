// node design/tools/rows.mjs -> a person works through the table-row questions on the built screens. It makes its own
// data (design/tools/rowcase.py): the example readings with a row taken out or doubled.
import { chromium } from "playwright-core";
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("../..", import.meta.url)), made = mkdtempSync(join(tmpdir(), "rows-"));
execFileSync(join(ROOT, ".venv/bin/python"), ["-B", join(ROOT, "design/tools/rowcase.py"), made]);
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
const invoice = (data) => data.documents.find((d) => d.document === "invoice-october.pdf");
const listed = (data, label) => data.exceptions.filter((e) => e.document === "invoice-october.pdf" && e.label === label);
const lines = (data) => invoice(data).rows.map((r) => r.line_total.value);
const ROW = "review/cycles/3%3Aask.0", STEP = "review/cycles/1%3Aask.0", TWICE = "review/joinery/2%3Aask.0";

/* ---- a row one reader missed, on an invoice */
await fresh(ROW);
is("the question's title", await head(), "A row in the table");
has("one side has no row", await text("main .lines .l2"), "No row here");
has("the other shows it", await text("main .lines .l1"), "Foam wrap, 25 m");
has("why", await text("main .why"), "Without this row the lines come to 177.00. The page's subtotal is 220.50. With it, they match.");
is("its answers", await acts(), ["Add row", "Correct", "Not on the page", "Can't read"]);
is("the strip is marked", !!(await page.$("main .crop .hit")), true);
is("to begin with", await left(), 4);

let data = await download();
is("the subtotal waits for the row", invoice(data).values.subtotal.value, null);
is("so does the table", lines(data), [null, null]);
is("the row is listed as open", listed(data, "A row in the table").map((e) => [e.row, e.answer]), [[null, null]]);
await click("#t-values");
is("and its cell says so, not the figure", (await text("#panel")).includes("220.50"), false);

await go(ROW);
await press("a"); // Add row
await go(ROW);
has("the queue says what was done", await queue(), "A row in the table Row added");
data = await download();
is("added: the three lines", lines(data), ["128.00", "49.00", "43.50"]);
is("the subtotal is settled by the sum", invoice(data).values.subtotal, { value: "220.50", state: "Sure", reasons: [] });
is("the row is listed once", data.exceptions.filter((e) => e.document === "invoice-october.pdf" && e.row === 3).map((e) => e.column), [null]);
await click("#t-rows");
has("the table shows the added row", await text("#panel"), "Row added");
is("nothing more is asked about the invoice", (await text(".todo")).includes("Check the 3"), true);

/* ---- not on the page: every figure of the sum is asked */
await go(ROW);
await click('.tools [data-act="undo"]');
await press("n");
await go("results/cycles");
await click("#t-exceptions");
is("an answered row does not say it will be checked once you answer", (await text("#panel")).split("once you answer").length - 1, 1); // the other row still waits
await go(ROW);
await click('.tools [data-act="undo"]');
is("undo goes back to the row", await head(), "A row in the table");
await press("n");
is("the figures of the sum join the queue", await left(), 6);
has("by name", await queue(), "Subtotal");
await go(`${ROW.replace("ask.0", "values.subtotal")}`);
has("with the reason", await text("main .why"), "The lines come to 177.00. The page's subtotal is 220.50. Each figure in that sum needs a check.");
data = await download();
is("not added: two lines", invoice(data).rows.length, 2);
is("and the subtotal stays empty", invoice(data).values.subtotal.value, null);
await click("#t-exceptions");
has("exceptions list the row's answer", await text("#panel"), "Not on the page");
await go(ROW);
await click('.tools [data-act="undo"]');
is("undoing the row takes the figures back out", await left(), 4);

/* ---- typing the row */
await press("c");
is("four boxes, filled with what was read", await page.$$eval(".rowf input", (all) => all.map((e) => e.value)), ["Foam wrap, 25 m", "3", "14.50", "43.50"]);
await page.fill("#r3", "4o.00");
await click(".ty .go");
has("an amount that cannot be read is asked about", await text(".ty .bad"), "can't read that as an amount");
is("what was typed stays", await page.inputValue("#r3"), "4o.00");
await page.fill("#r2", "14.00"); // a line that works on its own, but not against the subtotal
await page.fill("#r3", "42.00");
await page.press("#r3", "Enter");
is("saved, and the sum no longer fits: the typed figure is in that sum too", await left(), 7);
data = await download();
is("so the whole table waits", lines(data), [null, null, null]);
await go(ROW.replace("ask.0", "ask.0.line_total"));
is("a typed figure is not called a reading", await text("main .key"), "You typed: 42.00");
await press("a"); // the figure as typed
data = await download();
is("the typed line is in the table", lines(data), [null, null, "42.00"]);
is("and listed as changed", data.exceptions.filter((e) => e.row === 3 && e.column === "line_total").map((e) => e.value), ["42.00"]);
await click("#t-exceptions");
has("beside what was read", await text("#panel"), "Line total, added row Invoice 43.50");

/* ---- a row read twice */
await fresh(TWICE);
is("its answers", await acts(), ["Keep row", "Remove row", "Can't read"]);
has("the first reading has it twice", await text("main .lines .l1"), "The same row again");
has("the second once", await text("main .lines .l2"), "This row, once");
has("why", await text("main .why"), "The first reading has this row twice, which brings the lines to 1,238.00. The page's subtotal is 1,181.00.");
await press("c");
is("there is nothing to type", !!(await page.$(".rowf")), false);
const before = await left();
await press("n"); // Remove row
is("removed, and the copy's own question goes with it", await left(), before - 2);
has("and the queue says so", await queue(), "A row in the table Row removed");
is("the original's question stays", (await queue()).split("Item, line").length - 1, 1);
await fresh(TWICE);
await press("r"); // Can't read
is("a copy nobody can confirm is not kept", await left(), before - 2);
await fresh(TWICE);
await press("a"); // Keep row
is("kept, every figure of the sum is asked", (await left()) > before, true);

/* ---- a statement row: the balances */
await fresh(STEP);
has("why", await text("main .why"), "With this row the balances follow from each other.");
const at = await left();
await press("a");
is("added, nothing follows", await left(), at - 1);
await fresh(STEP);
await press("n");
is("not added: the broken step is asked", await left(), at + 1);

/* ---- typed before, typed again */
await fresh(ROW);
await press("c");
for (const i of [0, 1, 2, 3]) await page.fill(`#r${i}`, "");
await click(".ty .go");
has("an empty row is not saved, and says why", await text(".ty .bad"), "Type at least one value");
is("with nothing to save as typed", !!(await page.$(".ty .bad .link")), false);
await page.fill("#r0", "Foam wrap");
await page.fill("#r3", "43.50");
await page.press("#r3", "Enter");
await go(ROW);
await press("c");
is("correcting again starts from what was typed", await page.$$eval(".rowf input", (all) => all.map((e) => e.value)), ["Foam wrap", "", "", "43.50"]);

/* ---- two rows missed, one of them misread */
const TWO = "review/bakery/3%3Aask.0", OTHER = "review/bakery/3%3Aask.1";
const sacks = (data) => data.documents.find((d) => d.document === "invoice-october.pdf");
await fresh(TWO);
is("each question names its row", await head(), "A row in the table: Strong white flour, 16 kg");
is("and does not say what a sum will come to", (await text("main .why")).includes("lines come to"), false);
const start = await left();
await press("a");
is("the first answered", await left(), start - 1);
await go(OTHER);
await press("a");
has("the message says how many joined", await text(".toast"), "added to the queue"); // "more to check" read as "only that many left"
is("the misread line's figures are asked", await left(), start - 2 + 3);
await go(TWO.replace("ask.0", "ask.0.quantity"));
is("named as the added row's", await head(), "Quantity, added row: Strong white flour, 16 kg");
has("with what does not multiply out", await text("main .why"), "21 times 14.20 is 298.20, but the line total is 170.40.");
is("on the row's picture", !!(await page.$("main .crop .hit")), true);
is("only the reading that had the row is named", await text("main .key"), "First reading: 21");
data = await download();
is("its figure waits", [sacks(data).rows[0].quantity.value, sacks(data).rows[0].item.value], [null, "Strong white flour, 16 kg"]);
await click("#t-rows");
is("and the table says so", (await text("#panel")).includes("298.20"), false);
is("with a way to each", (await page.$$("#panel [data-go*='ask.0.']")).length, 3);
await go(TWO.replace("ask.0", "ask.0.quantity"));
await press("c");
await page.fill("#v", "12");
await page.press("#v", "Enter");
data = await download();
is("the correction is in the table", sacks(data).rows[0].quantity.value, "12");
await go(TWO);
await click('.tools [data-act="undo"]');
await click('.tools [data-act="undo"]');

/* ---- the only loan row is one the first reader missed */
await fresh("review/joinery/0%3Avalues.monthly_loan_payments");
is("the form is asked", await head(), "Loan payments a month");
has("saying why", await text("main .why"), "do not have the same rows, and with one of them it comes to 0.");
await go("results/joinery");
await click("#t-exceptions");
has("and the exceptions list it", await text("#panel"), "Loan payments a month");
await click("#t-values");
is("the values open", !!(await page.$("#panel table")), true);

/* ---- the whole document, and a phone */
const widths = () => page.$$eval("main .lines .cells>span", (all) => all.map((e) => e.getBoundingClientRect()));
await page.setViewportSize({ width: 1024, height: 768 });
await fresh(STEP);
let cells = await widths();
is("on a statement the description has the wide column", cells[1].width > cells[0].width, true);
is("and its two words sit on one line", cells[1].height <= cells[0].height + 1, true);
await press("c");
const boxes = await page.$$eval(".rowf input", (all) => all.map((e) => e.getBoundingClientRect().width));
is("so does its box", boxes[1] > boxes[0], true);
await page.setViewportSize({ width: 390, height: 844 });
await fresh(STEP);
cells = await widths();
is("on a phone the description sits beside the date", cells[1].top === cells[0].top, true);
is("and each cut of the row is marked", await page.$$eval("main .crop .shot", (all) => all.map((e) => !!e.querySelector(".hit"))), [true, true]);
await fresh(ROW);
await press("d");
is("the whole page opens with the row marked", !!(await page.$("main .full .hit")), true);
await page.setViewportSize({ width: 390, height: 844 });
await fresh(ROW);
is("nothing scrolls sideways on a phone", await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
is("two close cuts of the row", await page.$$eval("main .crop .shot", (all) => all.length), 2);

await page.setViewportSize({ width: 1440, height: 900 });
/* ---- an answer about a figure stays when a row's answer is changed */
const LINES = "review/bakery/3%3A";
await fresh(`${LINES}ask.0`);
await click('[data-act="accept"]');
await go(`${LINES}ask.1`);
await click('[data-act="none"]');
for (const [key, typed] of [["ask.0.line_total", "148.00"], ["rows.0.line_total", "650.00"]]) {
  await go(`${LINES}${key}`);
  is(`asked about ${key}`, (await head()).startsWith("Line total"), true);
  await press("c");
  await page.fill("#v", typed);
  await press("Enter");
}
await go(`${LINES}ask.1`);
await click('[data-act="accept"]');
data = await download();
const bakery = () => invoice(data).rows.map((r) => r.line_total.value);
is("both figures are still the person's", [bakery().includes("148.00"), bakery().includes("650.00")], [true, true]);
await go(`${LINES}rows.0.line_total`);
has("and can still be seen", await text("main"), "Settled: corrected, 650.00");

/* ---- the same row answer twice, then Undo */
await fresh(`${LINES}ask.0`);
await click('[data-act="accept"]');
await go(`${LINES}ask.1`);
await click('[data-act="none"]');
await go(`${LINES}rows.0.line_total`);
await press("c");
await page.fill("#v", "650.00");
await press("Enter");
await go(`${LINES}ask.1`);
await click('[data-act="none"]');
await click('.tools [data-act="undo"]');
data = await download();
is("takes back nothing about the figures", bakery().includes("650.00"), true);
await fresh(`${LINES}ask.0`);
await click('[data-act="accept"]');
await go(`${LINES}ask.1`);
await click('[data-act="none"]');
await go(`${LINES}ask.0.line_total`);
await press("a");
await go(`${LINES}ask.0`);
await click('[data-act="none"]');
await go(`${LINES}ask.0`);
await click('.tools [data-act="undo"]');
await click('.tools [data-act="undo"]');
await click('[data-view="results"]');
await click("#t-changes");
is("an Undo never takes back an answer already dropped", (await page.$$eval("#panel tbody tr", (all) => all.map((e) => e.innerText.replace(/\s+/g, " "))))
  .filter((row) => row.includes("Undone") && row.includes("Line total, added row")), []);

/* ---- blanks in rows that join the table: each is asked, and the screen draws it */
const blanks = mkdtempSync(join(tmpdir(), "blank-rows-"));
execFileSync(join(ROOT, ".venv/bin/python"), ["-B", join(ROOT, "design/tools/rowcase.py"), blanks, "blanks"]);
await context.unrouteAll();
await serve(context, blanks);
for (const [row, answer, key, title, document] of [
  ["review/joinery/2%3Aask.0", "accept", "2%3Arows.4.line_total", "Line total, line 5", "invoice-timber.pdf"],
  ["review/cycles/3%3Aask.0", "accept", "3%3Arows.3.unit_price", "Unit price, line 4", "invoice-october.pdf"],
  ["review/cycles/1%3Aask.0", "accept", "1%3Aask.0.description", "Description, added row", "statement-october.pdf"],
]) {
  await fresh(row);
  await click(`[data-act="${answer}"]`);
  has(`${title} is in the queue`, await queue(), title);
  await go(`review/${row.split("/")[1]}/${key}`);
  is(`${title} opens`, await head(), title);
  has(`${title} shows as blank`, await text("main .read"), "Blank");
  is(`${title} offers to type it`, (await acts()).includes("Type it in"), true);
  data = await download();
  const found = data.documents.find((d) => d.document === document);
  is(`${title} is not settled`, found.rows.flatMap((r) => Object.values(r)).some((c) => c.state === "Blank" && c.value == null && !c.answer), true);
}
rmSync(blanks, { recursive: true, force: true });

await browser.close();
rmSync(made, { recursive: true, force: true });
console.log(`${n} checks, ${bad.length} to fix`);
for (const one of bad) console.log(`  ${one}`);
process.exit(bad.length ? 1 : 0);
