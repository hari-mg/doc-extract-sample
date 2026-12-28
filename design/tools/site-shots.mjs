// node design/tools/site-shots.mjs [name ...] -> docs/shots/: the pictures the portfolio site shows, light and dark, and
// shots.json with their words. The screens come from web/ (serve.mjs, no server, no model). The two command-line
// pictures are what the product's own code prints or sends, asked here with nothing that leaves this computer.
// It stops if a line of words, a button or a picture is cut by a picture's edge, or if a screen scrolls sideways.
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import { serve } from "./serve.mjs";
import { visit } from "./app-states.mjs";

const ROOT = fileURLToPath(new URL("../../", import.meta.url));
const OUT = `${ROOT}docs/shots/`;

/* name is the feature's id (or hero, home). Cut: "view" the window as opened; "upto" from the top to the foot of a
   part; "part" one part with some ground round it. */
const SCREENS = [
  { name: "hero", use: "hero", state: "files", upto: ".guide, .steps3, .lead", alt: "The first screen: a date from the accuracy test that the two readers took differently, 5 August and 8 May, one in each colour, with three steps for trying it below." },
  { name: "home", use: "home", state: "review/bakery", alt: "A value in doubt: the owner's yearly pay on the form and on the payslip, printed one over the other so that the digits that differ stand apart." },
  { name: "two-readings", state: "files", part: ".hero", alt: "One date read twice from the same words: the first reader says 5 August, the second says 8 May, each in its own colour, black where they agree." },
  { name: "reasons", state: "review/bakery/2%3Avalues.net_pay", alt: "The review screen for net pay: a strip of the payslip with the value marked, the reading, one line saying why it is in doubt, and the queue." },
  { name: "checks", state: "how", part: "#checks", alt: "The table of six checks, a second reading and five done by code: what each one does, whether it can make a value sure, and which documents it is used on." },
  { name: "blank", state: "review/bakery/1%3Arows.6.amount", alt: "A smudged amount on a bank statement left blank, with the strip of the page that shows the smudge and the choices a person has." },
  { name: "across-file", state: "review/bakery", part: "main.rv > section", alt: "The application form says 38,400 a year and the payslip works out to 34,200: both strips of the pages, side by side, with the reason." },
  { name: "spot-check", state: "review/bakery/1%3Arows.3.date", alt: "A spot check: a strip of the page and an empty box to type what it says, with both readings kept back until then." },
  { name: "unknown-document", state: "review/joinery/4%3Atype", alt: "A page that is not clearly one of the four kinds of document, shown to a person who can name its kind or set it aside." },
  { name: "hidden-words", state: "review/cycles/3%3Avalues.supplier", alt: "An invoice with hidden words: a line above the value says so, and that no value was confirmed from them." },
  { name: "answer", state: "review/bakery/2%3Avalues.net_pay", part: "main.rv .why, main.rv .acts, main.rv .tools", pad: 8, alt: "One line saying why a value is in doubt, and the buttons that settle it, each with its shortcut key: accept it, correct it, not on the page, or cannot read it." },
  { name: "change-history", state: "review/bakery/2%3Avalues.net_pay|click:[data-act=accept]|click:[data-act=undo]|go:results/bakery|click:#t-changes", upto: "#panel, #panel ~ p.note", alt: "The list of changes on a loan file: each answer and each undo, with the value, what it became, who did it and when." },
  { name: "whole-document", state: "review/bakery/2%3Avalues.net_pay|click:[data-act=full]|click:[data-act=zoom]", alt: "The payslip zoomed in on the value in question, which is marked, with a switch between the picture of the page and its words as text." },
  { name: "results-download", state: "results/bakery", upto: "#panel h2:first-child + .scroll", alt: "The results of a loan file as a spreadsheet, with tabs for rows, exceptions and changes, and buttons to download Excel, CSV or JSON." },
  { name: "own-types", state: "how", part: "#yours", alt: "The short settings file that describes a payslip, its columns and its sum, beside the values it gives for one payslip." },
  { name: "try-a-hard-page", state: "hard|click:[data-act=saved]", alt: "A made-up invoice with a smudged total and a blur, beside the saved reading of it that leaves the total blank and says why." },
  { name: "accuracy-report", state: "report", upto: ".rep section:nth-of-type(2)", alt: "The accuracy report inside the demo: how many values came out right on documents held back for the test, and how many went to a person." },
  { name: "privacy", state: "how", part: "#run > div:nth-child(2)", alt: "The part of How it works headed What is kept: the demo takes no files, and answers stay in the visitor's own browser." },
  { name: "live-reading", state: "hard@ready", alt: "Try a hard page with live reading on: ways to spoil a made-up invoice, a button that reads it, and three live readings left today." },
  { name: "swap-model", state: "how", part: "#run > div:nth-child(3)", alt: "The part of How it works headed On your own systems: a command-line tool, and a choice of the two AI models that read." },
  { name: "phone-and-laptop", file: "phone", phone: true, state: "review/bakery", alt: "The review screen on a phone: the two strips of the pages, the value in two colours and the buttons to answer it." },
];

/* what the command-line tool prints before it sends anything, answered no */
function ownFiles() {
  const env = { CHAT_PROVIDER: "openai-compatible", CHAT_MODEL: "gemma4:31b", SECOND_CHAT_PROVIDER: "openai-compatible",
    SECOND_CHAT_MODEL: "qwen3.8-27b-64k", OPENAI_BASE_URL: "http://localhost:11434/v1" };
  const run = spawnSync(`${ROOT}.venv/bin/python`, ["-B", "-m", "doc_extract", "read", "examples/files/bakery/invoice-october.pdf",
    "examples/files/bakery/payslip-october.jpg", "--out", "results"], { cwd: ROOT, input: "n\n", encoding: "utf8", env: { PATH: process.env.PATH, ...env } });
  const said = run.stdout + run.stderr;
  if (run.status !== 2 || !said.includes("Nothing was sent.")) throw new Error(`own files: ${run.status} ${said}`);
  return [...Object.entries(env).map(([name, value]) => `$ export ${name}=${value}`),
    "$ python -m doc_extract read invoice-october.pdf payslip-october.jpg --out results",
    said.replace("Send them? [y/N] ", "Send them? [y/N] n\n").trimEnd()].join("\n");
}

/* the message the webhook outlet would post, caught before it is sent anywhere */
const HOOK = `
import base64, json, sys
sys.path[:0] = [".", "examples"]
import build
from doc_extract import export, webhook
file = build.files()[0]
loan = build.composed(file, build.recorded(file), build.prepare(file))[0]
results = export.json(loan, build.types(), "2026-12-25T16:35:46Z")
secret = "whsec_" + base64.b64encode(b"made up for this picture only, not a key").decode()
def send(url, headers, body, timeout):
    data = json.loads(body)
    print(json.dumps({"url": url, "headers": headers, "body": data}))
    return 200
webhook.hand_over(results, {"WEBHOOK_URL": "https://receiver.example/hook", "WEBHOOK_SECRET": secret}, send=send, clock=lambda: 1798216546)
`;
function webhook() {
  const run = spawnSync(`${ROOT}.venv/bin/python`, ["-B", "-c", HOOK], { cwd: ROOT, encoding: "utf8" });
  if (run.status !== 0) throw new Error(`webhook: ${run.stderr}`);
  const { headers, body } = JSON.parse(run.stdout);
  const value = body.data.documents[0].values;
  const line = (column) => `          "${column}": ${JSON.stringify(value[column])}`;
  return ["POST /hook  (receiver.example)", ...Object.entries(headers).map(([name, said]) => `${name}: ${said}`), "",
    "{", `  "type": "${body.type}",`, `  "timestamp": "${body.timestamp}",`, `  "data": {`, `    "file": "${body.data.file}",`, `    "documents": [`,
    "      {", `        "document": "${body.data.documents[0].document}",`, `        "values": {`,
    `${line("business_name")},`, `${line("amount_asked")},`, line("owner_yearly_pay"), "          ..."].join("\n");
}

/* where the day's counts are kept, in the words of the server's own header */
const countStore = () => {
  const head = readFileSync(`${ROOT}doc_extract/serve.py`, "utf8").split('"""')[1];
  const lines = head.match(/^  LIVE_DB[ \t].*\n(?: {20,}.*\n)*  LIVE_DATABASE_URL.*\n(?: {20,}.*\n)*/m);
  if (!lines) throw new Error("count-store: serve.py no longer names both settings together");
  const said = lines[0].trim().split(/\n  (?=\S)/).map((block) => {
    const [name, ...words] = block.split(/\s+/), out = [""];
    for (const word of words) out.at(-1) && (out.at(-1) + word).length > 70 ? out.push(`${word} `) : (out[out.length - 1] += `${word} `);
    return [name, ...out.map((line) => `    ${line.trimEnd()}`)].join("\n");
  });
  return `Settings of the live reading server (doc_extract/serve.py)\n\n${said.join("\n\n")}`;
};

const TEXTS = [
  { name: "count-store", make: countStore, alt: "The server's settings for where the day's counts are kept: a file on one machine, a PostgreSQL database shared by several, or Firestore on Google Cloud." },
  { name: "own-files", make: ownFiles, alt: "The command-line tool before it reads anything: it names the two models and where the files would go, asks, and on no sends nothing." },
  { name: "webhook", make: webhook, alt: "The signed message that carries a loan file's results to another system: its headers, then the values with their state and reason." },
];

const COLOURS = { light: ["#FFFFFF", "#0B2320", "#E3F5F8"], dark: ["#0A1514", "#F1FBFA", "#12302F"] };
const terminal = (text, theme) => {
  const [ground, ink, tint] = COLOURS[theme];
  return `<!doctype html><meta charset="utf-8"><style>body{margin:0;padding:28px;background:${ground};color:${ink};width:944px}
pre{margin:0;padding:24px;border-radius:10px;background:${tint};font:15px/1.6 ui-monospace,Menlo,monospace;white-space:pre-wrap;overflow-wrap:anywhere}</style>
<pre>${text.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</pre>`;
};

/* in the page: what the picture's edges cut, and whether the screen scrolls sideways */
const cut = ({ x, y, width, height }) => {
  const out = [], inside = (r) => r.left >= x - 1 && r.right <= x + width + 1 && r.top >= y - 1 && r.bottom <= y + height + 1;
  const meets = (r) => r.width > 2 && r.height > 2 && r.right > x + 1 && r.left < x + width - 1 && r.bottom > y + 1 && r.top < y + height - 1;
  const seen = (e) => e.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && !e.closest(".sr");
  const moved = (r) => ({ left: r.left + scrollX, right: r.right + scrollX, top: r.top + scrollY, bottom: r.bottom + scrollY, width: r.width, height: r.height });
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walk.nextNode(); node; node = walk.nextNode()) {
    if (!node.textContent.trim() || !seen(node.parentElement) || node.parentElement.closest(".full")) continue;
    const range = document.createRange(); range.selectNodeContents(node);
    for (const box of range.getClientRects()) { const r = moved(box); if (meets(r) && !inside(r)) out.push(`words cut: ${node.textContent.trim().slice(0, 50)}`); }
  }
  for (const e of document.querySelectorAll("button, input, select, img, pre, .strip, .flow")) {
    if (!seen(e) || e.closest(".full")) continue; // a page seen closer is meant to run past its frame
    const r = moved(e.getBoundingClientRect());
    if (meets(r) && !inside(r)) out.push(`${e.tagName.toLowerCase()}.${e.className} cut`);
  }
  if (document.documentElement.scrollWidth > innerWidth) out.push("the page scrolls sideways");
  if ([...document.images].some((i) => i.checkVisibility() && (!i.complete || !i.naturalWidth))) out.push("a picture did not load");
  return [...new Set(out)];
};

/* the rectangle of a picture, in page pixels; FOOT is the ground under a part, less than the gap to the next one */
const FOOT = 12;
async function frame(page, shot) {
  const { width, height } = page.viewportSize();
  if (!shot.part && !shot.upto) return { x: 0, y: 0, width, height };
  const box = await page.evaluate((selector) => {
    const all = [...document.querySelectorAll(selector)].filter((e) => e.checkVisibility()).map((e) => e.getBoundingClientRect());
    return all.length ? { left: Math.min(...all.map((r) => r.left)), right: Math.max(...all.map((r) => r.right)), top: Math.min(...all.map((r) => r.top)) + scrollY, bottom: Math.max(...all.map((r) => r.bottom)) + scrollY, head: document.querySelector("header").getBoundingClientRect().bottom + scrollY } : null;
  }, shot.part ?? shot.upto);
  if (!box) throw new Error(`${shot.name}: nothing matches ${shot.part ?? shot.upto}`);
  if (shot.upto) return { x: 0, y: 0, width, height: Math.ceil(box.bottom + FOOT) };
  const pad = shot.pad ?? 24, x = Math.max(0, Math.floor(box.left - pad)), y = Math.ceil(Math.max(box.head, box.top - pad)); // never into the header
  return { x, y, width: Math.min(width, Math.ceil(box.right + pad)) - x, height: Math.ceil(box.bottom + FOOT) - y };
}

const only = process.argv.slice(2), faults = [], wanted = (shot) => !only.length || only.includes(shot.name);
if (!only.length) await rm(OUT, { recursive: true, force: true });
await mkdir(OUT, { recursive: true });
const browser = await chromium.launch({ channel: "chrome" });
for (const theme of ["light", "dark"]) {
  const suffix = theme === "dark" ? "-dark" : "";
  for (const shot of SCREENS.filter(wanted)) {
    const context = await browser.newContext({ viewport: shot.phone ? { width: 390, height: 844 } : { width: 1280, height: 800 },
      deviceScaleFactor: 2, hasTouch: !!shot.phone, isMobile: !!shot.phone, colorScheme: theme, reducedMotion: "reduce", locale: "en-GB", timezoneId: "Asia/Singapore" });
    await serve(context);
    const page = await context.newPage(), errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.clock.setSystemTime(new Date("2026-12-27T02:00:00Z"));
    await visit(page, shot.state, theme);
    await page.mouse.move(0, 0);
    await page.evaluate(() => document.activeElement?.blur());
    const clip = await frame(page, shot);
    faults.push(...[...(await page.evaluate(cut, clip)), ...errors].map((fault) => `${shot.name}${suffix}: ${fault}`));
    // the whole page only when a part runs past the window: a full-page picture puts a zoomed page back to its top
    await page.screenshot({ path: `${OUT}${shot.file ?? shot.name}${suffix}.png`, clip, fullPage: clip.y + clip.height > page.viewportSize().height });
    await context.close();
  }
  for (const shot of TEXTS.filter(wanted)) {
    const context = await browser.newContext({ viewport: { width: 1000, height: 300 }, deviceScaleFactor: 2 });
    const page = await context.newPage();
    await page.setContent(terminal(shot.make(), theme));
    await page.screenshot({ path: `${OUT}${shot.name}${suffix}.png`, fullPage: true });
    await context.close();
  }
}
await browser.close();

const listed = [...SCREENS, ...TEXTS].map((s) => ({ file: `docs/shots/${s.file ?? s.name}.png`, ...(s.use ? { use: s.use } : { feature: s.name }),
  alt: s.alt, dark: `docs/shots/${s.file ?? s.name}-dark.png` }));
await writeFile(`${OUT}shots.json`, `${JSON.stringify({ _note: "Sample project, made-up data. Written by design/tools/site-shots.mjs.", shots: listed }, null, 1)}\n`);
console.log(faults.length ? faults.join("\n") : "no line, button or picture cut; nothing scrolls sideways");
process.exit(faults.length ? 1 : 0);
