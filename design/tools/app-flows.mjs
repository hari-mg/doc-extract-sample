// node design/tools/app-flows.mjs -> a person works through the built screens: keys, typing, undo, reload, downloads.
import { chromium } from "playwright-core";
import { readFile } from "node:fs/promises";
import { HOME, serve } from "./serve.mjs";

const bad = [];
let n = 0;
const is = (what, got, want) => { n++; if (got !== want) bad.push(`${what}: ${JSON.stringify(got)}, wanted ${JSON.stringify(want)}`); };
const has = (what, got, want) => { n++; if (!got.includes(want)) bad.push(`${what}: ${JSON.stringify(got.slice(0, 200))} lacks ${JSON.stringify(want)}`); };

const browser = await chromium.launch({ channel: "chrome" });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true, reducedMotion: "reduce", timezoneId: "Asia/Singapore" });
await serve(context);
const page = await context.newPage();
page.on("pageerror", (e) => bad.push(`page error: ${e.message}`));
page.on("console", (m) => { if (m.type() === "error") bad.push(`console: ${m.text()}`); });

const text = async (selector) => ((await page.$(selector)) ? (await page.innerText(selector)).replace(/\s+/g, " ").trim() : "");
const head = () => text("main h1");
const queue = () => text("aside .steps");
const press = async (key) => { await page.waitForTimeout(370); await page.keyboard.press(key); }; // faster would be a double press
const click = async (selector) => { await page.waitForTimeout(370); await page.click(selector); };
const type = async (value) => { await page.fill("#v", value); await page.press("#v", "Enter"); };
async function saved(kind) {
  const [file] = await Promise.all([page.waitForEvent("download"), page.click(`[data-dl="${kind}"]`)]);
  return { name: file.suggestedFilename(), bytes: await readFile(await file.path()) };
}

await page.goto(HOME);
await page.waitForSelector("main");
has("files: the way in", await text(".lead .cta"), "Check the 7 values waiting");
has("files: the list", await text(".fl"), "Millquern Cycles");
has("the first screen's example is from the test", await text(".hero"), "From the accuracy test: a page says 08/05/2026");
has("with what the first reader read", await text(".hero"), "First reading: 5 Aug 2026");
has("and the second", await text(".hero"), "Second reading: 8 May 2026");
has("the file's readers are named", await text(".cols"), "Read by Claude Sonnet 5.6 and Claude Haiku 5.5.");
is("the header says whose sample it is", await text("header .smp"), "Sample project by Hariharan Mohan, made-up data");
is("and the name leads to the case study", await page.getAttribute("header .smp a", "href"), "https://hariharanmohan.com/samples/doc-extract/");
const icons = await page.$$eval('link[rel="icon"]', (all) => all.map((l) => l.getAttribute("href")));
is("the site has two icons", icons.join(" "), "icon.png icon.svg");
is("and both are there", await page.evaluate(async (all) => (await Promise.all(all.map(async (href) => (await fetch(href)).ok))).join(" "), icons), "true true");
for (const [name, content] of [["og:title", "Document extraction that flags its doubts"], ["og:description", await page.getAttribute('meta[name="description"]', "content")]]) {
  is(`a shared link has its ${name}`, await page.$eval("head", (head, p) => head.querySelector(`meta[property="${p}"]`)?.content ?? "", name), content);
}
/* the longer line never takes a row of its own from 700 wide, and never runs off a phone */
for (const width of [320, 360, 390, 700, 768, 899, 900, 1199, 1200, 1210, 1280, 1366, 1439, 1440]) {
  await page.setViewportSize({ width, height: 900 });
  await page.waitForTimeout(150);
  const at = await page.$eval("header", (h) => {
    const words = document.createRange(); words.selectNodeContents(h.querySelector(".smp"));
    const data = h.querySelector(".smp"), at = data.textContent.indexOf("made-up data"), walk = document.createTreeWalker(data, NodeFilter.SHOW_TEXT), tail = document.createRange();
    for (let node, seen = 0; (node = walk.nextNode()); seen += node.length) {
      if (at >= seen && at < seen + node.length) { tail.setStart(node, at - seen); tail.setEnd(node, at - seen + "made-up data".length); break; }
    }
    return { over: words.getBoundingClientRect().right - (h.getBoundingClientRect().right), tall: h.getBoundingClientRect().height, tail: tail.getClientRects().length };
  });
  is(`the sample line stays inside the page at ${width}`, at.over <= 1, true);
  is(`"made-up data" stays on one line at ${width}`, at.tail, 1);
  if (width >= 700) is(`the header is one row at ${width}`, at.tall < 75, true);
}
await page.setViewportSize({ width: 1440, height: 900 });
/* two documents that disagree: one ink each, on the card, on the whole page and on a phone */
for (const [width, height] of [[1440, 900], [390, 844]]) {
  const inked = await context.newPage();
  await inked.setViewportSize({ width, height });
  await inked.goto(`${HOME}#review/bakery`);
  await inked.waitForSelector("main .two .hit");
  const inks = (selector) => inked.$$eval(selector, (all) => all.map((e) => {
    const s = getComputedStyle(e), ring = s.borderTopWidth === "0px" ? s.backgroundColor : s.borderTopColor;
    return `${ring.match(/\d+/g).slice(0, 3).join(",")}${getComputedStyle(e, "::before").display === "none" ? "" : " and a second ink"}`;
  }).join(" | "));
  is(`one ink for each document on the card at ${width}`, await inks("main .two .hit"), "0,143,170 | 242,67,47");
  await inked.click('[data-act="full"]');
  await inked.waitForSelector(".wh .hit");
  is(`and on the whole pages at ${width}`, await inks(".wh .hit"), "0,143,170 | 242,67,47");
  await inked.close();
}

/* before anything is answered, the download gives nothing away */
await click('[data-view="results"]');
const early = JSON.parse((await saved("json")).bytes.toString());
const of = (data, document, column) => data.documents.find((d) => d.document === document).values[column];
is("unsettled amount is empty", of(early, "payslip-october.jpg", "net_pay").value, null);
is("unanswered spot check is empty", of(early, "application-form.pdf", "signed").value, null);

await click('[data-view="files"]');
await click(".lead .cta");
is("the first doubt", await head(), "Owner's yearly pay");
await page.keyboard.press("a");
await page.keyboard.press("a"); // at once: a double press
is("a double press answers one value", await head(), "Amount, 28 Oct");
has("the queue says how it was settled", await queue(), "Owner's yearly pay Accepted");
has("the message", await text(".toast"), "38,400");
is("a blank has no Accept", await page.$('[data-act="accept"]'), null);
await press("a");
is("and its key does nothing", await head(), "Amount, 28 Oct");

await press("c");
await type("-212.75");
is("corrected, on to the next", await head(), "Net pay");

await press("c");
await type("two thousand");
has("an amount that cannot be read is asked about", await text(".ty .bad"), "can't read that as an amount");
is("and nothing is saved", await head(), "Net pay");
has("the message is a whole sentence", await text(".ty .bad"), "as an amount. Check it. Save it as typed");
is("the way past it stands on its own line", await page.$eval(".ty .bad", (p) => {
  const words = document.createRange(); words.selectNodeContents(p.firstChild);
  return p.querySelector(".link").getBoundingClientRect().top >= words.getBoundingClientRect().bottom - 1;
}), true);
is("what was typed stays", await page.inputValue("#v"), "two thousand");
/* a short phone, so that the message starts below the screen's edge */
await page.setViewportSize({ width: 390, height: 560 });
await page.waitForTimeout(300); // the page redraws itself for a new width; let that pass first
await page.evaluate(() => scrollTo(0, 0));
await page.press("#v", "Enter");
is("on a phone the way past it is on the screen, clear of the edge", await page.$eval(".ty .bad .link", (link) => innerHeight - link.getBoundingClientRect().bottom >= 8), true);
await page.setViewportSize({ width: 1440, height: 900 });
await press("Escape");
await press("a");
is("on to the first spot check", await head(), "Signed");
has("our reading is kept back", await text("main.rv section"), "spot check");
is("no big value on a spot check", await page.$(".rv .op"), null);
await type("Yes");
is("matched", await head(), "Date, line 4");

await type("1 May 2020");
has("a mismatch shows both", await text(".mis"), "14 Oct 2026");
await press("o");
is("kept ours, on", await head(), "Date, line 5");
await press("Alt+n");
has("a spot check's choice is confirmed", await text(".mis"), "Not on the page");
await press("m");
is("on to the last", await head(), "Unit price, line 1");

await page.reload();
await page.waitForSelector("main");
is("reload keeps the place", await head(), "Unit price, line 1");
has("and the answers", await queue(), "Net pay Accepted");
await type("14.2");
is("all done", await head(), "Nothing left to check on this file");

await click('.tools [data-act="undo"]');
is("undo goes back to the value", await head(), "Unit price, line 1");
has("and it waits again", await queue(), "Unit price, line 1 Spot check");
await type("14.20");

await click("[data-results]");
has("results say all is settled", await text(".todo"), "Every value is settled");
const late = JSON.parse((await saved("json")).bytes.toString());
is("the accepted value", of(late, "application-form.pdf", "owner_yearly_pay").value, "38400");
is("the corrected value", late.documents[1].rows[6].amount.value, "-212.75");
is("the accepted reading", of(late, "payslip-october.jpg", "net_pay").value, "2337.60");
is("a kept spot check", late.documents[1].rows[3].date.value, "2026-10-14");
is("a spot check answered Not on the page", late.documents[1].rows[4].date.value, null);
for (const [kind, name] of [["excel", "bakery.xlsx"], ["csv", "bakery.csv.zip"]]) {
  const file = await saved(kind);
  is(`${kind} file name`, file.name, name);
  is(`${kind} is a zip`, file.bytes.subarray(0, 2).toString(), "PK");
}
await click("#t-changes");
has("changes list the undo", await text("#panel"), "Undone");
for (const said of ["What was done Before After Who and when", "Not settled", "You"]) has("a change says what it was, what it became and when", await text("#panel"), said);
is("a change carries its time", /\d{2}:\d{2}/.test(await text("#panel tbody")), true);
await click("#t-exceptions");
has("exceptions list what was flagged", await text("#panel"), "Net pay");

await page.goBack();
await page.waitForSelector(".rv, .hero");
has("Back returns to the review", page.url(), "#review/bakery");

/* a document of no known type */
await page.goto(`${HOME}#review/joinery/4%3Atype`);
await page.waitForSelector(".types");
await press("2");
has("a wrong type says so", await text(".unk .bad"), "does not look like a payslip");
await press("1");
has("named, its values are asked", await queue(), "Invoice date Blank");
has("the queue keeps the answer", await queue(), "Read as an invoice");
await press("u");
is("undo takes the reading back", (await queue()).includes("Invoice date Blank"), false);
await press("s");
has("set aside", await queue(), "Set aside");

/* theme, keys */
await click('[data-act="theme"]');
is("theme goes to Light", await text(".th"), "Light");
await click('[data-act="theme"]');
is("then Dark", await page.getAttribute("html", "data-theme"), "dark");
await page.reload();
await page.waitForSelector("main");
is("and is remembered", await text(".th"), "Dark");
await page.goto(`${HOME}#review/cycles`);
await page.waitForSelector(".rv");
await click('[data-act="keys"]');
const before = await queue();
await press("Alt+n"); // with Option it still works: it cannot be hit by accident
await press("o");
is("with keys off a letter alone does nothing", (await queue()) === before, true);

/* the other screens say what is true of this build */
await page.goto(`${HOME}#report`);
await page.waitForSelector(".rep");
/* every figure is the saved run's own, checked here against the file the run wrote */
const run = JSON.parse(await readFile(new URL("../../testset/runs/heldout/report.json", import.meta.url)));
const extra = JSON.parse(await readFile(new URL("../../testset/runs/heldout/figures.json", import.meta.url)));
const sheet = await text("main"), v = run.values;
is("no gap is left in the report", /\bnn\b|No run yet|undefined|NaN|\[object/.test(sheet), false);
has("the number that matters most", await text(".rep .first"), `${run.missed.length} of ${v.sure}`);
has("those sent to a person are beside it", await text(".rep .first"), `${v.need_person} of the ${v.total} values went to a person`);
for (const [what, said] of [["values right", `${v.right} of ${v.total} (99.4%)`], ["blanks left blank", `${run.planted_blank.kept} of ${run.planted_blank.total}`],
  ["whole documents", `${run.whole.all_right} of ${run.whole.documents}`], ["no person", `${run.whole.no_person} of ${run.whole.documents}`],
  ["rows", `${run.rows.found} of ${run.rows.in_key} (322 rows, each read 3 times)`], ["cost", "US$2.31"], ["time", "16 minutes"],
  ["who read", "Claude Sonnet 5.6, with Claude Haiku 5.5"], ["the three ways", "With both Second reader removed One reading trusted"],
  ["wrong and sure, three ways", `Wrong but sure ${run.missed.length} ${extra.no_second_reader.wrong_sure} ${extra.without_second.wrong_sure}`],
  ["without the second reading", `Single values sent to a person ${v.need_person} ${extra.no_second_reader.need_person} ${extra.without_second.need_person}`],
  ["table values three ways", `Table values sent to a person, over 3 readings ${extra.table.need_person} ${extra.no_second_reader.table.need_person} ${extra.without_second.table.need_person}`],
  ["what removed means", "Second reader removed is how this works with one model: a value is then sure only if a sum or the words on the page prove it."],
  ["table values beside the headline", `and so did ${extra.table.need_person} of the 3,864 table values, counted over 3 readings`],
  ["rows asked about", `${run.rows.asked} times, over 3 readings`], ["what was obeyed", "Instructions inside a document obeyed None 0 of 3"],
  ["how the misses went", "1 read wrong and 2 left empty"], ["files set aside", `${run.set_aside.due} more files`],
  ["how it was timed", "read one after another"], ["spot checks", "spot checks apart"], ["today's count", "give 493 of 495"],
  ["when", "Run on 26 Dec 2026, 00:35"],
  ["what the comparison means", "One reading trusted is one reading, believed unless a check in the code stops it. The system does not work this way."], ["which models the live demo reads with", "The live demo reads with Gemma 4, a free model, and Claude Haiku 5.5. That pair read the same test once, with its results above."],
  ["the change since", "One date rule was changed after the published run"], ["the values not right", "3 values were not right before a person looked"],
  ["both ways dates", "All 3 were dates that can be read two ways"]]) has(`report: ${what}`, sheet, said);
has("report: the answer comes first", await text(".rep .intro"),
  `${v.right} of ${v.total} values were right before anyone looked, and ${run.whole.no_person} of ${run.whole.documents} documents needed no person.`);
for (const said of ["Each wrong value", "Layout seen while tuning", "New layout", "Tick between two boxes Left blank, needs a check",
  "It stays for what the checks in code cannot see, such as two figures swapped, or a supplier taken for the customer."]) has("report: said", sheet, said);
for (const gone of ["Every one of them", "Never seen", "Not run", "has not been run", "once it is open"]) is(`report: ${gone} is gone`, sheet.includes(gone), false);
is("report: the public code is linked", await page.locator('.rep a[href="https://github.com/hari-mg/doc-extract-sample"]').count(), 1);
is("and in the page's own ink, not the browser's link blue", await page.locator('.rep a[href$="doc-extract-sample"]').evaluate((a) => getComputedStyle(a).color === getComputedStyle(a.parentElement).color), true);
/* the demo's own two models, beside the published pair: every figure from their saved run */
const demo = JSON.parse(await readFile(new URL("../../testset/runs/heldout-demo/report.json", import.meta.url)));
const demoExtra = JSON.parse(await readFile(new URL("../../testset/runs/heldout-demo/figures.json", import.meta.url)));
const beside = await text("#demo-models"), d = demo.values, sureWrong = new Set(demo.missed.map((m) => `${m.id} ${m.place}`)).size;
is("the demo's models fell short of the pass mark, as the section says", d.right < 0.98 * d.total, true);
for (const [what, said] of [["values right", `Values right before any person looks ${v.right} of ${v.total} (99.4%) ${d.right} of ${d.total} (93.7%)`],
  ["wrong and sure", `Wrong values marked sure ${run.missed.length} ${sureWrong}`],
  ["blanks", `Missing or unreadable values left blank ${run.planted_blank.kept} of ${run.planted_blank.total} ${demo.planted_blank.kept} of ${demo.planted_blank.total}`],
  ["no person", `Documents that need no person ${run.whole.no_person} of ${run.whole.documents} ${demo.whole.no_person} of ${demo.whole.documents}`],
  ["readings", `Times each document was read ${run.runs} ${demo.runs}`],
  ["the second reading", `The second reading matters here: with no second reader at all, ${demoExtra.no_second_reader.need_person} of the ${d.total} values would go to a person instead of ${d.need_person}, with the same number of wrong values marked sure.`],
  ["one chance", "they had one chance to slip, not three"],
  ["a tick between boxes", "h016 Purpose of the loan Blank: the tick sits between two boxes Vehicle purchase"],
  ["the other tick", "h036 Purpose of the loan Blank: the tick sits between two boxes A second location"],
  ["the split row", "h009 Date, in an extra table row One row, split across two pages. The date is right, but it read two rows 2026-06-21"]]) has(`report, demo models: ${what}`, beside, said);
is("no claim that both runs had the same checks: a date rule changed between them", beside.includes("same checks"), false);
has("report: whose second reading stopped nothing", sheet, "For the published models, the second reading stopped no wrong value that the checks would have let through.");
is("as many wrong and sure with no second reader, as the sentence says", demoExtra.no_second_reader.wrong_sure, sureWrong);
is("every wrong value of the demo's is listed", await page.locator("#demo-models table").nth(1).locator("tbody tr").count(), sureWrong);
has("report: the line under the headline", await text(".rep .intro"), "These figures are for Claude models. The live demo reads first with a free model, which did less well: see the demo's models.");
is("the line's lines are evenly spaced, and the link still takes a finger", await page.locator(".rep .intro .note").nth(1).evaluate((e) => {
  const line = parseFloat(getComputedStyle(e).lineHeight), link = e.querySelector("[data-jump]").getBoundingClientRect().height;
  return Math.abs(e.getBoundingClientRect().height / line - Math.round(e.getBoundingClientRect().height / line)) < 0.1 && link >= 44;
}), true);
await page.locator('.rep .intro [data-jump="demo-models"]').click();
is("the line takes you to the section", await page.locator("#demo-models h2").evaluate((e) => e === document.activeElement && e.getBoundingClientRect().top < innerHeight), true);
is("every planted case has its count", await page.locator(".rep section.halves table.sm").first().locator("tbody tr").count(), Object.keys(extra.cases).length);
is("the mark sits at the share measured", await page.locator(".iv .track b").first().evaluate((e) => e.style.left), "93.9%");
is("by type, page and layout", await page.locator(".iv .track").count(), 9);
for (const width of [360, 390, 768, 1024]) { // a mark at 100% must stay on its line
  await page.setViewportSize({ width, height: 900 });
  await page.waitForTimeout(100);
  is(`no table of the report slides sideways at ${width}`, await page.$$eval(".rep .scroll", (all) => all.filter((e) => e.scrollWidth > e.clientWidth).length), 0);
  is(`no figure of the report spills over its neighbour at ${width}`, await page.$$eval(".rep th, .rep td", (all) => all.filter((e) => e.clientWidth && e.scrollWidth > e.clientWidth + 1).length), 0);
  is(`no column head of a small table breaks at ${width}`, await page.$$eval(".rep table.sm thead th", (all) => all.filter((th) => {
    const range = document.createRange(); range.selectNodeContents(th);
    return /^With(out)? it$/.test(th.textContent.trim()) && new Set([...range.getClientRects()].map((r) => Math.round(r.top))).size > 1;
  }).length), 0);
  is(`every count stays on one line at ${width}`, await page.$$eval(".rep section.halves table.sm tbody td:last-child", (cells) => cells.filter((td) => {
    const range = document.createRange(); range.selectNodeContents(td.firstElementChild);
    return new Set([...range.getClientRects()].map((r) => Math.round(r.top))).size > 1;
  }).length), 0);
  is(`no count of the demo models' table is broken inside itself at ${width}`, await page.$$eval("#demo-models table .nw", (parts) => parts.length >= 6 && parts.filter((part) => part.getClientRects().length > 1 || part.getBoundingClientRect().height > 2 * parseFloat(getComputedStyle(part).fontSize)).length), 0);
}
/* the hatching is the mark of a blank: a figure that was measured is solid ink */
is("the figure that matters is solid", await page.$$eval(".rep .first .big, .rep .first .big *", (all) => all.filter((e) => getComputedStyle(e).backgroundImage !== "none").length), 0);
is("paragraphs stand apart", await page.$$eval(".rep section > p + p", (all) => all.filter((p) => p.getBoundingClientRect().top - p.previousElementSibling.getBoundingClientRect().bottom < 6).length), 0);
await page.setViewportSize({ width: 1440, height: 900 });
await page.goto(`${HOME}#how`);
await page.waitForSelector(".how");
has("how it works gives the measured cost", await text("#run"), "US$2.31 at list price");
has("the expected figure is said to be the hosting", await text("#run"), "Under US$1 a month expected for hosting, worked out from list prices");
has("how it works says what the second live reader costs", await text("#run"),
  "The second live reader, Claude Haiku 5.5, costs about 0.1 to 0.4 US cents a page, with its own US$10 monthly cap.");
has("how it works says what a visitor's count is made from", await text("#run"), "a scrambled code made from your address counts three readings a day");
is("and no longer says the test is to come", (await text("#run")).includes("once the test is run"), false);
{ /* a later run with misses: a value wrong in all three readings, a lost row, a file read as the wrong type, no price */
  const later = JSON.parse(await readFile(new URL("../../web/data/files.json", import.meta.url)));
  const miss = (n, more) => ({ id: "h001", run: n, place: "pay_date", key: "2026-07-01", read: "2026-01-07", ...more });
  later.report.run.missed = [miss(1), miss(2), miss(3), miss(1, { id: "h002", place: "lost row 2", key: "Flour, 10.00", read: null }),
    miss(1, { id: "h003", place: "gross_pay, read as invoice", key: "payslip", read: "5000.00" })];
  later.report.run.per_100.usd_at_list_price = null;
  later.report.run.instructions.wrong_values = ["h004 total: 0.00"];
  const other = await context.newPage();
  await other.route("**/data/files.json", (route) => route.fulfill({ json: later }));
  await other.goto(`${HOME}#report`);
  await other.waitForSelector(".rep .iv");
  const said = async (selector) => (await other.innerText(selector)).replace(/\s+/g, " ").trim();
  has("a value wrong three times is one value", await said(".rep .first .big"), "2");
  has("and the line says what was counted", await said(".rep .first"), "2 values were wrong and marked sure in at least one reading. 457 were marked sure in every reading.");
  has("a lost row is counted apart", await said(".rep .first"), "1 more wrong table value or lost row");
  is("each miss is listed once", await other.locator(".rep .misses tbody tr").count(), 3);
  has("a single value of a misread file keeps its name", await said(".rep .misses"), "Gross pay, read as invoice");
  has("a wrong value in a file with an instruction is not called obeyed", await said(".rep"), "1 of 3 with a wrong value");
  is("no claim for the second reading when both let one through", (await said(".rep")).includes("stopped no wrong value"), true);
  has("with its name and its readings", await said(".rep .misses"), "h001 Pay date 2026-07-01 2026-01-07 1, 2 and 3");
  has("both sides of the comparison count alike", await said(".rep"), "Wrong but sure 3 0");
  await other.goto(`${HOME}#how`);
  await other.waitForSelector(".how");
  is("how it works stands without a price", (await said("#run")).includes("at list price for 100"), false);
  await other.close();
}
is("how it works shows a payslip beside its settings", await page.locator("#yours tbody tr").count(), 8);
await click('[data-jump="limits"]');
is("a jump link moves there", await page.evaluate(() => document.activeElement.textContent), "What the checks miss");

/* try a hard page: the preview does what the controls say, and only a real saved reading is shown as a reading */
await page.goto(`${HOME}#hard`);
await page.waitForSelector(".hard");
const said = () => page.getAttribute("#sheetp", "aria-label"), blurred = () => page.$eval("#sheetp img", (e) => getComputedStyle(e).filter);
has("live reading says it is off", await text(".msg"), "Live reading is off for now");
is("nothing offers to read the page", await page.locator('button:has-text("Read this page")').count(), 0);
is("a clean page is not blurred", await blurred(), "blur(0px)");
for (const [doc, key] of [["h-inv", "values.total"], ["h-pay", "values.net_pay"], ["h-st", "values.opening_balance"], ["h-form", "values.owner_yearly_pay"]].entries()) {
  await click(`[data-h="page"][data-v="${doc}"]`);
  is(`${key[0]} opens with one number smudged`, await page.$eval("#smudge", (e) => e.value), key[1]);
  is(`${key[0]}: and it shows on the page`, await page.locator("#sheetp .blot").count(), 1);
}
await click('[data-h="page"][data-v="0"]');
await click('[data-act="saved"]');
has("a saved reading names its readers", await text(".ctl .note"), "A saved reading by Claude Sonnet 5.6 and Claude Haiku 5.5, of this page");
await click('[data-act="unsaved"]');
await click('[data-h="blur"][data-v="3"]');
has("the picture says its blur", await said(), "blur strong");
is("the picture is blurred", (await blurred()) !== "blur(0px)", true);
await click('[data-sm="values.subtotal"]'); // the total is smudged already, so another number has the dots
is("the blot moves with it", await page.$eval("#smudge", (e) => e.value), "values.subtotal");
await click('[data-sm="values.total"]');
is("pressing a dotted number smudges it", await page.$eval("#smudge", (e) => e.value), "values.total");
is("one blot is drawn", await page.locator(".blot").count(), 1);
await page.selectOption("#chg", "values.subtotal");
await page.fill("#to", "12x");
await press("Tab");
has("an amount that cannot be read is refused with an example", await text("#terr"), "Type an amount, such as 325.90");
is("and nothing is drawn for it", await page.locator(".newval").count(), 0);
await page.fill("#to", "999.00");
/* one number cannot be both smudged and changed: the later choice stands */
await page.selectOption("#chg", "values.total");
is("changing the smudged number clears the smudge", `${await page.$eval("#smudge", (e) => e.value)}|${await page.locator(".blot").count()}`, "|0");
await page.selectOption("#smudge", "values.total");
is("smudging the changed number clears the change", `${await page.$eval("#chg", (e) => e.value)}|${await page.locator(".newval").count()}`, "|0");
await page.selectOption("#chg", "values.subtotal");
await page.selectOption("#smudge", "values.total");
await page.fill("#to", "999.00");
is("a typed amount is drawn on the page", await text(".newval"), "999.00");
is("the refusal goes", await page.locator("#terr").count(), 0);
await click('[data-act="saved"]');
has("the saved reading says it is not these settings", await text(".ctl"), "not your settings");
has("its count", await text(".ctl h2"), "1 of 24 values needs a check");
has("the smudged number was left blank", await text(".got li"), "Total Blank");
is("the typed amount is not on the saved page", await page.locator(".newval").count(), 0);
await click('[data-act="unsaved"]');
is("back keeps the settings", `${await page.$eval("#smudge", (e) => e.value)} ${await page.$eval("#to", (e) => e.value)}`, "values.total 999.00");
await click('[data-h="page"][data-v="3"]');
is("another page starts afresh: its own smudge and nothing else", `${await page.locator(".blot").count()} ${await page.locator(".newval").count()}`, "1 0");
is("a loan form has no amount to change", await page.locator("#chg").count(), 0);
for (const [at, label] of [["1", "Net pay"], ["2", "Opening balance"], ["3", "Owner's yearly pay"]]) {
  await click(`[data-h="page"][data-v="${at}"]`);
  await click('[data-act="saved"]');
  has(`the saved reading of page ${at}`, await text(".got"), `${label} Blank`);
  await click('[data-act="unsaved"]');
}

/* what the fresh reviews found, on a clean browser */
const second = await browser.newContext({ viewport: { width: 1024, height: 900 }, reducedMotion: "reduce" });
await serve(second);
const tab = await second.newPage();
tab.on("pageerror", (e) => bad.push(`page error: ${e.message}`));
const data = JSON.parse((await readFile(new URL("../../web/data/files.json", import.meta.url))).toString());
const bakery = data.files[0];
const idOf = (e) => `${e.doc}:${e.key ? e.key.join(".") : "type"}`;
const entry = (test) => bakery.queue.find(test);
const go = async (to, id, q) => { await to.goto(`${HOME}#review/${id}/${encodeURIComponent(idOf(q))}`); await to.waitForSelector("main h1"); };
const seen = async (to, selector) => ((await to.$(selector)) ? (await to.innerText(selector)).replace(/\s+/g, " ").trim() : "");
const later = () => tab.waitForTimeout(400);
/* before measuring: the redraw a new width asks for has happened and the two fonts are in */
const settled = () => tab.evaluate(async () => {
  await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  await Promise.all([...document.fonts].map((face) => face.load()));
  await document.fonts.ready;
});

const spot = entry((q) => q.kind === "random" && q.key.at(-1) === "unit_price"), signed = entry((q) => q.key?.at(-1) === "signed");
await go(tab, "bakery", spot);
await tab.fill("#v", "99.99");
await tab.press("#v", "Enter");
has("a spot check that differs is said", await seen(tab, ".mis"), "99.99");
await tab.waitForTimeout(150);
has("and is told to a screen reader", await seen(tab, "#live"), "99.99");
await go(tab, "bakery", signed);
await go(tab, "bakery", spot);
has("leaving and coming back does not undo it", await seen(tab, ".mis"), "99.99");
await tab.reload();
await tab.waitForSelector("main h1");
has("nor does a reload", await seen(tab, ".mis"), "99.99");

await go(tab, "bakery", signed);
has("a signature is asked as yes or no", await seen(tab, ".ty label"), "Yes or no");
await tab.fill("#v", "O. Tennick");
await tab.press("#v", "Enter");
has("a name is not an answer to it", await seen(tab, ".ty .bad"), "Type yes or no");
is("and there is no saving it as typed", await tab.$(".ty .bad .link"), null);
await later();
await tab.fill("#v", "Yes");
await tab.press("#v", "Enter");
has("yes matches", await seen(tab, "aside .steps"), "Signed Matched");

const other = await second.newPage();
await go(other, "bakery", bakery.queue[0]);
await later();
await go(tab, "bakery", bakery.queue[0]);
await tab.click('[data-act="accept"]');
await other.waitForTimeout(400);
await other.click('[data-act="theme"]');
await tab.reload();
await tab.waitForSelector("main h1");
has("another tab does not undo an answer", await seen(tab, "aside .steps"), "Owner's yearly pay Accepted");
await other.close();

/* the mark leaves room above and below the print */
const room = () => tab.$$eval(".crop .shot", (shots) => shots.flatMap((shot) => {
  const hit = shot.querySelector(".hit");
  if (!hit) return [];
  const all = shot.getBoundingClientRect(), mark = hit.getBoundingClientRect(), border = parseFloat(getComputedStyle(hit).borderTopWidth);
  const top = all.top + (parseFloat(hit.style.top) / 100) * all.height, bottom = top + (parseFloat(hit.style.height) / 100) * all.height;
  const inks = hit.matches(".one, .two") ? 0 : 3; // the second ink is set 3 down
  return [Math.min(top - (mark.top + border + inks), mark.bottom - border - bottom)];
}));
await go(tab, "bakery", bakery.queue[0]);
for (const gap of await room()) is("room between the mark and the print, at least 3", gap >= 2.5, true);
const boxes = await tab.$$eval(".two .fc", (all) => all.map((e) => e.getBoundingClientRect().top));
is("two documents are stacked at 1024", boxes.length === 2 && boxes[0] < boxes[1], true);

const alone = data.files.flatMap((f) => f.queue.map((q) => [f, q])).find(([, q]) => q.kind === "two" && (q.a == null || q.b == null));
if (alone) {
  await go(tab, alone[0].id, alone[1]);
  is("one reader alone is marked in one ink", await tab.$eval(".crop .hit", (e) => e.classList.contains("one")), true);
}
await tab.goto(`${HOME}#review/bakery/%`);
await tab.reload();
await tab.waitForSelector("main h1", { timeout: 3000 }).catch(() => bad.push("a broken address never opens"));
n++;
await tab.goto(`${HOME}#results/joinery`);
await tab.waitForSelector(".strip");
has("a document nothing was read from has its bar", await seen(tab, ".strip"), "not read");
/* a whole page is small: its mark stays off the print, and on a phone it is a marker pen (DESIGN.md, Mark on the page) */
await tab.setViewportSize({ width: 1024, height: 900 });
await go(tab, "bakery", bakery.queue[0]);
const inStrip = await tab.$$eval(".crop .hit", (all) => all.map((e) => {
  const on = e.parentElement.getBoundingClientRect(), value = on.left + parseFloat(e.style.left) / 100 * on.width;
  const shift = Math.max(0, parseFloat(getComputedStyle(e, "::before").translate) || 0);
  return e.getBoundingClientRect().left + shift + parseFloat(getComputedStyle(e).borderLeftWidth) - value;
}));
for (const by of inStrip) is("a strip's mark stands 2 px or more before the first letter", by <= -2, true);
await tab.click("[data-act=full]");
await tab.waitForSelector(".full .hit");
const past = await tab.$$eval(".full .hit", (all) => all.map((e) => {
  const on = e.parentElement.getBoundingClientRect(), value = on.left + parseFloat(e.style.left) / 100 * on.width;
  const shift = Math.max(0, parseFloat(getComputedStyle(e, "::before").translate) || 0);
  return e.getBoundingClientRect().left + shift + parseFloat(getComputedStyle(e).borderLeftWidth) - value;
}));
for (const by of past) is("a whole page's mark stands 1.5 px or more before the first letter", by <= -1.5, true);
await tab.setViewportSize({ width: 390, height: 844 });
await settled();
const pen = (e) => `${getComputedStyle(e).backgroundImage.slice(0, 15)} ${getComputedStyle(e).borderTopWidth}`;
for (const how of await tab.$$eval(".full .hit", (all) => all.map((e) => `${getComputedStyle(e).backgroundColor} ${getComputedStyle(e).borderTopWidth}`)))
  is("on a phone each document's mark is its one ink over the print", /^rgba\((0, 143, 170|242, 67, 47), [\d.]+\) 0px$/.test(how), true);
{ /* any other card: the mark is both inks, side by side */
  const [file, read] = data.files.flatMap((f) => f.queue.map((q) => [f, q])).find(([, q]) => q.kind !== "cross" && q.mark && !(["two", "one"].includes(q.kind) && (q.a == null || q.b == null)));
  await go(tab, file.id, read);
  if (!(await tab.$(".full"))) await tab.click("[data-act=full]");
  await tab.waitForSelector(".full .hit");
  is("on a phone it is colour over the print, both inks", await tab.$eval(".full .hit", pen), "linear-gradient 0px");
}
await tab.goto(`${HOME}#hard`);
await tab.click('[data-h=page][data-v="3"]');
await tab.click("[data-act=saved]");
const ring = await tab.$eval(".sheetp .hit.dk", (e) => `${getComputedStyle(e).backgroundImage} ${getComputedStyle(e).outlineStyle}`);
is("over a smudge, where a marker vanishes, it is a ring", ring, "none solid");
/* where the preview is a table, the two dots and "Needs a check" stay on one line */
await tab.setViewportSize({ width: 1440, height: 900 });
await tab.goto(`${HOME}#files`);
await settled();
const tall = await tab.$eval(".cols .sheet td.doubt", (e) => e.clientHeight - parseFloat(getComputedStyle(e).paddingTop) - parseFloat(getComputedStyle(e).paddingBottom) - parseFloat(getComputedStyle(e).lineHeight));
is("the two dots and Needs a check share a line", tall < 6, true);
/* a dotted outline round a number you can press stands clear of its figures */
await tab.goto(`${HOME}#hard`);
await tab.reload();
await tab.waitForSelector(".sheetp .spot");
await settled();
const tight = await tab.evaluate(async () => {
  const page = (await (await fetch("data/files.json")).json()).hard.pages[0], out = [];
  for (const e of document.querySelectorAll(".sheetp .spot")) {
    const [x0, y0, x1, y1] = page.smudge.find((one) => one.key === e.dataset.sm).box;
    const on = e.offsetParent.getBoundingClientRect(), mark = e.getBoundingClientRect(), line = parseFloat(getComputedStyle(e).borderTopWidth);
    out.push(Math.min(on.left + x0 * on.width - (mark.left + line), mark.right - line - (on.left + x1 * on.width),
      on.top + y0 * on.height - (mark.top + line), mark.bottom - line - (on.top + y1 * on.height)));
  }
  return out;
});
for (const gap of tight) is("a dotted outline stands 2 px or more clear of its number", gap >= 2, true);
/* the whole document: a closer look, and the page as text */
const third = await browser.newContext({ viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" });
await serve(third);
const eye = await third.newPage();
eye.on("pageerror", (e) => bad.push(`page error: ${e.message}`));
const tap = async (selector) => { await eye.waitForTimeout(370); await eye.click(selector); };
const press2 = async (key) => { await eye.waitForTimeout(370); await eye.keyboard.press(key); };
const wide = () => eye.$eval(".full .shot img", (i) => i.getBoundingClientRect().width);
const wordsShown = () => eye.$$eval(".ptext", (all) => all.map((e) => e.innerText).join("\n"));
const whole = async (q) => { await go(eye, "bakery", q); await tap('[data-act="full"]'); };
const net = entry((q) => q.key?.at(-1) === "net_pay"), dated = entry((q) => q.kind === "random" && q.doc === 1 && q.key?.at(-1) === "date");

await eye.goto(HOME);
await eye.waitForSelector("main");
await whole(net);
is("the picture comes first", await eye.getAttribute('[data-act="aspicture"]', "aria-pressed"), "true");
const fit = await wide();
await tap('[data-act="zoom"]');
is("zoomed, the page is at least twice as wide", (await wide()) >= fit * 2, true);
has("the button says the way back", await seen(eye, '[data-act="zoom"]'), "Fit the page");
is("and keeps the focus", await eye.evaluate(() => document.activeElement.dataset.act), "zoom");
is("the marked value is in view", await eye.$eval(".full", (frame) => {
  const mark = frame.querySelector(".hit").getBoundingClientRect(), box = frame.getBoundingClientRect();
  return mark.left >= box.left && mark.right <= box.right && mark.top >= box.top && mark.bottom <= box.bottom && box.bottom <= innerHeight + 1;
}), true);
has("the frame says it is zoomed", await eye.getAttribute(".full", "aria-label"), "zoomed");
await eye.focus(".full");
const spotAt = await eye.$eval(".full", (frame) => `${frame.scrollLeft} ${frame.scrollTop}`);
await eye.keyboard.press("ArrowUp");
await eye.keyboard.press("ArrowLeft");
await eye.waitForTimeout(400);
is("the keyboard moves around it", (await eye.$eval(".full", (frame) => `${frame.scrollLeft} ${frame.scrollTop}`)) !== spotAt, true);
await tap('[data-act="zoom"]');
is("and back to the whole page", Math.abs((await wide()) - fit) < 1, true);
await eye.evaluate(() => scrollTo(0, document.body.scrollHeight));
is("the switch stays in reach", await eye.$eval(".pbar", (bar) => Math.abs(bar.getBoundingClientRect().top) < 2), true);
await tap('[data-act="astext"]');
is("as text there is no picture", await eye.$(".full"), null);
is("nor a zoom button", await eye.$('[data-act="zoom"]'), null);
has("the page's words, a column set apart", await wordsShown(), "Gross pay   2,850.00");
has("a scan says who read them", await wordsShown(), "an AI model read these words");
has("a smudge stays unread", await wordsShown(), "[cannot be read]");
await tap('[data-act="full"]');
await tap('[data-act="full"]');
is("opening again starts with the picture", await eye.$(".ptext"), null);
await tap('[data-act="astext"]');
await tap(`[data-go="${idOf(entry((q) => q.kind === "cross"))}"]`);
await tap('[data-act="full"]');
is("another value starts with the picture", await eye.$(".ptext"), null);

/* a scan's words wait while any spot check on that document does: another value on the same page would give it away */
const blank = entry((q) => q.kind === "blank"), lines = bakery.queue.filter((q) => q.kind === "random" && q.doc === 1);
is("the statement has two spot checks", lines.length, 2);
for (const q of [dated, blank]) {
  await whole(q);
  await tap('[data-act="astext"]');
  has("a scan's words wait for its spot checks", await wordsShown(), "spot checks on it");
  is("and give nothing away", (await wordsShown()).includes("Oct"), false);
}
for (const q of lines) {
  await go(eye, "bakery", q);
  await eye.waitForTimeout(400);
  await eye.fill("#v", "1 May 2020");
  await eye.press("#v", "Enter");
  await eye.waitForTimeout(400);
  await tap('[data-act="full"]');
  await tap('[data-act="astext"]');
  is(q === lines[0] ? "one of two typed: still waiting" : "both typed: they show", (await wordsShown()).includes("14 Oct 2026"), q === lines[1]);
}
await whole(signed);
await tap('[data-act="astext"]');
has("a page with its own text does not wait", await wordsShown(), "O. Tennick");
is("and says nothing of a model", (await wordsShown()).includes("AI model"), false);

await eye.setViewportSize({ width: 390, height: 844 });
await whole(net);
const small = await wide();
await tap('[data-act="zoom"]');
is("on a phone the zoom is as much", (await wide()) >= small * 2, true);
is("and the screen does not scroll sideways", await eye.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
/* the value is seen, not just in the frame: below the switch and above the foot of the screen, on a small phone too */
const marked = () => eye.evaluate(() => {
  const mark = document.querySelector(".full .hit").getBoundingClientRect(), bar = document.querySelector(".pbar").getBoundingClientRect();
  const tools = document.querySelector(".tools"), foot = getComputedStyle(tools).position === "sticky" ? tools.getBoundingClientRect().top : innerHeight;
  return mark.top >= Math.max(0, bar.bottom) && mark.bottom <= Math.min(innerHeight, foot);
});
for (const [w, h] of [[390, 844], [360, 640], [320, 360], [320, 256]]) {
  await eye.setViewportSize({ width: w, height: h });
  await whole(entry((q) => q.kind === "cross"));
  await whole(net);
  is(`the value is seen on the whole page, ${w}`, await marked(), true);
  await tap('[data-act="zoom"]');
  is(`and closer, ${w}`, await marked(), true);
  await tap('[data-act="zoom"]');
  is(`and back again, ${w}`, await marked(), true);
  await tap('[data-act="astext"]');
  await tap('[data-act="aspicture"]');
  is(`and after the words, ${w}`, await marked(), true);
}

/* a new theme or width while looking closer keeps the place and the focus */
await eye.setViewportSize({ width: 1440, height: 900 });
await whole(entry((q) => q.kind === "cross"));
await whole(net);
await tap('[data-act="zoom"]');
await eye.focus(".full");
await eye.$eval(".full", (frame) => { frame.scrollLeft = 0; frame.scrollTop = 0; });
await eye.emulateMedia({ colorScheme: "dark" });
await eye.waitForTimeout(400);
is("a new theme keeps the place in the closer page", await eye.$eval(".full", (frame) => frame.scrollLeft + frame.scrollTop), 0);
is("and the focus", await eye.evaluate(() => document.activeElement.matches(".full.big")), true);
await eye.emulateMedia({ colorScheme: "light" });
is("a screen reader still has the picture", await eye.$eval(".full.big [role=img]", (e) => e.getAttribute("aria-label")).catch(() => "none"), "Payslip, at Net pay, page 1");

await whole(entry((q) => q.kind === "cross"));
await whole(net);
await tap('[data-act="astext"]');
await eye.focus(".ptext");
await eye.setViewportSize({ width: 1280, height: 900 });
await eye.waitForTimeout(400);
is("a new width keeps the focus in the words", await eye.evaluate(() => document.activeElement.matches(".ptext")), true);
await eye.setViewportSize({ width: 1440, height: 900 });

/* a key for every action */
await whole(entry((q) => q.kind === "cross"));
await whole(net);
await press2("t");
is("T shows the words", await eye.$$eval(".ptext", (all) => all.length), 1);
await press2("p");
is("P the picture", await eye.$$eval(".ptext", (all) => all.length), 0);
await press2("z");
is("Z looks closer", await eye.$$eval(".full.big", (all) => all.length), 1);
has("the keys are shown", await seen(eye, ".pbar"), "Z");

/* opening it from the heading with D keeps the focus in the page */
await go(eye, "bakery", net);
await eye.focus("main h1");
await press2("d");
is("the focus is not dropped", await eye.evaluate(() => document.activeElement !== document.body), true);

/* on a phone the message after an answer does not lie on the switch */
await eye.setViewportSize({ width: 390, height: 844 });
await go(eye, "bakery", entry((q) => q.kind === "cross"));
await tap('[data-act="accept"]');
await tap('[data-act="full"]');
is("the switch can be tapped after an answer", await eye.evaluate(() => {
  const button = document.querySelector('[data-act="zoom"]'), box = button.getBoundingClientRect();
  const on = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
  return button.contains(on) ? "yes" : `${on?.tagName}.${on?.className} at ${Math.round(box.y)}, message ${!!document.querySelector(".toast")}`;
}), "yes");
await third.close();

/* the fonts come from the page's own folder, and nothing is asked of another host */
const asked = [];
tab.on("request", (r) => asked.push(r.url()));
await tab.goto(`${HOME}#files`);
await tab.reload();
await tab.waitForSelector("main h1");
const loaded = await tab.evaluate(async () => { await document.fonts.ready; return [...new Set([...document.fonts].filter((f) => f.status === "loaded").map((f) => f.family.replaceAll('"', "")))].sort().join(", "); });
is("both of the look's fonts are in use", loaded, "Atkinson Hyperlegible Next, Host Grotesk");
is("nothing is asked of another host", asked.filter((u) => !u.startsWith(HOME) && !u.startsWith("data:")).join(" "), "");
/* a tinted letter stays inside its tint: nothing changes just under it when the letters are taken away */
for (const width of [390, 1280]) {
  await tab.setViewportSize({ width, height: 900 });
  await tab.goto(`${HOME}#files`);
  await tab.waitForSelector(".hero .op .df");
  await tab.evaluate(() => document.fonts.ready);
  const under = await tab.$$eval(".hero .op .df", (es) => es.map((e) => e.getBoundingClientRect()).filter((r) => r.width > 0).map((r) => ({ x: r.x, y: r.bottom + scrollY + 0.5, width: r.width, height: 6 })));
  is(`there are tinted letters to look under at ${width}`, under.length > 0, true); // one not drawn has no box to picture
  const take = async () => Promise.all(under.map(async (clip) => (await tab.screenshot({ clip, fullPage: true })).toString("base64")));
  const inked = await take();
  const hide = await tab.addStyleTag({ content: ".hero .op .df, .hero .op .df * { color: transparent !important; }" });
  const bare = await take();
  await hide.evaluate((e) => e.remove());
  is(`no letter hangs out of its tint at ${width}`, inked.filter((picture, i) => picture !== bare[i]).length, 0);
}
await second.close();

await browser.close();
for (const line of bad) console.log("FIX", line);
console.log(`${n} checks, ${bad.length} to fix`);
process.exitCode = bad.length ? 1 : 0;
