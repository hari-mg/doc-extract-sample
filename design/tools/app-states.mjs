// The states of the built screens, for the checks: an address, then what a person does there.
//   "review/bakery|click:[data-act=edit]"   "review/joinery|press:4"
// Used when APP=1: APP=1 node design/tools/room.mjs [quick]
import { HOME, standIn } from "./serve.mjs";

const REVIEW = "review/bakery", SPOT = "review/bakery/1%3Arows.3.date", TYPE = "review/joinery/4%3Atype";
const ALL = "review/bakery|answer";
/* the whole document: as a picture, closer, as text; of a scan, of two documents and during a spot check */
const WHOLE = "|click:[data-act=full]", ZOOM = `${WHOLE}|click:[data-act=zoom]`, TEXT = `${WHOLE}|click:[data-act=astext]`, SCAN = "review/bakery/2%3Avalues.net_pay";
/* the live states of Try a hard page, against the stand-in of design/tools/serve.mjs */
const READ = "|click:[data-act=read]";
const LIVE_KEY = ["hard@ready", "hard@elsewhere", "hard@used", `hard@busy${READ}`, `hard@saved${READ}`, `hard@poor${READ}`];
const LIVE_REST = [`hard@ready${READ}`, "hard@paused", "hard@off", `hard@bot${READ}`, `hard@failed${READ}`, `hard@counted${READ}`, `hard@half${READ}`,
  `hard@sum${READ}`, `hard@two${READ}`, `hard@clean${READ}`, `hard@unknown${READ}`, `hard@many${READ}`,
  `hard@checking${READ}`, `hard@rechecking${READ}${READ}`, `hard@busywaiting${READ}`, "hard@ready|select:#chg=values.total|fill:#to=358.49|press:Tab"];
const OWN_KEY = ["/404.html", "files", "review/cycles/3%3Avalues.supplier", "results/cycles", REVIEW, `${REVIEW}${WHOLE}`, `${SCAN}${ZOOM}`, `${REVIEW}${TEXT}`, `${REVIEW}|click:[data-act=edit]`, TYPE, "results/bakery", `${SPOT}|fill:#v=9 Oct 2026|click:.ty .go`, "report", "how", "hard", "hard|click:[data-act=saved]", ...LIVE_KEY];
const OWN_REST = ["review/bakery/1%3Arows.6.amount", "review/bakery/2%3Avalues.net_pay", "review/bakery/0%3Avalues.signed", SPOT, `${SPOT}|fill:#v=1 May 2020|click:.ty .go`,
  `${REVIEW}|click:[data-act=edit]|fill:#v=3/4/2026|click:.ty .go`, `${REVIEW}${ZOOM}`, `${SCAN}${TEXT}`, `${SPOT}${TEXT}`, `${SPOT}${ZOOM}`, `${REVIEW}|click:[data-act=accept]`, `${REVIEW}|click:[data-act=accept]|click:.steps button`,
  ALL, "review/cycles", `${TYPE}|click:[data-type=payslip]`, `${TYPE}|click:[data-type=invoice]`, `${TYPE}|click:[data-type=""]`,
  "results/bakery|click:#t-rows", "results/bakery|click:#t-exceptions", "results/bakery|click:#t-changes", `${ALL}|click:[data-results]`, `${ALL}|click:[data-results]|click:#t-exceptions`,
  `${ALL}|click:[data-results]|click:#t-changes`, "results/joinery", "results/joinery|click:#t-rows", "results/cycles",
  `hard|click:[data-h=page][data-v="1"]|select:#smudge=values.net_pay`, `hard|select:#chg=values.total|fill:#to=12x|press:Tab`, `hard|select:#chg=values.total|fill:#to=999.99`,
  `hard|click:[data-h=page][data-v="2"]|click:[data-act=saved]`, `hard|click:[data-h=page][data-v="3"]`, `hard|click:[data-h=page][data-v="3"]|click:[data-act=saved]`, ...LIVE_REST];
/* the table-row questions, over the data design/tools/rowcase.py makes (ROWS=<folder>) */
const ROW = "review/cycles/3%3Aask.0", STEP = "review/cycles/1%3Aask.0", TWICE = "review/joinery/2%3Aask.0";
/* two rows missed with one misread, and a form whose only loan row one reader missed */
const TWO = "review/bakery/3%3Aask.0", BOTH = "|click:[data-act=accept]|go:review/bakery/3%3Aask.1|click:[data-act=accept]|go:review/bakery/3%3Aask.0.quantity";
const FORM = "review/joinery/0%3Avalues.monthly_loan_payments";
const EMPTY = "|click:[data-act=edit]|fill:#r0=|fill:#r1=|fill:#r2=|fill:#r3=|click:.ty .go";
const EDIT = "|click:[data-act=edit]", GONE = "|click:[data-act=none]", ADD = "|click:[data-act=accept]", RESULTS = "|go:results/cycles|click:#t-rows";
const ROW_KEY = [ROW, STEP, TWICE, `${ROW}${EDIT}`, `${ROW}${GONE}`, `results/cycles|click:#t-rows`, TWO, `${TWO}${BOTH}`, FORM];
const ROW_REST = [`${ROW}${EDIT}|fill:#r3=4o.00|click:.ty .go`, `${ROW}${WHOLE}`, `${STEP}${GONE}`, `${TWICE}${ADD}`, `${ROW}${ADD}${RESULTS}`, `${ROW}${GONE}${RESULTS}`,
  `${ROW}${GONE}|go:results/cycles|click:#t-exceptions`, "results/cycles",
  `${ROW}${EMPTY}`, `${TWO}${BOTH}|go:results/bakery|click:#t-rows`, `${TWO}${BOTH}|go:results/bakery|click:#t-exceptions`, "results/joinery|click:#t-rows", "files"];
/* set aside and hidden words, over design/tools/rowcase.py <folder> pieces (ROWS=<folder> PIECES=1) */
const MANY = "review/joinery/4%3Atype", UNREAD = "review/joinery/3%3Atype", HID = "review/bakery/1%3Arows.6.amount", BOTHP = "review/bakery/3%3Arows.0.unit_price";
const ASIDE = `|click:.acts [data-type=""]`;
const PIECE_KEY = ["review/bakery/0%3Avalues.owner_yearly_pay", "results/bakery", MANY, UNREAD, HID, `${HID}${WHOLE}`, BOTHP, `${MANY}${ASIDE}|go:${MANY}`];
const PIECE_REST = [`${MANY}${ASIDE}`, `${UNREAD}${ASIDE}|go:results/joinery|click:#t-exceptions`, `${HID}${ZOOM}`, `${HID}${TEXT}`, "results/joinery", "files"];
const SET = process.env.PIECES ? [PIECE_KEY, PIECE_REST] : process.env.ROWS ? [ROW_KEY, ROW_REST] : null;
export const KEY = SET?.[0] ?? OWN_KEY, REST = SET?.[1] ?? OWN_REST;
export const APP = !process.env.APP ? null : { key: KEY, rest: REST, quick: SET ? SET[0] : ["files", REVIEW, `${REVIEW}|click:[data-act=edit]`, TYPE, "results/bakery", `${SPOT}|fill:#v=1 May 2020|click:.ty .go`] };

/* every value of the file answered, as a person at speed would */
async function answer(page) {
  for (let step = 0; step < 40; step++) {
    const one = await page.$('.acts [data-act="accept"], .acts [data-act="none"], .mis [data-act="ours"], [data-type="invoice"]');
    if (!one) return;
    await page.waitForTimeout(370); // a second press inside this time counts as a double press
    await one.click();
  }
}

export async function visit(page, state, theme) {
  const [address, ...steps] = state.split("|"), [hash, live] = address.split("@");
  await standIn(page, live);
  await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
  await page.goto(HOME);
  await page.evaluate(() => localStorage.clear());
  await page.goto("about:blank");
  await page.goto(address.startsWith("/") ? HOME + address.slice(1) : `${HOME}#${hash}`); // "/404.html": a page of its own
  await page.waitForSelector("main");
  const wanted = hash.split("/")[2];
  if (wanted && !(await page.$(`[data-go="${decodeURIComponent(wanted)}"][aria-current]`))) throw new Error(`no such value to check: ${hash}`);
  for (const step of steps) {
    const at = step.indexOf(":"), [verb, rest] = at < 0 ? [step, ""] : [step.slice(0, at), step.slice(at + 1)];
    if (verb === "answer") await answer(page);
    if (verb === "click") { await page.waitForTimeout(370); await page.click(rest); }
    if (verb === "press") await page.keyboard.press(rest);
    if (verb === "go") await page.evaluate((to) => { location.hash = to; }, rest); // the menu that leads there is folded on a phone
    if (verb === "select") { const eq = rest.indexOf("="); await page.selectOption(rest.slice(0, eq), rest.slice(eq + 1)); }
    if (verb === "fill") { const eq = rest.indexOf("="); await page.fill(rest.slice(0, eq), rest.slice(eq + 1)); }
  }
  await page.evaluate(() => Promise.all([document.fonts.ready, ...[...document.images].map((i) => i.decode().catch(() => {}))]));
  await page.evaluate(() => { document.querySelector(".toast")?.remove(); scrollTo(0, 0); });
  await page.waitForTimeout(150);
}
