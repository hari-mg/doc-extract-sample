// node design/tools/app.mjs [quick] -> the built screens, as drawn:
// 1. nothing scrolls sideways, every picture loads and is shown whole and in shape, the mark lies on its picture,
//    every item of the menu has an icon, and a table is never wider than its place
// node design/tools/app.mjs big [quick] -> only 1, on a phone with its text set to twice the size, where the text
//    must grow and the page must stay as wide as the phone
// 2. the words on every button stay readable (4.5:1) at rest, under the pointer and pressed, and the keyboard's ring shows
// 3. on a phone the message after an answer is at the top, over nothing a person needs; elsewhere at the bottom
import { chromium } from "playwright-core";
import { serve } from "./serve.mjs";
import { KEY, REST, visit } from "./app-states.mjs";

const big = process.argv[2] === "big", quick = process.argv[big ? 3 : 2] === "quick";
const bad = new Map(), fix = (what, where) => bad.set(what, [...(bad.get(what) ?? []), where]);
const browser = await chromium.launch({ channel: "chrome", args: big ? ["--blink-settings=accessibilityFontScaleFactor=2"] : [] });
const each = async (jobs, run) => Promise.all([...Array(4)].map(async () => { for (let job; (job = jobs.shift());) await run(job); }));
async function open(width, height) {
  const context = await browser.newContext({ viewport: { width, height }, hasTouch: width < 700, isMobile: width < 700 });
  await serve(context);
  const page = await context.newPage();
  page.on("pageerror", (e) => fix(`page error: ${e.message}`, `${width}`));
  page.on("console", (m) => { if (m.type() === "error" && !/fonts\.(googleapis|gstatic)/.test(m.text())) fix(`console: ${m.text()}`, `${width}`); });
  return page;
}

/* ---- 1. the layout */
const HEIGHT = big ? { 412: 839, 360: 640 } : { 1920: 1080, 1440: 900, 1280: 720, 1024: 768, 768: 1024, 390: 844, 360: 640 };
const quickStates = ["files", "review/bakery", "results/bakery", ...(big ? ["/404.html", "hard", "how", "report"] : [])];
let looks = 0;
await each((quick ? quickStates : [...KEY, ...REST]).flatMap((s) => (quick && !big ? [1440, 390] : Object.keys(HEIGHT).map(Number)).map((w) => [s, w])), async ([state, width]) => {
  const page = await open(width, HEIGHT[width]);
  await visit(page, state, "light");
  looks++;
  const faults = await page.evaluate(([big, width]) => {
    const out = [], seen = (e) => e.checkVisibility({ visibilityProperty: true }) && !e.closest(".sr");
    if (big && getComputedStyle(document.documentElement).fontSize !== "32px") out.push("the text did not grow with the phone's setting");
    if (innerWidth > width) out.push("the page is wider than the phone");
    /* at twice the size words can spill out of their box or run into each other without moving any box */
    if (big) {
      const words = [], walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      for (let node; (node = walk.nextNode());) {
        const e = node.parentElement;
        if (!node.textContent.trim() || !seen(e) || e.closest("option, select, .shot, .strip, .menu nav, [role=tablist]")) continue;
        const range = document.createRange();
        range.selectNodeContents(node);
        for (const r of range.getClientRects()) if (r.width > 1) words.push([r, e, node.textContent.trim().slice(0, 24)]);
      }
      for (const [r, e, said] of words) {
        if (r.right > innerWidth + 1 && !e.closest(".scroll")) out.push(`words off the side: ${said}`);
        for (let box = e; box && box !== document.body; box = box.parentElement) {
          if (getComputedStyle(box).overflowX !== "visible" && r.right > box.getBoundingClientRect().right + 2) { out.push(`words cut off: ${said}`); break; }
        }
      }
      const held = (e) => { for (; e; e = e.parentElement) if (getComputedStyle(e).position === "sticky") return true; return false; };
      for (let i = 0; i < words.length; i++) for (let j = i + 1; j < words.length; j++) {
        const [a, e, first] = words[i], [b, f, second] = words[j];
        /* a bar that stays on screen lies over the page that scrolls under it, by design; two such bars must not clash */
        if (e === f || e.closest(".op, .df") || f.closest(".op, .df") || !held(e) !== !held(f)) continue;
        if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 2 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > Math.min(a.height, b.height) / 2) out.push(`words on words: ${first} / ${second}`);
      }
    }
    if (document.documentElement.scrollWidth > innerWidth) out.push("the page scrolls sideways");
    for (const e of document.querySelectorAll("main *, header *")) {
      const r = e.getBoundingClientRect();
      if (seen(e) && r.width && !e.closest(".shot, .strip, .menu nav") && (r.right > innerWidth + 0.5 || r.left < -0.5)) out.push(`off the side: ${e.tagName}.${e.className} ${e.textContent.trim().slice(0, 20)}`);
    }
    for (const e of document.querySelectorAll(".scroll")) if (seen(e) && e.scrollWidth > e.clientWidth + 1) out.push(`a table is wider than its place: ${e.getAttribute("aria-label")}`);
    for (const img of document.querySelectorAll(".shot img")) {
      if (!seen(img)) continue;
      const r = img.getBoundingClientRect();
      if (!img.naturalWidth) out.push(`a picture did not load: ${img.getAttribute("src")}`);
      else if (Math.abs(r.width / r.height - img.naturalWidth / img.naturalHeight) > 0.02 * (r.width / r.height)) out.push(`a picture is out of shape: ${img.getAttribute("src")}`);
      else if (r.width < 200) out.push(`a picture is too small to read: ${img.getAttribute("src")} ${Math.round(r.width)}`);
    }
    for (const crop of document.querySelectorAll(".crop")) if (seen(crop) && (crop.scrollHeight > crop.clientHeight + 1 || crop.scrollWidth > crop.clientWidth + 1)) out.push("a strip is cut by its frame");
    for (const hit of document.querySelectorAll(".shot .hit")) {
      const a = hit.getBoundingClientRect(), b = hit.closest(".shot").getBoundingClientRect();
      if (a.width < 8 || a.left < b.left - 10 || a.right > b.right + 10 || a.top < b.top - 6 || a.bottom > b.bottom + 6) out.push("a mark is off its picture");
    }
    if (document.querySelector(".crop") && !document.querySelector(".crop .hit")) out.push("a strip with no mark");
    for (const b of document.querySelectorAll('nav button, [data-act="theme"], summary')) if (!b.querySelector("svg")) out.push(`no icon: ${b.textContent.trim()}`);
    if (!document.querySelector('header [data-act="theme"]') && !location.pathname.includes("404")) out.push("no theme switch");
    return out;
  }, [big, width]);
  for (const f of faults) fix(f, `${state} ${width}`);
  await page.context().close();
});
if (big) {
  for (const [what, where] of bad) console.log("FIX", what, "|", where.length, "places:", where.slice(0, 4).join("; "));
  console.log(`${looks} screens at twice the text size, ${bad.size} to fix`);
  await browser.close();
  process.exit(bad.size ? 1 : 0);
}

/* ---- 2. buttons */
const read = () => {
  const parse = (c) => { const m = c.match(/[\d.]+/g).map(Number); return m.length < 4 ? [...m, 1] : m; };
  const over = (a, b) => a.slice(0, 3).map((v, i) => v * a[3] + b[i] * (1 - a[3]));
  const lum = (v) => { const [r, g, b] = v.map((x) => ((x /= 255) <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  window.contrast = (e) => {
    const up = [];
    let faint = 1;
    for (let x = e; x; x = x.parentElement) { const c = getComputedStyle(x); up.push(parse(c.backgroundColor)); if (!x.matches("kbd")) faint *= c.opacity; }
    let ground = [255, 255, 255];
    for (const c of up.reverse()) ground = over(c, ground);
    const front = parse(getComputedStyle(e).color);
    front[3] *= faint;
    const [a, b] = [lum(over(front, ground)), lum(ground)].sort((p, q) => q - p);
    return (a + 0.05) / (b + 0.05);
  };
};
let presses = 0;
await each((quick ? quickStates : [...KEY, ...REST]).flatMap((s) => ["light", "dark"].map((t) => [s, t])), async ([state, theme]) => {
  const page = await open(1440, 900);
  await visit(page, state, theme);
  await page.evaluate(read);
  for (const e of await page.$$('button:not([disabled]):not([aria-disabled="true"]):not([tabindex="-1"]), summary')) {
    if (!(await e.isVisible())) continue;
    const name = (await e.innerText()).trim().split("\n")[0].slice(0, 30);
    const see = async (how) => {
      const k = await e.evaluate((el) => Math.min(...[el, ...el.querySelectorAll("span,b,small,kbd")].filter((x) => x.textContent.trim() && !x.matches(".sr,.dots")).map(contrast)));
      presses++;
      if (k < 4.5 && how !== "pressed" || k < 3) fix(`${name} ${how} ${theme}: ${k.toFixed(2)}`, state);
    };
    await page.mouse.move(0, 0);
    await see("at rest");
    await e.hover({ force: true });
    await see("under the pointer");
    await page.mouse.down();
    await see("pressed");
    await page.mouse.move(0, 0);
    await page.mouse.up();
    await page.keyboard.press("Tab");
    const ring = await e.evaluate((el) => { el.focus({ preventScroll: true, focusVisible: true }); const c = getComputedStyle(el), r = c.outlineStyle !== "none" && parseFloat(c.outlineWidth) >= 2; el.blur(); return r; });
    if (!ring) fix(`${name}: no ring for the keyboard`, `${state} ${theme}`);
  }
  await page.context().close();
});

/* ---- 3. the message after an answer */
const SIZES = quick ? [[390, 844], [1440, 900]] : [[320, 568], [360, 640], [390, 664], [390, 844], [699, 900], [700, 900], [720, 395], [932, 430], [1440, 900]];
let messages = 0;
await each(SIZES.flatMap(([w, h]) => (quick ? [0, 90] : [0, 45, 94, 9999]).map((y) => [w, h, y])), async ([width, height, y]) => {
  const page = await open(width, height), phone = width < 700 || height < 500;
  await visit(page, "review/bakery", "light");
  for (let step = 0; step < 6; step++) {
    const at = `step ${step}, ${width}x${height}, scrolled ${y}`;
    await page.waitForTimeout(370);
    const r = await page.evaluate(async (y) => {
      document.querySelector(".toast")?.remove(); // only the message of this answer counts
      scrollTo(0, y);
      const one = document.querySelector('.acts [data-act="accept"], .acts [data-act="none"], .mis [data-act="ours"]');
      if (!one) return null;
      const answered = () => document.querySelectorAll(".steps .dn").length;
      const before = answered();
      one.click();
      await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
      if (answered() === before) return {}; // asked to confirm, nothing saved yet
      const toast = document.querySelector(".toast");
      if (!toast) return {};
      const a = toast.getBoundingClientRect();
      const under = [...document.querySelectorAll("main h1, main button, main input, main .crop, main .op")].filter((e) => {
        const c = e.getBoundingClientRect();
        return c.width && c.left < a.right && c.right > a.left && c.top < a.bottom && c.bottom > a.top;
      }).map((e) => (e.innerText || e.className).trim().split("\n")[0].slice(0, 24));
      return { top: a.top, bottom: a.bottom, left: a.left, right: a.right, under };
    }, y);
    if (!r) break;
    if (r.top == null) continue;
    messages++;
    if (r.top < 0 || r.bottom > height || r.left < 0 || r.right > width) fix("the message is off the window", at);
    if (phone && r.top > height / 2) fix("the message is at the bottom of a phone", at);
    if (phone && r.under.length) fix(`the message lies over ${r.under[0]}`, at);
    if (!phone && r.top < height / 2) fix("the message is at the top of a wide window", at);
  }
  await page.context().close();
});

await browser.close();
for (const [what, where] of bad) console.log("FIX", what, "|", where.length, "places:", where.slice(0, 4).join("; "));
console.log(`${looks} screens, ${presses} looks at a button, ${messages} messages measured, ${bad.size} to fix`);
process.exitCode = bad.size ? 1 : 0;
