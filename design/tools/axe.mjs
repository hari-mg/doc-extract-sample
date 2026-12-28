// node design/tools/axe.mjs [quick] -> axe, the accessibility checker, on every state of the built screens, light and
// dark, at a phone's and a desktop's width (WCAG 2.2 AA, SPEC section 12 J). It reads what a tool can read; the keyboard
// run and a pass with a screen reader are still a person's. Exit 1 when anything is found.
import { readFile } from "node:fs/promises";
import { chromium } from "playwright-core";
import { serve } from "./serve.mjs";
import { KEY, REST, visit } from "./app-states.mjs";

const AXE = await readFile("node_modules/axe-core/axe.min.js", "utf8");
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"];
const states = process.argv[2] === "quick" ? ["files", "review/bakery", "results/bakery", "hard", "how", "report"] : [...KEY, ...REST];
const jobs = states.flatMap((s) => [[1440, 900], [390, 844]].flatMap((w) => ["light", "dark"].map((t) => [s, w, t])));
const found = new Map(), failed = [];
const browser = await chromium.launch({ channel: "chrome" });
let looks = 0;
await Promise.all([...Array(4)].map(async () => {
  for (let job; (job = jobs.shift());) {
    const [state, [width, height], theme] = job, where = `${state} ${width} ${theme}`;
    const context = await browser.newContext({ viewport: { width, height }, colorScheme: theme, reducedMotion: "reduce", hasTouch: width < 700, isMobile: width < 700 });
    try {
      await serve(context);
      const page = await context.newPage();
      await visit(page, state, theme);
      await page.evaluate(AXE);
      const faults = await page.evaluate(async (tags) => (await window.axe.run(document, { runOnly: { type: "tag", values: tags } }))
        .violations.map((v) => ({ id: v.id, impact: v.impact, help: v.help, at: v.nodes.slice(0, 3).map((n) => n.target.join(" ")) })), TAGS);
      looks++;
      for (const f of faults) {
        const key = `${f.impact ?? "minor"}  ${f.id}: ${f.help}`, seen = found.get(key) ?? { where: [], at: new Set() };
        seen.where.push(where);
        for (const a of f.at) seen.at.add(a);
        found.set(key, seen);
      }
    } catch (error) {
      failed.push(`${where}: ${error.message.split("\n")[0]}`);
    }
    await context.close();
  }
}));
await browser.close();
for (const [key, { where, at }] of found) console.log(`${key}\n    ${where.length} looks, in: ${[...new Set(where.map((w) => w.split(" ")[0]))].join("; ")}\n    at: ${[...at].slice(0, 8).join(" | ")}`);
for (const f of failed) console.log(`NOT LOOKED AT ${f}`);
console.log(`${looks} looks, ${found.size} kinds of fault, ${failed.length} not looked at`);
process.exit(found.size || failed.length ? 1 : 0);
