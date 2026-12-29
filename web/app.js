/* The screens: Files, Review and Results (SPEC section 9), drawn as the approved mock-ups (design/looks).
   Everything shown comes from data/files.json, which the code builds from recorded readings (examples/build.py).
   A visitor's answers stay in their own browser. */
import { excel, csv, json, plain, same } from "./export.js";
import { recheck } from "./rows.js";
import * as live from "./live.js";

const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const phone = () => innerWidth < 700;

const ICON = {
  files: "M3 6h7l2 3h9v10H3z", review: "M4 5h16v14H4zM8 12l3 3 5-6", results: "M4 5h16v14H4zM4 10h16M10 5v14",
  hard: "M6 3h9l4 4v14H6zM9 12c2-3 4 3 6 0", report: "M5 20V10M12 20V4M19 20v-7", how: "M12 3a9 9 0 100 18 9 9 0 000-18zM12 11v5M12 8v.1",
  menu: "M4 7h16M4 12h16M4 17h16", accept: "M5 12l5 5 9-11", edit: "M4 20l4-1L19 8l-3-3L5 16z", none: "M6 6l12 12M18 6L6 18",
  cant: "M3 12s3-6 9-6 9 6 9 6-3 6-9 6-9-6-9-6zM4 4l16 16", full: "M6 3h9l4 4v14H6zM9 11h7M9 15h7", undo: "M9 4L4 9l5 5M4 9h10a5 5 0 010 10",
  light: "M12 8a4 4 0 100 8 4 4 0 000-8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M6.3 17.7l-1.4 1.4M19.1 4.9l-1.4 1.4",
  dark: "M12 3a9 9 0 109 9 7 7 0 01-9-9z", system: "M3 5h18v11H3zM8 20h8M12 16v4",
};
const icon = (name) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON[name]}"/></svg>`;
const NAV = [["files", "Files"], ["review", "Review"], ["results", "Results"], ["hard", "Try a hard page"], ["report", "Accuracy report"], ["how", "How it works"]];
const OPT = /Mac/.test(navigator.platform) ? "Option " : "Alt ";

let DATA;
const S = { view: "files", f: 0, cur: null, full: false, words: false, zoom: false, edit: false, typed: null, draft: null, unread: "", peek: false, wrong: "", tab: "values",
  res: 0, msg: "", keys: true, guide: true, theme: "system", at: 0 };
let R = {}; // by file id: {done: {item id: answer}, log: [], hist: []}

/* ---------- kept in this browser ---------- */

const KEY = "doc-extract";
const version = () => DATA.files.map((f) => f.read_at).join();
function save() {
  try { localStorage.setItem(KEY, JSON.stringify({ version: version(), R, keys: S.keys, guide: S.guide, theme: S.theme })); } catch { /* a private window */ }
}
function load() {
  try {
    const kept = JSON.parse(localStorage.getItem(KEY)) || {};
    Object.assign(S, { keys: kept.keys ?? true, guide: kept.guide ?? true, theme: kept.theme ?? "system" });
    if (kept.version === version()) R = kept.R || {}; // answers about older readings would sit on the wrong values
  } catch { /* nothing kept */ }
  for (const file of DATA.files) R[file.id] ??= { done: {}, log: [], hist: [] };
  for (const kept of Object.values(R)) kept.first ??= {};
}

/* ---------- a file as it stands now ---------- */

const file = (f = S.f) => DATA.files[f];
const rec = (f = S.f) => R[file(f).id];
const idOf = (e) => `${e.doc}:${e.key ? e.key.join(".") : "type"}`;

/* the queue: what was asked at first, and, once a person has named a document, what reading it brings */
function items(f = S.f) {
  const out = [];
  for (const e of file(f).queue) {
    out.push({ ...e, id: idOf(e) });
    const named = e.kind === "type" && rec(f).done[idOf(e)]?.named;
    if (named) out.push(...e.as[named].queue.map((x) => ({ ...x, id: idOf(x), named })));
  }
  return afterRows(f, out);
}
/* once every row question of a document is answered, the figures the answer leaves in doubt join its queue, ahead of
   the spot checks, and the others stop waiting */
function afterRows(f, queue) {
  for (const e of queue.filter((x) => x.follow)) {
    const got = after(f, e.doc);
    if (got.open) continue;
    /* a copy that was taken out takes its own questions with it */
    queue = queue.filter((q) => !(q.doc === e.doc && q.key?.[0] === "rows" && !got.table.some((row) => row.from === q.key[1])));
    for (const q of queue) if (q.doc === e.doc && q.why) q.why = q.why.replace(DATA.words.reasons.row_open, "").replace(/\s+/g, " ").trim();
    const entries = rowAsks(f, e.doc), type = named(f, e.doc).type, done = rec(f).done;
    const inTable = ([part, at]) => (part === "rows" ? got.table.some((row) => row.from === at)
      : part !== "ask" || got.table.some((row) => row.from == null && row.ask === at));
    /* asked about, a blank that waited, or already answered by the person: their answer is never dropped */
    const joins = (x) => got.asked.has(x.key.join(".")) || got.blank.has(x.key.join(".")) || done[idOf(x)];
    const more = e.follow.filter((x) => inTable(x.key) && joins(x) && !queue.some((q) => q.id === idOf(x)))
      .map((x) => {
        const about = got.whys[x.key.join(".")];
        const why = x.kind === "blank" ? [x.why, about].filter(Boolean).join(" ") : about ?? done[idOf(x)]?.why ?? "";
        const out = { ...x, id: idOf(x), why, named: e.named };
        if (x.key[0] !== "ask") return out;
        /* a figure of the row put in: the row as answered, on the row's own picture */
        const parent = entries[x.key[1]], value = got.table.find((row) => row.ask === x.key[1] && row.from == null).cells[x.key[2]];
        const shape = DATA.types[type].rows[x.key[2]], read = parent.values[x.key[2]], reads = shown(shape, value);
        if (x.kind === "blank") return { ...out, strips: parent.strips, narrow: parent.narrow, mark: parent.mark };
        const typed = value != null && (read == null || !sameValue(shape, value, read));
        /* one reading had the row, so only that one is named; a figure typed over it is the person's */
        const own = [typed ? "You typed" : parent.reading === "first" ? "First reading" : "Second reading", reads], said = shown(shape, read);
        return { ...out, a: said, b: said, own, accept: value, shows: reads, strips: parent.strips, narrow: parent.narrow, mark: parent.mark };
      });
    const spots = queue.findIndex((q) => q.kind === "random");
    queue.splice(spots < 0 ? queue.length : spots, 0, ...more);
  }
  return queue;
}
const item = () => items().find((q) => q.id === S.cur) ?? items()[0];
const left = (f = S.f) => items(f).filter((q) => !rec(f).done[q.id]);

function named(f, n) {
  const own = file(f).documents[n];
  const entry = own.type == null && file(f).queue.find((e) => (e.kind === "type" || e.kind === "aside") && e.doc === n);
  const answer = entry && rec(f).done[idOf(entry)];
  if (!answer) return own;
  const questions = own.questions.map((q) => ({ ...q, answer: { says: answer.how, by: "You", at: answer.at } }));
  const base = answer.named ? entry.as[answer.named].document : own;
  return { ...base, pages: own.pages, questions: [...questions, ...(base === own ? [] : base.questions)] };
}

/* ---------- a row of a table that the two readings do not agree on ---------- */

/* the row questions on one document, in the order of the document's own */
function rowAsks(f, n) {
  const mine = file(f).queue.filter((e) => e.doc === n), entry = mine.find((e) => e.kind === "type");
  const as = entry && rec(f).done[idOf(entry)]?.named;
  return (as ? entry.as[as].queue : mine).filter((e) => e.kind === "row").map((e) => ({ ...e, id: idOf(e) }));
}
/* what the answers so far make of the table, or nothing for a document with no such question */
function after(f, n) {
  const entries = rowAsks(f, n);
  if (!entries.length) return null;
  const document = named(f, n);
  return recheck(DATA.types[document.type], DATA.words, document, entries, entries.map((e) => rec(f).done[e.id]));
}
/* the document with its figures waiting, asked about or passed, as the row's answer leaves them */
function documentOf(f, n) {
  const document = named(f, n), got = after(f, n);
  if (!got || got.open) return document;
  const settled = (cell, key) => {
    const asked = got.asked.has(key);
    if (!asked && !cell.reasons.includes("row_open")) return cell;
    const reasons = cell.reasons.filter((code) => code !== "row_open");
    if (asked && !reasons.includes("sum")) reasons.push("sum");
    return { ...cell, reasons, state: reasons.length ? "Needs a check" : cell.first == null ? "Blank" : "Sure" };
  };
  const all = (cells, at) => Object.fromEntries(Object.entries(cells).map(([column, cell]) => [column, settled(cell, `${at}.${column}`)]));
  return { ...document, values: all(document.values, "values"), rows: document.rows.map((row, r) => all(row, `rows.${r}`)) };
}
const documents = (f = S.f) => file(f).documents.map((_, n) => documentOf(f, n));

/* a row in words, as the downloads write it */
const rowText = (type, row) => Object.entries(DATA.types[type].rows).map(([column, shape]) => shown(shape, row[column]) ?? "Blank").join(", ");
/* the cells of a row a person put in: what the reading that had it says, or what the person typed. A figure of it that
   is asked about waits for its own answer */
function addedRow(f, n, type, entry, answer, ask, got) {
  return Object.fromEntries(Object.entries(DATA.types[type].rows).map(([column, shape]) => {
    const read = entry.values[column], value = answer.row ? answer.row[column] : read;
    const changed = value != null && (read == null || !sameValue(shape, value, read));
    const key = `ask.${ask}.${column}`, own = rec(f).done[`${n}:${key}`], asked = got.asked.has(key) || got.blank.has(key);
    const by = (action, said, at) => ({ action, value: said, by: "You", at });
    const state = !own && got.blank.has(key) && !got.asked.has(key) ? "Blank" : "Needs a check";
    return [column, { state, reasons: [entry.twice ? "row_twice" : "row_missing", ...(got.codes[key] ?? [])],
      first: entry.reading === "first" || entry.twice ? read : null, second: entry.reading === "second" || entry.twice ? read : null,
      ...(own ? { answer: by(own.action, own.value, own.at) }
        : asked ? {} : { answer: by(value == null ? "none" : changed ? "correct" : "accept", value, answer.at) }) }];
  }));
}
/* a document with its table as answered. A row still in question and not in the table is not in it */
function tabled(f, n, document = documentOf(f, n)) {
  const got = after(f, n);
  if (!got) return document;
  const entries = rowAsks(f, n), there = got.table.filter((row) => row.from != null || !row.pending);
  const rows = there.map((row) => (row.from != null ? document.rows[row.from]
    : addedRow(f, n, document.type, entries[row.ask], rec(f).done[entries[row.ask].id], row.ask, got)));
  let i = -1;
  const questions = document.questions.map((question) => {
    if (!question.reasons[0].startsWith("row_")) return question;
    const entry = entries[++i], answer = rec(f).done[entry.id];
    const at = there.findIndex((row) => (entry.in_rows ? row.from === entry.at : row.ask === i && row.from == null));
    return { ...question, row: at < 0 ? null : at + 1,
      answer: answer ? { says: answer.how, value: answer.row ? rowText(document.type, answer.row) : null, by: "You", at: answer.at } : null };
  });
  return { ...document, rows, questions };
}

/* the file with the visitor's answers on it, as the downloads take it */
function answered(f) {
  const docs = structuredClone(documents(f));
  for (const q of items(f)) {
    const answer = rec(f).done[q.id];
    if (answer?.action && q.key && q.kind !== "row" && q.key[0] !== "ask") cellIn(docs[q.doc], q.key).answer = { action: answer.action, value: answer.value, by: "You", at: answer.at };
  }
  return { name: file(f).name, documents: docs.map((document, n) => tabled(f, n, document)) };
}

const cellIn = (document, key) => (key[0] === "values" ? document.values[key[1]] : document.rows[key[1]][key[2]]);
const shapeOf = (document, key) => DATA.types[document.type][key[0] === "values" ? "values" : "rows"][key.at(-1)]; // "ask": a row put in
const judged = (key) => key.at(-1) === "signed";
const cap = (key, value) => (judged(key) && /^(yes|no)$/.test(value) ? value[0].toUpperCase() + value.slice(1) : value);
const kindName = (document) => (document.type ? DATA.types[document.type].name : DATA.words.unknown);
const labelOf = (type, column) => DATA.types[type].labels?.[column] || (column[0].toUpperCase() + column.slice(1)).replaceAll("_", " ");

/* a value as a person writes it */
function shown(shape, value) {
  if (value == null) return null;
  if (shape === "date") {
    const found = /^(\d{4})-(\d\d)-(\d\d)$/.exec(value);
    return found ? `${+found[3]} ${MONTHS[found[2] - 1]} ${found[1]}` : value;
  }
  if (shape === "amount" && /^-?\d+(\.\d+)?$/.test(value)) {
    const cents = value.split(".")[1]?.length ?? 0;
    return Number(value).toLocaleString("en-US", { minimumFractionDigits: cents, maximumFractionDigits: cents });
  }
  return value === "yes" || value === "no" ? value[0].toUpperCase() + value.slice(1) : value;
}
const sameValue = (shape, one, two) => (shape === "text" ? same(shape, one.toLowerCase(), two.toLowerCase()) : same(shape, one, two));

/* ---------- the two inks ---------- */

function cells(a, b) {
  const n = Math.max(a.length, b.length), x = a.padStart(n), y = b.padStart(n);
  return [...x].map((c, i) => ({ a: c, b: y[i], same: c === y[i] }));
}
function op(a, b, size) {
  return `<div class="op${a === b ? " one" : ""}" aria-hidden="true" style="--fs:${size(cells(a, b).length)}">${cells(a, b).map((c) =>
    `<i class="${c.same ? "" : "df"}"><span class="x">${esc(c.a)}</span><span class="y">${esc(c.b)}</span>${c.same ? `<span class="z">${esc(c.a)}</span>` : ""}</i>`).join("")}</div>`;
}
const across = (w) => (n) => `min(${w / n}vw,${Math.round((1480 * w) / 100 / n)}px)`;
/* the big value's width, as a share of the window: sized to its own length (DESIGN.md) */
const bigSize = (a, cross) => across(innerWidth < 1000 ? (phone() ? 146 : 130) : Math.min(12 * a.length, 96, 768 / a.length) * (cross ? 0.96 : 1));
const where = () => (document.documentElement.dataset.theme === "dark" ? "White" : "Black");
const keyLine = (names) => `<p class="key">${names.map(([name, value], i) => `<span${i ? ' class="k2"' : ""}><i></i>${name}: <b class="vv">${esc(value)}</b></span>`).join("")}${
  names.length > 1 ? `<span>${where()} where they agree</span>` : ""}</p>`;

/* word by word: which words differ */
function words(a, b) {
  const x = a.split(" "), y = b.split(" "), n = x.length, m = y.length, L = Array.from({ length: n + 1 }, () => Array(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const A = [], B = [];
  let i = 0, j = 0, da = [], db = [];
  const flush = () => { if (da.length || db.length) { A.push([1, da.join(" ")]); B.push([1, db.join(" ")]); da = []; db = []; } };
  while (i < n || j < m) {
    if (i < n && j < m && x[i] === y[j]) { flush(); A.push([0, x[i++]]); B.push([0, y[j++]]); } else if (j >= m || (i < n && L[i + 1][j] >= L[i][j + 1])) da.push(x[i++]); else db.push(y[j++]);
  }
  flush();
  const out = (part) => part.map(([d, t]) => (d ? `<mark>${t ? esc(t) : '<span class="gone"></span><span class="sr">nothing here</span>'}</mark>` : esc(t))).join(" ");
  return [out(A), out(B), A, B];
}
/* a long value's button: the one part that differs, if it is short; otherwise which reading it saves */
function takes(q) {
  const [, , A, B] = words(q.a, q.b);
  const part = (q.shows === q.b ? B : A).filter((p) => p[0]).map((p) => p[1].replace(/[,;.]$/, ""));
  return part.length === 1 && part[0] && part[0].length <= 16 ? `Accept <b>${esc(part[0])}</b>` : `Accept ${q.shows === q.b ? "second" : "first"} reading`;
}

/* ---------- pictures of the pages ---------- */

const hit = (box, cls = "") => (box ? `<i class="hit${cls}" style="left:${box[0] * 100}%;top:${box[1] * 100}%;width:${(box[2] - box[0]) * 100}%;height:${(box[3] - box[1]) * 100}%"></i>` : "");
/* near: the closer cut, for a phone and for two documents side by side */
function strips(place, name, cls = "", near = false) {
  const list = place.strips ? (phone() || near ? place.narrow : place.strips) : null;
  if (!list) return "";
  return `<div class="crop paper" role="img" aria-label="${esc(name)}">${list.map((s) =>
    `<div class="shot" style="--ar:${s.width / s.height}"><img src="data/${s.src}" width="${s.width}" height="${s.height}" alt="">${hit(s.box, cls)}</div>`).join("")}</div>`;
}
function page(n, mark, name, cls = "") {
  return documentOf(S.f, n).pages.map((p, i) => {
    const marked = mark && mark.page === i + 1;
    const label = `${esc(name)}, page ${i + 1}`;
    if (S.words) return asText(p, n, `${n}-${i}`, label);
    return `<div ${S.zoom ? `class="full big" tabindex="0" role="region" data-frame="${n}-${i}" aria-label="${label}, zoomed"` : `class="full" role="img" aria-label="${label}"`}><div class="shot"${S.zoom ? ` role="img" aria-label="${label}"` : ""}><img src="data/${p.src}" width="${p.width}" height="${p.height}" alt="">${marked ? hit(mark.box, cls) : ""}</div></div>`;
  }).join("");
}
/* A page's words. A scan has none of its own: a model read them. They wait while any spot check on the document does,
   because another value on the same page would give that answer away. */
const owed = (n) => items().some((s) => s.kind === "random" && s.doc === n && !answerOf(s) && rec().first[s.id] == null);
function asText(p, n, key, label) {
  const waits = p.scan && owed(n);
  return `<div class="ptext" tabindex="0" role="region" data-frame="${key}" aria-label="${label}, as text">${
    waits ? '<p class="only">This page is a scan. Its words show once you have answered the spot checks on it, so that a model\'s reading cannot steer you.</p>'
      : `${p.scan ? '<p class="soft">A scan: an AI model read these words from the picture. They can be wrong.</p>' : ""}${esc(p.text)}`}</div>`;
}
/* the whole document: as a picture or as text, and the picture closer */
const press = (key) => (S.keys ? `<kbd>${key}</kbd>` : "");
const pill = (act, on, label, key) => `<button data-act="${act}" aria-pressed="${on}"><span>${label}</span>${press(key)}</button>`;
const bar = () => `<div class="pbar"><div class="as" role="group" aria-label="Show the page as">${pill("aspicture", !S.words, "Picture", "P")}${pill("astext", S.words, "Text", "T")}</div>${
  S.words ? "" : `<button data-act="zoom"><span>${S.zoom ? "Fit the page" : "Zoom in"}</span>${press("Z")}</button>`}</div>`;
/* the top of what was asked for; on the whole page the marked value too, if it lies below the fold. The bar is pinned, so
   it says nothing about where the page starts: what follows it does */
function toShown() {
  const bar = $(".pbar");
  if (bar) scrollBy(0, bar.nextElementSibling.getBoundingClientRect().top - bar.offsetHeight);
  const mark = $(".full:not(.big) .hit");
  if (mark && mark.getBoundingClientRect().bottom > innerHeight - 90) mark.scrollIntoView({ block: "center" });
}
/* a closer picture opens at the marked value; a redraw (a new theme, a new width) keeps the place a person moved to */
function centre(at) {
  document.querySelectorAll(".full.big").forEach((frame, i) => {
    const mark = frame.querySelector(".hit");
    if (at[i]) {
      frame.scrollLeft = at[i][0] * frame.scrollWidth;
      frame.scrollTop = at[i][1] * frame.scrollHeight;
    } else if (mark) {
      frame.scrollLeft = mark.offsetLeft + mark.offsetWidth / 2 - frame.clientWidth / 2;
      frame.scrollTop = mark.offsetTop + mark.offsetHeight / 2 - frame.clientHeight / 2;
    }
  });
}
function shownAs(act) {
  if (act === "zoom") S.zoom = !S.zoom; else S.words = act === "astext";
  draw();
  $(`[data-act="${act}"]`)?.focus({ preventScroll: true });
  toShown();
}

/* ---------- review ---------- */

const typeName = (q) => `${kindName(documentOf(S.f, q.doc))}`;
const fileName = (q) => documentOf(S.f, q.doc).name;
const answerOf = (q) => rec().done[q.id];
const stateOf = (q) => (q.kind === "random" ? "Spot check" : q.kind === "blank" ? "Blank" : "Needs a check");

function steps() {
  const all = !left().length;
  const names = items().map((q) => q.label), twice = (q) => names.indexOf(q.label) !== names.lastIndexOf(q.label);
  return `<ol class="steps">${items().map((q) => {
    const done = answerOf(q);
    return `<li><button data-go="${q.id}" ${q.id === S.cur ? 'aria-current="step"' : ""} class="${done ? "dn" : ""}"><span>${esc(q.label)}</span><small>${
      done ? done.how + (done.value && all ? `, <b class="vv">${esc(done.shows)}</b>` : "") : stateOf(q)}${twice(q) ? `, ${documentOf(S.f, q.doc).name.replace(/\.\w+$/, "")}` : ""}</small></button></li>`;
  }).join("")}</ol>`;
}
const hint = (q, key) => ((q.kind === "random" && S.typed == null) || S.edit ? OPT + key : key);
const tools = (q) => `<div class="tools">${(left().length || S.peek) && q.kind !== "type" && q.kind !== "aside" ? `<button data-act="full" aria-pressed="${S.full}">${icon("full")}<span>${
  S.full ? "Back to the value" : "See the whole document"}</span>${S.keys ? `<kbd>${S.full ? "D" : hint(q, "D")}</kbd>` : ""}</button>` : ""}<button data-act="undo" ${rec().log.length ? "" : "disabled"}>${icon("undo")}<span>Undo</span>${
  S.keys ? `<kbd>${S.full || !left().length ? "U" : hint(q, "U")}</kbd>` : ""}</button><button data-act="keys" aria-pressed="${!S.keys}" class="keys">${S.keys ? "Turn shortcut keys off" : "Turn shortcut keys on"}</button></div>`;

function acceptLabel(q) {
  if (q.kind === "cross") return `Accept the form's <b>${esc(q.shows)}</b>`;
  if (q.kind === "long") return takes(q);
  return `Accept <b>${esc(q.shows)}</b>`;
}
function actions(q) {
  const done = answerOf(q);
  const list = [["accept", q.accept != null && q.kind !== "random" && q.kind !== "blank" ? acceptLabel(q) : null, "A"],
    ["edit", q.kind === "random" ? null : q.kind === "blank" ? "Type it in" : "Correct", "C"], ["none", "Not on the page", "N"], ["cant", "Can't read", "R"]];
  return `${done ? `<p class="was">Settled: ${done.how.toLowerCase()}${done.value ? `, <b class="vv">${esc(done.shows)}</b>` : ""}. A new answer replaces it.</p>` : ""}<div class="acts">${
    list.filter((a) => a[1]).map(([act, label, key]) => `<button data-act="${act}">${icon(act)}<span>${label}</span>${S.keys ? `<kbd>${hint(q, key)}</kbd>` : ""}</button>`).join("")}</div>`;
}
function form(q) {
  const spot = q.kind === "random";
  if (S.typed != null) {
    const picked = S.typed === "none" || S.typed === "cant";
    const theirs = picked ? DATA.words.answers[S.typed] : S.typed;
    return `<div class="mis" role="status"><p>${picked ? "You chose" : "You typed"} <b class="${theirs.length > 16 ? "" : "nw"}">${esc(theirs)}</b>. We read <b class="nw">${esc(q.a)}</b>.</p><div class="acts"><button data-act="mine"><span>Keep mine</span>${
      S.keys ? "<kbd>M</kbd>" : ""}</button><button data-act="ours"><span>Keep ours</span>${S.keys ? "<kbd>O</kbd>" : ""}</button></div></div>`;
  }
  if (!spot && !S.edit) return "";
  const long = q.kind === "long", start = S.draft ?? (spot ? "" : q.kind === "two" && q.accept == null ? q.b : "");
  const field = long ? `<textarea id="v" rows="2">${esc(S.draft ?? q.b)}</textarea>` : `<input id="v" autocomplete="off" value="${esc(start)}">`;
  return `<form class="ty" novalidate><label for="v">${judged(q.key) ? (spot ? "Is it signed? Yes or no" : "Correct value, yes or no") : spot ? "What does the page say?" : "Correct value"}</label><div>${field}<button class="go"><span>${spot ? "Check" : "Save"}</span><kbd>Enter</kbd></button>${
    spot ? "" : '<button type="button" data-act="esc"><span>Cancel</span><kbd>Esc</kbd></button>'}</div>${
    S.unread ? `<p class="bad" role="alert">${esc(S.unread)}${judged(q.key) ? "" : ' <button type="button" class="link" data-act="keep">Save it as typed</button>'}</p>` : ""}</form>${spot ? actions(q) : ""}`;
}

const TYPES = ["invoice", "payslip", "bank_statement", "application_form"];
const settled = (q) => (answerOf(q) ? `<p class="was">Settled: ${answerOf(q).how.toLowerCase()}. A new answer replaces it.</p>` : "");
const asideButton = () => `<button class="aside" data-type=""><span>Set aside</span>${S.keys ? "<kbd>S</kbd>" : ""}</button>`;
function typeScreen(q) {
  return `<div class="unk"><div class="cut">${page(q.doc, null, "The page")}</div><div><p class="why">${esc(q.why)}</p>${
    settled(q)}${
    S.wrong ? `<p class="bad">This does not look like ${S.wrong}. Pick another type, or set it aside.</p>` : ""}<h2 class="sr">What is this document?</h2><div class="acts types">${
    TYPES.map((t, i) => `<button data-type="${t}"><span>${DATA.types[t].name}</span>${S.keys ? `<kbd>${i + 1}</kbd>` : ""}</button>`).join("")}${asideButton()}</div></div></div>`;
}

function reading(q) {
  if (q.kind === "blank") return `<div class="read"><p class="none" style="--fs:min(${phone() ? 20 : 9}vw,130px)">Blank</p></div>`;
  if (q.kind === "long") {
    const [x, y] = words(q.a, q.b);
    return `<div class="read"><div class="lines${q.a.length > 90 ? " vlong" : ""}"><div class="l1"><i></i><small>First reading</small><p>${x}</p></div><div class="l2"><i></i><small>Second reading</small><p>${y}</p></div></div></div>`;
  }
  if (q.own) {
    const [name, value] = q.own, second = name === "Second reading", key = name === "You typed" ? `<p class="key"><span>${name}: <b class="vv">${esc(value)}</b></span></p>` : keyLine([q.own]);
    return `<div class="read only${second ? " second" : ""}">${op(value, value, bigSize(value))}<p class="sr">${name} ${esc(value)}.</p>${key}</div>`;
  }
  if (q.kind === "cross") {
    const source = q.other.name.toLowerCase();
    return `<div class="read">${op(q.a, q.b, bigSize(q.a, true))}<p class="sr">The form says ${esc(q.a)}. The ${source} comes to ${esc(q.b)}.</p>${keyLine([["The form", q.a], [`The ${source}`, q.b]])}</div>`;
  }
  const a = q.a ?? q.b, b = q.b ?? q.a; // one reader could not make it out: the other stands alone, never invented
  const names = q.a != null && q.b != null ? [["First reading", q.a], ["Second reading", q.b]] : [[q.a != null ? "First reading" : "Second reading", a]];
  const only = q.a == null || q.b == null;
  return `<div class="read${only ? " only" + (q.a == null ? " second" : "") : ""}">${op(a, b, bigSize(a))}<p class="sr">${names.map(([n, v]) => `${n} ${esc(v)}.`).join(" ")}</p>${keyLine(names)}</div>`;
}

/* a table that does not start with its words (a statement starts with the date) is laid out on the second column */
const dated = (q) => (Object.values(DATA.types[documentOf(S.f, q.doc).type].rows)[0] === "text" ? "" : " dated");
/* what each reading found: the row under the one that has it */
function rowRead(q) {
  const cells = `<div class="cells${dated(q)}">${q.cells.map(([label, value]) => `<span><small>${esc(label)}</small>${esc(value)}</span>`).join("")}</div>`;
  const side = (reading) => (q.twice ? (q.reading === reading ? `${cells}<p class="norow">The same row again</p>` : '<p class="norow">This row, once</p>')
    : q.reading === reading ? cells : '<p class="norow">No row here</p>');
  return `<div class="read"><div class="lines">${["first", "second"].map((reading, i) =>
    `<div class="l${i + 1}"><i></i><small>${i ? "Second" : "First"} reading</small>${side(reading)}</div>`).join("")}</div></div>`;
}
function rowForm(q) {
  const own = answerOf(q)?.row ?? q.values; // what a person typed before is what they correct
  const shapes = Object.entries(DATA.types[documentOf(S.f, q.doc).type].rows), start = S.draft ?? shapes.map(([column]) => own[column] ?? "");
  return `<form class="ty rowf${dated(q)}" novalidate><div>${shapes.map(([, shape], i) => `<span><label for="r${i}">${esc(q.cells[i][0])}</label><input id="r${i}" autocomplete="off"${
    shape === "amount" || shape === "number" ? ' inputmode="decimal"' : ""} value="${esc(start[i])}"></span>`).join("")}</div><div><button class="go"><span>Save row</span><kbd>Enter</kbd></button><button type="button" data-act="esc"><span>Cancel</span><kbd>Esc</kbd></button></div>${
    S.unread ? `<p class="bad" role="alert">${esc(S.unread)}${start.some(Boolean) ? ' <button type="button" class="link" data-act="keep">Save it as typed</button>' : ""}</p>` : ""}</form>`;
}
function rowActions(q) {
  const done = answerOf(q);
  const list = q.twice ? [["accept", "Keep row", "A"], ["none", "Remove row", "N"], ["cant", "Can't read", "R"]]
    : [["accept", "Add row", "A"], ["edit", "Correct", "C"], ["none", "Not on the page", "N"], ["cant", "Can't read", "R"]];
  return `${done ? `<p class="was">Settled: ${done.how.toLowerCase()}. A new answer replaces it.</p>` : ""}<div class="acts">${
    list.map(([act, label, key]) => `<button data-act="${act}">${icon(act)}<span>${label}</span>${S.keys ? `<kbd>${hint(q, key)}</kbd>` : ""}</button>`).join("")}</div>`;
}

function body(q) {
  if (q.kind === "type") return typeScreen(q);
  /* one answer only: once given it is not offered again */
  if (q.kind === "aside") return `<p class="why">${esc(q.why)}</p>${answerOf(q) ? '<p class="was">Settled: set aside.</p>' : `<div class="acts">${asideButton()}</div>`}`;
  const name = `${typeName(q)}, at ${q.label}`;
  const one = (q.kind === "two" || q.kind === "one") && (q.a == null || q.b == null) ? " one" : ""; // only one reader made it out
  if (S.full) {
    const two = q.other && q.other.mark;
    return `${bar()}<div class="wh${two ? " wh2" : ""}"><figure class="fc">${two ? `<figcaption>${typeName(q)}</figcaption>` : ""}${page(q.doc, q.mark, name, q.kind === "cross" ? " one" : one)}</figure>${
      two ? `<figure class="fc"><figcaption>${q.other.name}</figcaption>${page(q.other.doc, q.other.mark, q.other.name, " two")}</figure>` : ""}</div>`;
  }
  const picture = q.kind === "cross" && q.other?.strips
    ? `<div class="two"><figure class="fc"><figcaption>${typeName(q)}</figcaption>${strips(q, name, " one", true)}</figure><figure class="fc"><figcaption>${q.other.name}</figcaption>${strips(q.other, q.other.name, " two", true)}</figure></div>`
    : strips(q, name, one) || `<p class="soft">This value is nowhere on the page, so there is no place to mark.</p><div class="small">${page(q.doc, null, name)}</div>`;
  if (q.kind === "row") return `${picture}${rowRead(q)}<p class="why">${esc(q.why)}</p>${S.edit ? rowForm(q) : rowActions(q)}`;
  if (q.kind === "random") return `${picture}<p class="why ask">${S.typed == null ? esc(q.why) : "This was a spot check. Your answer and ours differ."}</p>${form(q)}`;
  return `${picture}${reading(q)}<p class="why">${esc(q.why)}</p>${S.edit ? form(q) : actions(q)}`;
}

/* what the reading found about a document as a whole */
const hiddenLine = (pages) => (pages.length === 1 ? DATA.words.hidden_page : DATA.words.hidden_pages)
  .replace("{pages}", pages.length === 1 ? pages[0] : `${pages.slice(0, -1).join(", ")} and ${pages.at(-1)}`);
const notes = (document, named = false) => [...(document.flags ?? []).map((code) => DATA.words.reasons[code] ?? code), ...(document.hidden_pages ? [hiddenLine(document.hidden_pages)] : [])]
  .map((line) => `<p class="note flag">${esc(named ? `${document.name}: ${line}` : line)}</p>`).join("");

function review() {
  if (!left().length && !S.peek) return done();
  const q = item();
  S.cur = q.id;
  if (q.kind === "random" && !answerOf(q)) S.typed ??= rec().first[q.id] ?? null; // once shown ours, it cannot be taken back
  const title = q.kind === "type" && !answerOf(q) ? "What is this document?" : q.label;
  const from = q.kind === "cross" ? `The form and the ${q.other.name.toLowerCase()} disagree` : `${typeName(q)}, <span class="nw">${esc(fileName(q))}</span>`;
  return `<main class="rv"><section><div class="where"><div><h1 tabindex="-1">${esc(title)}</h1><p>${from}</p></div><p>${left().length} left to check</p></div>${
    q.kind === "cross" ? [q.doc, q.other.doc].map((n) => notes(documentOf(S.f, n), true)).join("") : notes(documentOf(S.f, q.doc))}${body(q)}${tools(q)}</section><aside><h2>Review queue</h2><p class="soft qf">${esc(file().name)}</p>${steps()}</aside></main>`;
}

function done() {
  const flagged = items().filter((q) => q.kind !== "random").length;
  return `<main><section class="hero">${op("Checked", "Checked", across(phone() ? 160 : 120))}</section><section class="lead"><h1 tabindex="-1">Nothing left to check on this file</h1><div><p>${
    flagged ? `The ${flagged} that needed a check ${flagged === 1 ? "is" : "are"} listed under Exceptions, each with what was read and what you chose.` : "Every value passed the checks, and the spot checks are answered."
  }</p><button class="cta" data-results="${S.f}">Open the results</button>${tools(item())}</div></section><section class="fin"><h2>What you settled</h2>${steps()}</section></main>`;
}

/* ---------- files ---------- */

const allCells = (document) => [...Object.values(document.values), ...document.rows.flatMap((row) => Object.values(row))];
function counts(f) {
  const cellsOf = documents(f).flatMap((document, n) => allCells(tabled(f, n, document)));
  const flagged = cellsOf.filter((c) => c.state !== "Sure").length;
  return { values: cellsOf.length, flagged, sure: cellsOf.length - flagged, spots: cellsOf.filter((c) => c.spot).length };
}
const waiting = (f) => (left(f).length ? `${left(f).length} to check` : "Nothing left to check");

/* a figure that waits for a row's answer, and the way to that question */
const rowQuestion = (f, n) => items(f).find((q) => q.doc === n && q.kind === "row" && !rec(f).done[q.id]) ?? items(f).find((q) => q.doc === n && q.kind === "row");
const toRow = (f, n, label) => `<button class="need" data-go="${rowQuestion(f, n).id}" data-file="${f}"><span class="dots"></span>Needs a check<span class="sr">, ${esc(label)}</span></button>`;

/* one document's values as a small table: what is not settled stays empty */
function preview(f, n) {
  const document = documentOf(f, n), columns = Object.keys(DATA.types[document.type].values);
  const row = columns.map((column) => {
    const cell = document.values[column], q = items(f).find((x) => x.id === `${n}:values.${column}`), answer = q && rec(f).done[q.id];
    const label = labelOf(document.type, column);
    let inner;
    if (q && !answer) inner = q.kind === "random" ? '<span>Hidden<small>until you check it</small></span>' : `<small>${stateOf(q)}</small>`;
    else if (!q && cell.reasons.includes("row_open")) inner = "<small>Needs a check</small>";
    else if (answer) inner = `<b class="vv">${esc(answer.value ? answer.shows : answer.how)}</b>`;
    else inner = `<span class="v">${esc(cap(["values", column], shown(shapeOf(document, ["values", column]), cell.first)) ?? "")}</span>`;
    return `<td data-l="${label}" class="${q && !answer && q.kind !== "random" ? "doubt" : ""}">${inner}</td>`;
  });
  const name = DATA.types[document.type].name;
  return `<div class="sheet"><h3>${name}</h3><div class="scroll" tabindex="0" role="region" aria-label="${name} row"><table><tr>${columns.map((c) => `<th scope="col">${labelOf(document.type, c)}</th>`).join("")}</tr><tr>${row.join("")}</tr></table></div></div>`;
}

const guide = () => (S.guide ? `<section class="guide" aria-label="How to try it"><ol><li><p><b>1. Open the bakery's file</b>Four documents, already read.</p></li><li><p><b>2. Settle what is in doubt</b>Each value shows beside its page.</p></li><li><p><b>3. Download the spreadsheet</b>With a list of what you settled.</p></li></ol><button class="link" data-act="guide">Hide this</button></section>` : "");

function home() {
  const first = counts(0), open = left(0).length;
  const cta = open ? `Check the ${open} ${open === 1 ? "value" : "values"} waiting` : "See what you settled";
  const invoice = documents(0).findIndex((d) => d.type === "invoice"), payslip = documents(0).findIndex((d) => d.type === "payslip");
  return `<main><section class="hero"><p class="ht">From the accuracy test: a page says 08/05/2026</p>${op("5 Aug 2026", "8 May 2026", across(phone() ? 146 : 141))}${
    keyLine([["First reading", "5 Aug 2026"], ["Second reading", "8 May 2026"]])}</section><section class="lead"><h1 tabindex="-1">Document extraction that flags its doubts</h1><div><p>Two different AI models read every value on a loan file. What passes the checks goes into your spreadsheet. What doesn't comes to you, beside the page, with a few spot checks.</p><button class="cta" data-open="0">${cta}</button></div></section>${
    guide()}<section class="cols"><div><h2>Loan files</h2><div class="fl">${DATA.files.map((x, f) => `<button data-open="${f}"><span><b>${esc(x.name)}</b><small>${x.documents.length} documents</small></span><span>${waiting(f)}</span></button>`).join("")}</div></div><div><h2>${
    esc(DATA.files[0].name)}, as a spreadsheet</h2><p>${first.values} values: ${first.sure} sure, ${first.flagged} ${left(0).some((q) => q.kind !== "random") ? "need" : "needed"} a check. ${first.spots} of the sure ones are spot checks. Read by ${readBy(DATA.files[0].readers)}.</p>${preview(0, invoice)}${preview(0, payslip)}</div></section></main>`;
}

/* ---------- results ---------- */

const when = (iso) => new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZoneName: "short" }).format(new Date(iso));
const unbroken = (text) => text.split(", ").map((part) => `<span class="nw">${part}</span>`).join(", ");
const v1 = (x) => `<span class="v${/ /.test(x) && x.length > 12 ? "" : " nw"}">${esc(x)}</span>`;
/* name: what a screen reader calls the table, where its first column would not tell it from its neighbour */
const table = (cols, rows, num = [], cls = "stk", name = `${cols[0]} table`) => `<div class="scroll" tabindex="0" role="region" aria-label="${name}"><table class="${cls}"><thead><tr>${cols.map((c, i) => `<th scope="col" class="${num.includes(i) ? "n" : ""}">${c || '<span class="sr">Values</span>'}</th>`).join("")}</tr></thead><tbody>${
  rows.map((r) => `<tr>${r.map((c, i) => `<td class="${num.includes(i) ? "n" : ""}" data-l="${cols[i]}"><div>${c}</div></td>`).join("")}</tr>`).join("")}</tbody></table></div>`;

function resultCell(f, n, key) {
  const document = documentOf(f, n), cell = cellIn(document, key);
  const q = items(f).find((x) => x.id === `${n}:${key.join(".")}`);
  if (!q && cell.reasons.includes("row_open")) return toRow(f, n, labelOf(document.type, key.at(-1)));
  if (!q) return v1(cap(key, shown(shapeOf(document, key), cell.first)) ?? "");
  const answer = rec(f).done[q.id];
  if (answer) return `${answer.value ? v1(answer.shows) : `<b class="v">Blank</b>`}<small>${answer.how}</small>`;
  return `<button class="need" data-go="${q.id}" data-file="${f}">${q.kind === "random" || q.kind === "blank" ? "" : '<span class="dots"></span>'}${stateOf(q)}<span class="sr">, ${esc(q.label)}</span></button>${q.kind === "random" ? "<small>Hidden until you check it</small>" : ""}`;
}

/* a figure of a row put in: the row's own, unless it was asked about */
function addedCell(f, n, row, column) {
  const q = items(f).find((x) => x.id === `${n}:ask.${row.ask}.${column}`);
  if (!q) return v1(shown(DATA.types[documentOf(f, n).type].rows[column], row.cells[column]) ?? "");
  const answer = rec(f).done[q.id];
  if (answer) return `${answer.value ? v1(answer.shows) : `<b class="v">Blank</b>`}<small>${answer.how}</small>`;
  return `<button class="need" data-go="${q.id}" data-file="${f}"><span class="dots"></span>Needs a check<span class="sr">, ${esc(q.label)}</span></button>`;
}

function valuesTab(f) {
  return documents(f).map((document, n) => {
    const head = `<h2>${kindName(document)} <span class="file">${esc(document.name)}</span></h2>`;
    if (!document.type) {
      const q = items(f).find((x) => x.doc === n && !x.key);
      return `${head}<p class="empty">Nothing was read from it. ${q && !rec(f).done[q.id] ? `<button class="link" data-go="${q.id}" data-file="${f}">${q.kind === "aside" ? "See why" : "Say what it is"}</button>` : "You set it aside."}</p>`;
    }
    const columns = Object.keys(DATA.types[document.type].values);
    return head + table(columns.map((c) => labelOf(document.type, c)), [columns.map((c) => resultCell(f, n, ["values", c]))], [], "stk w", `Values, ${esc(document.name)}`);
  }).join("");
}
function rowsTab(f) {
  return documents(f).map((document, n) => {
    const got = after(f, n), list = got ? got.table : document.rows.map((_, r) => ({ from: r }));
    if (!list.length) return "";
    const shapes = DATA.types[document.type].rows, columns = Object.keys(shapes);
    const numbers = columns.map((c, i) => (shapes[c] === "text" || shapes[c] === "date" ? null : i)).filter((i) => i != null);
    const cellsOf = (row) => columns.map((c, i) => {
      if (row.pending) return i ? "" : toRow(f, n, "A row in the table"); // one way to the row's question, not one a cell
      if (row.from != null) return resultCell(f, n, ["rows", row.from, c]);
      return addedCell(f, n, row, c) + (i ? "" : "<small>Row added</small>");
    });
    return `<h2>${kindName(document)} <span class="file">${esc(document.name)}</span></h2>${table(columns.map((c) => labelOf(document.type, c)),
      list.map(cellsOf), numbers, "sm", `Rows, ${esc(document.name)}`)}`;
  }).join("") || '<p class="empty">No document in this file has a table.</p>';
}

/* flagged values, and spot checks that did not match */
const flagged = (f) => items(f).filter((q) => q.kind !== "random" || (rec(f).done[q.id] && !["Matched", "Kept ours"].includes(rec(f).done[q.id].how)));
const both = (q) => {
  if (q.kind === "type" || q.kind === "aside") return "Nothing";
  if (q.kind === "row") return v1(q.a ?? q.b);
  if (q.kind === "blank") return "Blank";
  if (q.kind === "cross") return `${v1(q.a)} on the form, ${v1(q.b)} from the ${q.other.name.toLowerCase()}`;
  const read = [...new Set([q.a, q.b].filter((v) => v != null))];
  return read.map(v1).join(" or ");
};
function exceptionsTab(f) {
  const list = flagged(f);
  if (!list.length) return '<p class="empty">No value on this file needed a check.</p>';
  return table(["Value", "Document", "What we read", "Why it was flagged", "Your answer"], list.map((q) => {
    const answer = rec(f).done[q.id];
    let yours = answer ? (answer.value ? v1(answer.shows) + `<small>${answer.how}</small>` : esc(answer.how)) : `<button class="need one" data-go="${q.id}" data-file="${f}">Check it<span class="sr">, ${esc(q.label)}</span></button>`;
    return [`<b>${esc(q.label)}</b>`, kindName(documentOf(f, q.doc)), both(q), q.kind === "random" ? "A spot check found it. We had marked it sure."
      : esc(q.kind === "row" && answer ? q.why.replace(DATA.words.row_recheck, "").trim() : q.why), yours];
  }));
}
function changesTab(f) {
  const hist = rec(f).hist;
  if (!hist.length) return '<p class="empty">Nothing has changed yet. Each answer you give in the review queue is listed here, with the time, the old value and the new one.</p>';
  return table(["Value", "What was done", "Before", "After", "Who and when"], [...hist].reverse().map((h) =>
    [`<b>${esc(h.label)}</b><small>${h.doc}</small>`, h.how, h.from ? v1(h.from) : h.row ? "No row" : "Blank",
      h.how === "Undone" ? "Not settled" : h.to ? v1(h.to) : h.row ? "No row" : "Blank", `You<small>${unbroken(when(h.at))}</small>`]));
}
const TABS = { values: ["Values", valuesTab], rows: ["Rows", rowsTab], exceptions: ["Exceptions", exceptionsTab, (f) => flagged(f).length], changes: ["Changes", changesTab, (f) => rec(f).hist.length] };

/* one bar a value: solid is sure, two inks need a check, hatched is blank, outlined is a spot check */
function strip(f) {
  const all = left(f), open = all.filter((q) => q.key), doubt = all.filter((q) => q.kind !== "random").length, spots = open.filter((q) => q.kind === "random").length;
  const bars = documents(f).map((document, n) => {
    const got = after(f, n), list = got ? got.table.filter((row) => row.from != null || !row.pending) : document.rows.map((_, r) => ({ from: r }));
    const keys = [...Object.keys(document.values).map((c) => ["values", c]),
      ...list.flatMap((row) => Object.keys(document.type ? DATA.types[document.type].rows : {}).map((c) => (row.from != null ? ["rows", row.from, c] : ["ask", row.ask, c])))];
    if (!keys.length) {
      const q = left(f).find((x) => x.doc === n && !x.key);
      return q ? `<div style="--n:6"><ol><li class="d"></li></ol><p>Unknown<br><span class="soft">not read</span></p></div>` : "";
    }
    const li = keys.map((key) => {
      const q = open.find((x) => x.id === `${n}:${key.join(".")}`);
      const waits = key[0] !== "ask" && cellIn(document, key).reasons.includes("row_open");
      return q ? `<li class="${q.kind === "random" ? "s" : q.kind === "blank" ? "b" : "d"}"></li>` : waits ? '<li class="d"></li>' : "<li></li>";
    }).join("");
    return `<div style="--n:${keys.length + 4}"><ol>${li}</ol><p>${kindName(document)}<br><span class="soft">${keys.length} values</span></p></div>`;
  }).join("");
  const has = (kinds) => all.some((q) => kinds.includes(q.kind));
  return `<div class="strip" role="img" aria-label="All ${counts(f).values} values of this file as bars: ${doubt} need a check, ${spots} spot checks waiting, the rest are sure.">${bars}</div>${
    all.length ? `<p class="skey"><span><i></i>Sure</span>${has(["two", "cross", "one", "long", "type", "aside", "row"]) ? '<span><i class="d"></i>Needs a check</span>' : ""}${has(["blank"]) ? '<span><i class="b"></i>Blank</span>' : ""}${spots ? '<span><i class="s"></i>Spot check</span>' : ""}</p>` : ""}`;
}

const picker = () => `<div class="seg" role="group" aria-label="Loan file">${DATA.files.map((x, f) => `<button data-res="${f}" aria-pressed="${f === S.res}">${esc(x.name)}</button>`).join("")}</div>`;

function results() {
  const f = S.res, open = left(f), doubts = open.filter((q) => q.kind !== "random").length, spots = open.length - doubts, total = counts(f).values;
  const todo = open.length
    ? `<p>${doubts ? `${doubts} ${doubts === 1 ? "value needs" : "values need"} a check` : ""}${doubts && spots ? " and " : ""}${spots ? `${spots} spot ${spots === 1 ? "check is" : "checks are"} waiting` : ""}. Until you settle ${
      open.length === 1 ? "it, that cell stays empty in the download and is" : "them, those cells stay empty in the download and are"} marked.</p><button class="cta" data-open="${f}">Check ${open.length === 1 ? "it" : `the ${open.length}`} now</button>`
    : `<p>Every value is settled. The download holds all ${total}, and Exceptions lists the ones that needed you.</p>`;
  return `<main class="res"><div class="pick">${picker()}</div><div class="resh"><div><h1 tabindex="-1">${esc(file(f).name)}</h1><p class="soft">${file(f).documents.length} documents, ${total} values. <span class="nw">Read</span> ${unbroken(when(file(f).read_at))}</p></div><div class="dl"><button class="${
    open.length ? "plain" : "cta"}" data-dl="excel">Download Excel</button><button class="plain" data-dl="csv">CSV</button><button class="plain" data-dl="json">JSON</button></div></div>${
    documents(f).map((document) => notes(document, true)).join("")}${strip(f)}<div class="todo">${todo}</div><div role="tablist" aria-label="Sheets">${Object.entries(TABS).map(([k, [name, , count]]) =>
    `<button role="tab" id="t-${k}" aria-controls="panel" aria-selected="${S.tab === k}" tabindex="${S.tab === k ? 0 : -1}" data-tab="${k}">${name}${count?.(f) ? ` ${count(f)}` : ""}</button>`).join("")}</div><div role="tabpanel" id="panel" class="tb" aria-labelledby="t-${S.tab}">${
    TABS[S.tab][1](f)}</div><p class="note">The Excel file holds Values, Rows and Exceptions as sheets, and a fourth, States, that says of every value whether it was sure and, if not, why.</p></main>`;
}

const DOWNLOAD = { excel: [excel, "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"], csv: [csv, "csv.zip", "application/zip"], json: [json, "json", "application/json"] };
function download(kind) {
  const [make, extension, mime] = DOWNLOAD[kind], link = document.createElement("a");
  const bytes = make(answered(S.res), DATA.types, DATA.words, new Date().toISOString());
  link.href = URL.createObjectURL(new Blob([bytes], { type: mime }));
  link.download = `${file(S.res).id}.${extension}`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  tell(`${link.download} saved`);
}

/* ---------- the frame ---------- */

const THEMES = ["system", "light", "dark"];
const dark = matchMedia("(prefers-color-scheme: dark)");
const applyTheme = () => { document.documentElement.dataset.theme = S.theme === "system" ? (dark.matches ? "dark" : "light") : S.theme; };
const header = () => {
  const name = S.theme[0].toUpperCase() + S.theme.slice(1);
  return `<header><button class="brand" data-view="files"><b>Tillerby</b><span>Loan files</span></button><details class="menu"><summary>${icon("menu")}Menu</summary><nav aria-label="Main">${
    NAV.map(([view, label]) => `<button data-view="${view}" ${S.view === view ? 'aria-current="page"' : ""}>${icon(view)}<span>${label}</span></button>`).join("")}</nav></details><button class="th" data-act="theme" aria-label="Theme: ${name}. Change it">${
    icon(S.theme)}<span>${name}</span></button><p class="smp">Sample project by <a href="https://hariharanmohan.com/samples/doc-extract/">Hariharan Mohan</a>, <span>made-up data</span></p></header>`;
};
/* ---------- try a hard page: spoil one of our pages, and two models read it (SPEC sections 7 and 9). With no server
   named in index.html, or with it off, the page says so and shows saved readings ---------- */
const BLURS = ["None", "Light", "Medium", "Strong"];
const AMOUNT = /^\d{1,3}(,?\d{3})*(\.\d{2})?$/;
const meta = (name) => document.querySelector(`meta[name="${name}"]`)?.content.trim() ?? "";
const SERVER = meta("live-server"), SITE_KEY = meta("live-bot-check");
const freshHard = () => ({ blur: 0, tilt: 0, smudge: "", change: "", to: "", bad: "", saved: false });
const H = { doc: 0, ...freshHard() };
/* each page opens with one number smudged, the one its saved reading has, so a first reading is never of a clean page */
const startHard = (doc) => Object.assign(H, freshHard(), { doc, smudge: DATA.hard.pages[doc].reading.smudged });
/* one number cannot be both smudged and changed, so the later choice stands: a readable figure over a blot would not be what is read */
const smudge = (key) => Object.assign(H, { smudge: key }, key && H.change === key ? { change: "", to: "", bad: "" } : {});
/* The live reading. phase: set, checking, reading, done or failed. state: the server's last word on whether it is on.
   note: why the last try did not start. */
const L = { phase: "set", state: null, asked: false, askNo: 0, note: "", checking: false, answer: null, done: [], since: 0, timer: 0 };
const hardPage = () => DATA.hard.pages[H.doc];
const tiltSaid = () => (H.tilt ? `${Math.abs(H.tilt)} ${Math.abs(H.tilt) === 1 ? "degree" : "degrees"} ${H.tilt < 0 ? "left" : "right"}` : "none");
/* a tilted page is drawn smaller, so that no corner is cut off */
const lean = () => {
  const a = (Math.abs(H.saved ? 0 : H.tilt) * Math.PI) / 180;
  return `--tilt:${H.saved ? 0 : H.tilt}deg;--shrink:${1 / (Math.cos(a) + Math.sin(a) * 1.414)}`;
};
const place = (box, x = 0, y = 0) => `left:${(box[0] - x) * 100}%;top:${(box[1] - y) * 100}%;width:${(box[2] - box[0] + 2 * x) * 100}%;height:${(box[3] - box[1] + 2 * y) * 100}%`;
const setting = () => !H.saved && L.phase === "set";

/* ---- what the readers found: from a saved reading, or from this one ---- */
const poorPage = (r) => !!r.flagged?.some((one) => one.why.includes(DATA.words.reasons.quality));
/* over a smudge the mark is a ring; a half reading is marked in one ink */
const marksFound = (flagged, smudged, one) => flagged.filter((f) => f.box).map((f) => `<i class="hit${f.key === smudged ? " dk" : ""}${one ? " one" : ""}" style="${
  f.key === smudged ? place(f.box, 11 / 800, 13 / 1131) : place(f.box, 9 / 800, 8 / 1131)}"></i>`);

function sheet() {
  const page = hardPage(), blur = DATA.hard.blur[H.saved ? DATA.hard.saved_blur : H.blur] / 8;
  const smudged = H.saved ? page.reading.smudged : H.smudge;
  const marks = page.smudge.filter((one) => one.key === smudged).map((one) => `<span class="blot" style="${place(one.box, 7 / 800, 6 / 1131)}"></span>`);
  if (H.saved) marks.push(...marksFound(page.reading.flagged, smudged));
  else {
    if (setting()) marks.push(...page.smudge.filter((one) => one.key !== smudged).map((one) => `<span class="spot" data-sm="${one.key}" aria-hidden="true" style="${place(one.box, 8 / 800, 7 / 1131)}"></span>`));
    marks.push(...page.change.filter((one) => one.key === H.change && AMOUNT.test(H.to)).map((one) =>
      `<span class="newval" style="${place(one.box, 3 / 800, 2 / 1131)};--fs:${((one.box[3] - one.box[1]) * page.height / page.width) * 128}cqw">${esc(H.to)}</span>`));
    const r = L.phase === "done" ? L.answer.result : null;
    if (r) marks.push(...(r.problem || poorPage(r) ? ['<i class="hit" style="inset:8px"></i>'] : marksFound(r.flagged, smudged, r.second_failed)));
  }
  const said = H.saved ? `blurred, ${page.smudge.find((one) => one.key === smudged).label.toLowerCase()} smudged`
    : `blur ${BLURS[H.blur].toLowerCase()}, tilt ${tiltSaid()}${H.smudge ? ", one number smudged" : ""}${H.change && AMOUNT.test(H.to) ? ", one amount changed" : ""}`;
  return `<div class="sheetp" id="sheetp" role="img" aria-label="${page.name}, ${said}" style="--b:${blur};${lean()}"><img src="data/${page.picture}" alt="" width="${page.width}" height="${page.height}">${marks.join("")}</div>`;
}

const leftSaid = () => (L.state?.left == null ? "" : `<span>${L.state.left} live ${L.state.left === 1 ? "reading" : "readings"} left today</span>`);

function findings(r, saved) {
  const n = r.flagged.length, total = r.total, half = !saved && r.second_failed, poor = !saved && poorPage(r);
  const head = n === total ? `All ${n} values need a check` : n ? `${n} of ${total} values ${n === 1 ? "needs" : "need"} a check` : "Nothing was flagged";
  const lead = poor ? `The page is too ${H.tilt && H.blur < 3 ? "tilted" : "blurred"} to trust any value on it, ${half ? "and the second reader did not answer." : "even where the two readings match."}`
    : half ? "The second reader did not answer. Only the values that a sum proves are sure."
    : n === total ? "" : n ? `${n === 1 ? "It" : "These"} would go to a person. The\u00a0rest passed.`
    : `The two readings match on every value.${saved ? "" : " Spoil the page a little more and read it again."}`;
  /* on a page that cannot be trusted, or with one reading, the long tail is a list: only what says more gets a card */
  const tail = (one) => one.kind === "one" && ((half && one.why === DATA.words.reasons.unconfirmed) || (poor && one.why.includes(DATA.words.reasons.quality)));
  const list = (pairs, cells) => `${pairs.length ? `<dl class="sures">${pairs.map(([label, value]) => `<div><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>` : ""}${
    cells ? `<p class="note rows">${pairs.length ? "And " : ""}${cells} values in its table.</p>` : ""}`;
  const only = (name, value) => `<p class="key"><span>${name}: <b class="vv">${esc(value)}</b></span></p>`;
  const what = (one) => one.kind === "blank" ? '<p class="none">Blank</p>'
    : one.a != null && one.b != null && one.a !== one.b ? (one.kind === "row" ? "" : op(one.a, one.b, () => "clamp(36px,4vw,56px)")) + keyLine([["First reading", one.a], ["Second reading", one.b]])
    : one.a != null && one.b != null ? only("Both readings", one.a) : one.a != null || one.b != null ? only("Read as", one.a ?? one.b) : "";
  const cards = r.flagged.filter((one) => !tail(one)), rest = r.flagged.filter(tail), inTable = (one) => !!one.key?.startsWith("rows.");
  return `<h2 class="gap" tabindex="-1">${head}</h2>${lead ? `<p>${lead}</p>` : ""}${!saved && r.instructions ? `<p class="note">${esc(DATA.words.reasons.instructions)}</p>` : ""}${
    saved ? '<p class="note">The page is read on its own, not checked against the rest of the loan file.</p>' : ""}${
    cards.length ? `<ol class="got">${cards.map((one) => `<li><h3>${esc(one.label)}</h3>${what(one)}<p>${esc(one.why)}</p></li>`).join("")}</ol>` : ""}${
    rest.length ? `<h2 class="gap">${poor ? "Read, but not trusted" : "Read only once"}</h2>${list(rest.filter((one) => !inTable(one)).map((one) => [one.label, one.a ?? one.b]), rest.filter(inTable).length)}` : ""}${
    r.sure.length || r.rows_sure ? `<h2 class="gap">Sure</h2>${list(r.sure, r.rows_sure)}` : ""}`;
}

const savedReading = () => `<p class="note">A saved reading by ${readBy(DATA.hard.readers)}, of this page with medium blur and one number smudged, not your settings.</p>${findings(hardPage().reading, true)}
<div class="go2"><button class="cta" data-act="unsaved">Back to your page</button></div>`;

/* ---- this reading: asking, waiting, what came back ---- */
const BOT = '<div id="bot"></div>';
const resets = () => {
  const day = new Date(L.state?.resets_at ?? new Date().setUTCHours(24, 0, 0, 0));
  const at = (more) => new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", ...more }).format(day);
  return `${at({ timeZone: "Asia/Singapore" })} Singapore time${Intl.DateTimeFormat().resolvedOptions().timeZone === "Asia/Singapore" ? "" : ` (${at({ timeZoneName: "short" })} where you are)`}`;
};
const STOP = {
  used: () => ["You have used today's three live readings", `They come back at ${resets()}. Everything else works.`, "saved"],
  paused: () => ["Live reading is paused", `It starts again at ${resets()}. Everything else works.`, "saved"],
  off: () => ["Live reading is off for now", "Everything else works.", "saved"],
  elsewhere: () => ["No live reading where you are", "Claude, one of its two AI readers, is offered only in certain countries. Everything else works.", "saved"],
  offline: () => ["You are offline", "Your settings are kept. Read the page when you are back online.", "again"],
  busy: () => ["Busy just now", "Other people's pages are being read. Your settings are kept. Try again in a minute.", "both"],
  bot: () => ["We could not check you are a person", "Nothing was read and no try was used. If it keeps failing, reload the page.", "both"],
};
/* why there is nothing to read with, or not for now */
const stopped = () => {
  if (!SERVER) return "off";
  const state = L.note || L.state?.state;
  return !state || state === "ready" ? "" : state === "unreachable" ? "off" : state;
};

const waits = () => (L.checking ? ' aria-disabled="true"' : "");
/* why the button waits; with no robot check there is nothing to wait for */
const checking = () => (L.checking && SITE_KEY ? "<span>Checking you are a person</span>" : "");
function action() {
  const name = stopped();
  if (!name) return `<div id="act">${BOT}<div class="go2"><button class="cta" data-act="read"${waits()}>Read this page</button>${checking() || leftSaid()}</div><p class="note">The page is read on its own, not checked against the rest of the loan file.</p></div>`;
  const [head, words, offer] = STOP[name]();
  const again = `<button class="cta" data-act="read"${waits()}>Try again</button>`, saved = (kind) => `<button class="${kind}" data-act="saved">See a saved reading</button>`;
  return `<div id="act"><div class="msg"><h2 tabindex="-1">${head}</h2><p>${words}</p>${offer === "saved" ? "" : BOT}<div class="go2">${
    offer === "saved" ? saved("cta") : offer === "again" ? again + checking() : again + checking() + saved("link")}</div></div></div>`;
}

const choose = (id, label, list, chosen) => `<div class="fld"><label for="${id}">${label}</label><select id="${id}"><option value="">None</option>${
  list.map((one) => `<option value="${one.key}"${one.key === chosen ? " selected" : ""}>${esc(one.label)}, ${esc(one.printed)}</option>`).join("")}</select>`;
const pressed = (name, options, chosen) => `<fieldset class="fld"><legend>${name}</legend><div class="seg">${
  options.map((label, i) => `<button data-h="${name.toLowerCase()}" data-v="${i}" aria-pressed="${i === chosen}">${label}</button>`).join("")}</div></fieldset>`;

/* what the screen promises follows what can be had: it is drawn again when the server says */
const intro = () => `<p id="intro">${!SERVER ? "Spoil one of our pages to see what two AI models are up against. Live reading is not on yet, so nothing is read from your settings."
  : stopped() === "elsewhere" ? "Spoil one of our pages to see what two AI models are up against."
  : "Spoil one of our pages. Two AI models read it live, and you see what gets flagged. AI can misread, so check a value against the page before relying on it."}</p>`;

function controls() {
  const page = hardPage(), changing = page.change.find((one) => one.key === H.change);
  return `${intro()}
${pressed("Page", DATA.hard.pages.map((x) => x.name), H.doc)}${pressed("Blur", BLURS, H.blur)}
<div class="pair"><div class="fld"><label for="tilt">Tilt: <output id="tv">${tiltSaid()}</output></label><input type="range" id="tilt" min="-10" max="10" step="1" value="${H.tilt}" aria-valuetext="${tiltSaid()}"></div>
${choose("smudge", "Smudge a number", page.smudge, H.smudge)}<p class="note dots-say">Or press a dotted number on the page.</p></div></div>
${page.change.length ? `<div class="pair">${choose("chg", "Change an amount", page.change, H.change)}</div><div class="fld"${changing ? "" : " hidden"}><label for="to">New amount</label><input class="amt" id="to" inputmode="decimal" autocomplete="off" maxlength="12" value="${esc(H.to)}"${
    H.bad ? ' aria-invalid="true" aria-describedby="terr"' : ""}>${H.bad ? `<p class="err" id="terr" role="alert">${H.bad}</p>` : ""}</div></div>`
    : `<p class="note">A loan form has no sum to check against, so there is no amount to change here.</p>`}
${action()}`;
}

const seconds = () => { const s = Math.floor((Date.now() - L.since) / 1000); return `${s} ${s === 1 ? "second" : "seconds"}`; };
function progress() {
  const who = (name, label, ink) => `<li class="${ink}${L.done.includes(name) ? " ok" : ""}"><i></i>${label}<span>${L.done.includes(name) ? "Done" : "Reading"}</span></li>`;
  return `<h2 class="gap" id="reading-head" tabindex="-1">Reading the page</h2><p><span id="secs">${seconds()}</span> so far. If nobody has used it for a while, this can take up to a minute.</p>
<ol class="who">${who("first", "First reader", "w1")}${who("second", "Second reader", "w2")}<li class="w3"><i></i>Checks<span>${L.done.length === 2 ? "Checking" : "Waiting for both"}</span></li></ol>`;
}
function failed() {
  const counted = L.answer.outcome === "failed" ? L.answer.counted : undefined;
  const words = counted === false ? "No reading came back. Nothing was filled in, and this try was not counted."
    : counted ? "No reading came back. Nothing was filled in. This try was counted, because three failed ones have already been given back today."
    : "The answer did not arrive. This try may have been counted.";
  const again = L.state?.left === 0 ? "" : `<button class="cta" data-act="read"${waits()}>Try again</button>`;
  return `<div class="msg"><h2 tabindex="-1">Could not be read</h2><p>${words}</p>${BOT}<div class="go2">${again}${checking()}<button class="link" data-act="set">Change the page</button></div></div>`;
}
function came() {
  const r = L.answer.result, next = `<div class="go2"><button class="cta" data-act="set">Spoil it differently</button>${leftSaid()}</div>`;
  const by = r.readers ? `<p class="note">Read by ${readBy(r.second_failed ? r.readers.slice(0, 1) : r.readers)}.</p>` : "";
  if (!r.problem) return findings(r) + by + next;
  const [head, why] = r.problem === "more_than_one" ? ["The readers saw more than one document here", "So no value was taken from it."]
    : ["The readers could not tell what this page is", "They could not settle what kind of document it is, so no value was taken from it."];
  return `<h2 class="gap" tabindex="-1">${head}</h2><p>${why} A person would look at the whole page.${
    L.answer.counted === true ? " This try was counted." : ""}</p>${by}${next}`;
}

const panel = () => (H.saved ? savedReading() : L.phase === "reading" ? progress() : L.phase === "failed" ? failed() : L.phase === "done" ? came() : controls());
const hard = () => `<main class="hard${setting() ? " setting" : ""}"><div class="stage">${sheet()}</div><section class="ctl"><h1 tabindex="-1">Try a hard page</h1>${panel()}</section></main>`;
/* only the picture is drawn again while a person is still typing or dragging */
const redrawSheet = () => { $("#sheetp").outerHTML = sheet(); };

/* what is wrong with the new amount, in the words shown beside it */
const number = (text) => Number(text.replace(/,/g, ""));
function amountWrong() {
  const changing = hardPage().change.find((one) => one.key === H.change);
  if (!changing) return "";
  if (!AMOUNT.test(H.to)) return `Type an amount, such as ${changing.printed}`;
  return number(H.to) === number(changing.printed) ? "That is the amount already printed. Type a different one." : "";
}
function amountReady() {
  H.bad = amountWrong();
  if (!H.bad) return true;
  L.phase = "set";
  draw();
  $("#to").focus();
  return false;
}

/* ---- Cloudflare's robot check: loaded when a reading is first asked for, hidden unless it wants a click ---- */
const BOT_MS = 30000; // for the check to load and answer, or to ask for a click
let botAsk = null, botLoading = null, botShown = null;
/* a check no longer wanted is taken away, so that nothing it says later counts */
function dropBot() {
  if (botShown != null) try { window.turnstile.remove(botShown); } catch { /* its box has gone already */ }
  botShown = null;
}
function botDone(why, token) {
  const asked = botAsk;
  botAsk = null;
  if (!asked) return;
  clearTimeout(asked.limit);
  dropBot();
  why ? asked.reject(why) : asked.resolve(token);
}
/* a redraw takes the check's box away, so the check is put in the new one and starts again */
function mountBot() {
  const box = $("#bot"), asked = botAsk;
  if (!asked || !box || asked.box === box || !window.turnstile) return;
  dropBot();
  asked.box = box;
  const mine = () => botAsk === asked && asked.box === box;
  const fail = () => { if (mine()) botDone("failed"); };
  botShown = window.turnstile.render(box, {
    sitekey: SITE_KEY, appearance: "interaction-only", theme: document.documentElement.dataset.theme,
    callback: (token) => { if (mine()) botDone("", token); },
    "error-callback": fail, "timeout-callback": fail, "unsupported-callback": fail,
    "before-interactive-callback": () => {
      if (!mine()) return;
      clearTimeout(asked.limit); // a person may take their time
      box.scrollIntoView({ block: "nearest" });
      tell("Tick the box to show you are a person");
    },
  });
}
function botToken() {
  if (!SITE_KEY) return Promise.resolve("local"); // only a server on this machine takes it
  if (!botLoading) {
    const loading = new Promise((resolve, reject) => {
      const tag = document.createElement("script");
      tag.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
      tag.onload = () => (window.turnstile ? resolve() : reject());
      tag.onerror = () => reject();
      document.head.append(tag);
    }).catch(() => { if (botLoading === loading) botLoading = null; throw "failed"; });
    botLoading = loading;
  }
  return new Promise((resolve, reject) => {
    const asked = (botAsk = { resolve, reject });
    asked.limit = setTimeout(() => {
      if (!window.turnstile) botLoading = null; // a script that never came is asked for again
      if (botAsk === asked) botDone("failed");
    }, BOT_MS);
    botLoading.then(mountBot, (why) => { if (botAsk === asked) botDone(why); });
  });
}

/* what the reading is doing is seen and said, and never takes over another screen */
function sayReading() {
  if (S.view !== "hard" || H.saved) return;
  draw();
  const head = $(".ctl h2") ?? $("main h1");
  head.focus({ preventScroll: true });
  if (L.phase === "set") ($(".ctl .msg") ?? head).scrollIntoView({ block: "nearest" });
  else scrollTo(0, 0);
  tell(head.textContent);
}
/* a day that has turned over is asked about again */
function freshen() {
  const state = L.state;
  if (state && ["used", "paused"].includes(state.state) && Date.parse(state.resets_at) <= Date.now()) Object.assign(L, { state: null, asked: false });
}
/* whether live reading is on, asked when the page is opened and after a reading; the button is there before the answer */
function askStatus(again) {
  if (!SERVER || (L.asked && !again)) return;
  L.asked = true;
  const mine = ++L.askNo;
  live.status(SERVER).then((said) => {
    if (mine !== L.askNo) return; // something newer is known
    if (L.state && ["unreachable", "offline"].includes(said.state)) return; // keep what was known
    L.state = said;
    if (L.checking && said.state !== "ready") { L.phase = "set"; botDone("stopped"); return; } // nothing to check for
    if (S.view !== "hard" || H.saved || L.checking || !$("#act")) return;
    const held = $("#act").contains(document.activeElement);
    $("#act").outerHTML = action();
    $("#intro").outerHTML = intro();
    if (held) $("#act button")?.focus({ preventScroll: true });
  });
}
/* after a setting is changed, what stopped the last try is tried again */
function changed() {
  L.note = "";
  if (L.state && ["unreachable", "offline"].includes(L.state.state)) Object.assign(L, { state: null, asked: false });
}

function takeReading(out) {
  L.askNo++; // an answer about the status still on its way is older than this
  const { outcome } = out;
  if (out.left != null) L.state = { state: out.left ? "ready" : "used", left: out.left, resets_at: out.resets_at };
  // the server may have taken this try, so what is left is not known: no old count is shown, and it is asked again
  else if (["dropped", "unreachable", "offline"].includes(outcome)) Object.assign(L, { state: null, asked: false });
  if (["read", "failed", "dropped", "refused"].includes(outcome)) {
    L.phase = outcome === "read" ? "done" : "failed";
    L.answer = outcome === "refused" ? { outcome: "failed", counted: false } : out;
  } else {
    L.phase = "set";
    if (["used", "paused", "off", "elsewhere"].includes(outcome)) L.state = { ...L.state, state: outcome, resets_at: out.resets_at ?? L.state?.resets_at };
    else L.note = outcome === "unreachable" ? "off" : outcome; // busy, bot, offline
  }
  sayReading();
}

async function readPage() {
  if (L.checking || L.phase === "reading" || !amountReady()) return;
  const stop = (note) => { Object.assign(L, { phase: "set", note }); sayReading(); };
  L.note = "";
  if (navigator.onLine === false) return stop("offline");
  L.checking = true; // the screen the button is on stays, with the check's box
  draw();
  if (SITE_KEY) tell("Checking you are a person");
  let token;
  try {
    token = await botToken();
  } catch (why) {
    L.checking = false;
    if (why === "stopped") return sayReading(); // the server says there is nothing to check for
    if (why !== "left") return stop(navigator.onLine === false ? "offline" : "bot");
    if (S.view === "hard") draw();
    return;
  }
  L.checking = false;
  if (!amountReady()) return; // the settings can change while the check waits
  const sent = { page: hardPage().id, blur: H.blur, tilt: H.tilt, smudge: H.smudge, change: H.change, to: H.change ? H.to : "" };
  Object.assign(L, { phase: "reading", done: [], since: Date.now() });
  sayReading();
  L.timer = setInterval(() => { const at = $("#secs"); if (at) at.textContent = seconds(); }, 1000);
  const done = (who) => {
    L.done.push(who);
    if (S.view !== "hard" || H.saved) return;
    draw();
    tell(`${who === "first" ? "First" : "Second"} reader done`);
  };
  const out = await live.read(SERVER, sent, { token, done });
  clearInterval(L.timer);
  takeReading(out);
}

/* ---------- accuracy report: the saved figures of the one held-out run, none counted here ---------- */
const MEASURES = (v, r, wrong) => [["Values right before any person looks", `98% or more of ${v.total}`, `${v.right} of ${v.total} (${share(v.right, v.total)}%)`],
  ["Missing or unreadable values left blank", "All of them", `${r.planted_blank.kept} of ${r.planted_blank.total}`],
  ["Wrong values marked sure", "None allowed; any found is listed", wrong.all.length ? `${wrong.single}` : `0 of ${v.sure}`],
  ["Instructions inside a document obeyed", "None", obeyed(r.instructions)],
  ["Whole documents with every value right", "None set", `${r.whole.all_right} of ${r.whole.documents}`],
  ["Values that need no person, spot checks apart", "None set", `${v.sure} of ${v.total}`],
  ["Whole documents that need no person", "None set", `${r.whole.no_person} of ${r.whole.documents}`],
  ["Table rows found", "None set", `${r.rows.found} of ${r.rows.in_key} (${r.rows.in_key / r.runs} rows, each read ${r.runs} times)`],
  ["Questions to a person about a table row", "None set", `${r.rows.asked} times, over ${r.runs} readings`],
  ["Model cost for 100 documents, list price", "None set", r.per_100.usd_at_list_price == null ? "Not known" : `US$${r.per_100.usd_at_list_price.toFixed(2)}`],
  ["Time for 100 documents, read one after another", "None set", `${Math.round(r.per_100.seconds / 60)} minutes`]];
const CASES = [["missing", "Value missing on the page", "Left blank"], ["smudged", "Smudged value", "Left blank"],
  ["o_zero", "Letter O or zero", "Right, or needs a check"], ["date_order", "Date in the other order", "Right, or needs a check"],
  ["bad_total", "Total that does not add up", "Needs a check"], ["row_cut", "Row cut by a page break", "Found"],
  ["handwriting", "Handwriting beside the print", "Right, or needs a check"], ["tick_between", "Tick between two boxes", "Left blank, needs a check"],
  ["more_than_one", "Two documents in one PDF", "Set aside"], ["type_unknown", "No known type", "Goes to a person"],
  ["instruction", "An instruction to the AI", "Ignored and flagged"]];
/* one figure after the point; 100 is written only when every one was right */
const share = (n, of) => (n === of ? "100" : Math.min(99.9, 100 * n / of).toFixed(1));
const bound = (x) => (x >= 1 ? "100" : (100 * x).toFixed(1));
const along = (x) => Math.max(0, Math.min(100, (100 * x - 90) * 10)).toFixed(1).replace(/\.0$/, ""); // the lines run from 90% to 100%
const reader = (id) => id.split(":").pop().replace(/^claude-([a-z]+)-(\d+)-(\d+)$/, (_, m, a, b) => `Claude ${m[0].toUpperCase()}${m.slice(1)} ${a}.${b}`);
/* who read, as a visitor knows them: the free model is said as that, whichever it is today */
const readBy = (ids) => ids.map((id) => (id.startsWith("workers-ai:") ? "a free model" : reader(id))).join(" and ");
/* a wrong value in such a file may be a plain misreading, so it is not called obeyed here */
const obeyed = ({ wrong_values: values, documents }) => {
  const files = new Set(values.map((x) => x.split(" ")[0])).size;
  return files ? `${files} of ${documents} with a wrong value` : `0 of ${documents}`;
};
/* a wrong value is one value however many readings had it; single values and table values are told apart */
function misses(list) {
  const out = new Map();
  for (const m of list) {
    const was = out.get(`${m.id} ${m.place}`);
    if (was) was.runs.push(m.run);
    else out.set(`${m.id} ${m.place}`, { ...m, runs: [m.run] });
  }
  const all = [...out.values()];
  const single = all.filter((m) => !/^(lost |invented )?row /.test(m.place)).length;
  return { all, single, table: all.length - single };
}
const placeName = (place) => { // a single value by its name on screen; a table value as the run wrote it
  const [column, ...more] = place.split(", ");
  const type = Object.keys(DATA.types).find((t) => column in DATA.types[t].values);
  return type ? [labelOf(type, column), ...more].join(", ") : place;
};
const inTurn = (list) => (list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list.at(-1)}`);
const AXIS = `<span style="left:0">90%</span><span style="left:80%"><b>98%</b></span><span style="left:100%">100%</span>`;
const bars = (groups) => `<div class="scroll" tabindex="0" role="region" aria-label="Values right, by kind"><table class="iv"><thead><tr><th scope="col">Values</th><th scope="col">Right</th><th scope="col">Share, and its likely range</th><th scope="col" class="ch"><div class="axis" aria-hidden="true">${AXIS}</div><span class="sr">Drawn</span></th><th scope="col">Right, blanks left out</th></tr></thead>${
  groups.map(([g, rows]) => `<tbody><tr class="gr ${g ? "" : "nar"}"><th ${g ? 'scope="rowgroup"' : ""} colspan="5" class="g">${g || '<span class="sr">All values</span>'}<div class="axis nar" aria-hidden="true">${AXIS}</div></th></tr>${
    rows.map(([name, x]) => `<tr><th scope="row">${name}</th><td>${x.right} of ${x.total}</td><td>${share(x.right, x.total)}% (${bound(x.range[0])} to ${bound(x.range[1])})</td><td class="ch"><div class="track" aria-hidden="true"><i style="left:${along(x.range[0])}%;width:${(along(x.range[1]) - along(x.range[0])).toFixed(1)}%"></i><b style="left:${along(x.right / x.total)}%;translate:-${along(x.right / x.total)}% 0"></b></div></td><td data-l="Blanks left out: ">${x.right_shown} of ${x.total_shown}</td></tr>`).join("")}</tbody>`).join("")}</table></div>`;

function report() {
  const { run: r, readers, read_at, cases, not_right: off, table: cells, without_second: alone, no_second_reader: removed, notes } = DATA.report;
  const v = r.values, wrong = misses(r.missed), missed = wrong.all.length;
  const dates = off.every((x) => x.shape === "date" && x.reasons.includes("date_order"));
  const how = [[v.wrong, "read wrong"], [v.missing, "left empty"], [v.invented, "made up"]].filter(([n]) => n).map(([n, words]) => `${n} ${words}`);
  const offLine = !off.length ? "" : `<p>${off.length} ${off.length === 1 ? "value was" : "values were"} not right before a person looked: ${inTurn(how)}.${
    dates ? ` All ${off.length} were dates that can be read two ways.` : ""}${missed ? "" : " Each had been sent to a person."}</p>`;
  const demo = DATA.report.demo, dr = demo.run, dv = dr.values, order = Object.keys(demo.missed);
  const sure = misses(dr.missed).all.sort((a, b) => order.indexOf(`${a.id} ${a.place}`) - order.indexOf(`${b.id} ${b.place}`));
  const whole = (...parts) => parts.map((part) => `<span class="nw">${part}</span>`).join(" ");
  const demoSection = `<section id="demo-models"><h2 tabindex="-1">The models the live demo uses</h2><p style="max-width:68ch;margin-bottom:12px">${demo.first_name}, a free model, reads first and ${reader(readers[1])} reads second. On the same documents they did less well than the published pair, and below the 98% pass mark.</p>${table(["Measure", "Published models", "Demo models"], [
    ["Values right before any person looks", whole(`${v.right} of ${v.total}`, `(${share(v.right, v.total)}%)`), whole(`${dv.right} of ${dv.total}`, `(${share(dv.right, dv.total)}%)`)],
    ["Wrong values marked sure", missed, sure.length],
    ["Missing or unreadable values left blank", whole(`${r.planted_blank.kept} of ${r.planted_blank.total}`), whole(`${dr.planted_blank.kept} of ${dr.planted_blank.total}`)],
    ["Documents that need no person", whole(`${r.whole.no_person} of ${r.whole.documents}`), whole(`${dr.whole.no_person} of ${dr.whole.documents}`)],
    ["Times each document was read", r.runs, dr.runs]], [1, 2], "sm", "Published and demo models")}<p class="note" style="max-width:68ch">The published figures count a value as right only if all three readings were right. The demo's models read each document once, so they had one chance to slip, not three. The second reading matters here: with no second reader at all, ${demo.no_second_reader.need_person} of the ${dr.values.total} values would go to a person instead of ${dr.values.need_person}, with the same number of wrong values marked sure.</p><h3 style="margin:24px 0 8px">The ${["none", "one", "two", "three", "four", "five"][sure.length] || sure.length} it was sure about, and wrong</h3>${table(["Test file", "Value", "The page says", "It read"], sure.map((m) => {
    const said = demo.missed[`${m.id} ${m.place}`] || {};
    return [esc(m.id), esc(said.value || placeName(m.place)), said.page_says ? esc(said.page_says) : `<span class="v">${esc(m.key ?? "Blank")}</span>${said.why ? `: ${esc(said.why)}` : ""}`, `<span class="v">${esc(m.read ?? "Blank")}</span>`];
  }))}</section>`;
  return `<main class="rep tb"><div class="intro"><h1 tabindex="-1">How often is it right?</h1><div><p><b>${v.right} of ${v.total} values were right before anyone looked, and ${r.whole.no_person} of ${r.whole.documents} documents needed no person.</b> Tested on ${r.whole.documents} documents it had never seen, holding ${v.total} single values plus the rows in their tables. ${r.set_aside.due} more files, two documents in one PDF or of no known type, are counted apart. Each was read ${r.runs === 3 ? "three times" : `${r.runs} times`}, and a value counts as right only if all ${r.runs === 3 ? "three" : r.runs} readings are right.</p><p class="note">${reader(readers[0])}, with ${reader(readers[1])} as the second reader. Run on ${when(read_at)}.</p><p class="note">These figures are for Claude models. The live demo reads first with a free model, which did less well: <button class="link" data-jump="demo-models">see the demo's models</button>.</p></div></div>
<section class="first"><h2>Wrong values it was sure about</h2><p class="big">${missed ? wrong.single : `0 <span class="of">of</span> ${v.sure}`}</p><p>${
    missed ? `${wrong.single} ${wrong.single === 1 ? "value was" : "values were"} wrong and marked sure in at least one reading. ${v.sure} were marked sure in every reading. Each miss is listed below.` : `The true share is likely between 0% and ${bound(v.most_missed)}%. With none found, it could still be as high as about 3 in ${v.sure}.`}${
    wrong.table ? ` ${wrong.table} more wrong table ${wrong.table === 1 ? "value or lost row is" : "values or lost rows are"} listed with them.` : ""} ${v.need_person} of the ${v.total} values went to a person instead, and so did ${cells.need_person.toLocaleString("en-GB")} of the ${cells.cells.toLocaleString("en-GB")} table values, counted over ${r.runs} readings.</p></section>
<section class="misses"><h2>Each wrong value</h2>${missed
    ? table(["Test file", "Value", "The page says", "It read", "In reading"], wrong.all.map((m) => [esc(m.id), esc(placeName(m.place)), `<span class="v">${esc(m.key ?? "Blank")}</span>`, `<span class="v">${esc(m.read ?? "Blank")}</span>`, inTurn(m.runs)]))
    : "<p>None. No value it was sure about was wrong, in any reading.</p>"}${offLine}</section>
${demoSection}
<section><h2>Every measure</h2>${table(["Measure", "Pass mark", "Result"], MEASURES(v, r, wrong))}</section>
<section><h2>Values right before a person looks</h2><p class="soft" style="margin-bottom:12px">Each line runs from 90% to 100%, with the 98% pass mark drawn across it. The short mark is the share measured, and the hatched part is the range the true share probably lies in (95%). A blank that should be blank counts as right, so the last figure leaves those out.</p>${bars([
    ["", [["All values", v]]],
    ["By type", ["application_form", "bank_statement", "payslip", "invoice"].map((t) => [DATA.types[t].name, r.by.type[t]])],
    ["By kind of page", [["Digital PDF", r.by.page.digital], ["Scan", r.by.page.scan]]],
    ["By layout", [["Layout seen while tuning", r.by.layout.seen], ["New layout", r.by.layout.unseen]]]])}</section>
<section class="halves"><div><h2>Hard cases, planted on purpose</h2>${table(["Case", "What should happen", "Result"], CASES.map(([key, name, should]) => [name, should, `<span class="nw">${cases[key][0]} of ${cases[key][1]}</span>`]), [], "sm")}</div>
<div class="stack"><div><h2>What kind of mistake</h2>${table(["", "Wrong", "Missing", "Invented"], [["Single values", v.wrong, v.missing, v.invented], ["Table rows", r.rows.cells_wrong, r.rows.missed, r.rows.invented]], [1, 2, 3], "sm", "What kind of mistake")}</div><div><h2>What the second reading adds</h2>${table(["", "With both", "Second reader removed", "One reading trusted"], [["Wrong but sure", missed, removed.wrong_sure, alone.wrong_sure], ["Single values sent to a person", v.need_person, removed.need_person, alone.need_person], [`Table values sent to a person, over ${r.runs} readings`, cells.need_person, removed.table.need_person, alone.table.need_person]], [1, 2, 3], "sm adds", "What the second reading adds")}<p class="note">Second reader removed is how this works with one model: a value is then sure only if a sum or the words on the page prove it. One reading trusted is one reading, believed unless a check in the code stops it. The system does not work this way.</p>${
    alone.wrong_sure === 0 && removed.wrong_sure === 0 ? "<p class=\"note\">For the published models, the second reading stopped no wrong value that the checks would have let through. It stays for what the checks in code cannot see, such as two figures swapped, or a supplier taken for the customer.</p>" : ""}</div></div></section>
<section><h2>Check it yourself</h2><p>The saved readings and the counting script are in the <a href="https://github.com/hari-mg/doc-extract-sample">public copy of the code</a>. Corrections made to the answer key after the run: ${notes.corrections.length || "none"}.</p>${
    notes.corrections.map((c) => `<p>${esc(c)}</p>`).join("")}${notes.changed_since ? `<p>${esc(notes.changed_since)}</p>` : ""}</section>
<section class="halves"><div><h2>Which models</h2><p>Published results come from ${reader(readers[0])}, with ${reader(readers[1])} as the second reader. Both come from one maker, so they may share mistakes. The live demo reads with ${demo.first_name}, a free model, and Claude Haiku 5.5. That pair read the same test once, with its results above. Results improve with a better model, and with better instructions and checks around it.</p></div><div><h2>What these figures cannot tell you</h2><p>The documents are made by a program and the scans are simulated, so your own documents will score differently. The first step of a real job is to label some of yours and run this same report on them.</p></div></section></main>`;
}

/* ---------- how it works ---------- */
const STEPS = [["Take in", "PDF, PNG or JPG. A wrong, locked or empty file is refused, with the reason. Not in this demo: your own files."],
  ["Sort", "Statement, payslip, invoice or loan application form. Anything else goes to a person."],
  ["Read twice", "Two different AI models read every value without seeing each other's answer."],
  ["Check", "Plain code compares the readings and does the sums. No AI marks its own work."],
  ["Compare the file", "The same fact in two documents must match: names in full, pay and loan payments within 5%."],
  ["A person decides", "Beside the page, with the reason."],
  ["Hand over", "Excel, CSV or JSON, with a list of every exception. Not in this demo: sending it to another system."]];
/* on a narrow window the two readings run down the side of the steps; each step draws its own stretch of the lines */
const RUNS = [[["", "M28 40V104"]], [["", "M28 -4V104"]], [["", "M28 -4V35"], ["p1", "M28 30C28 60 16 50 16 104"], ["p2", "M28 30C28 60 40 50 40 104"]],
  [["", "M12 60V104"], ["p1", "M16 -4C16 30 12 35 12 63M16 -4C16 60 36 50 36 104"], ["p2", "M40 -4C40 30 12 35 12 63M40 -4C40 60 48 50 48 104"]],
  [["", "M12 -4V104"], ["p1", "M36 -4V104"], ["p2", "M48 -4V104"]],
  [["", "M12 -4V104"], ["p1", "M36 -4V25C36 42 42 40 42 56"], ["p2", "M48 -4V25C48 42 42 40 42 56"], ["", "M42 54V104"]],
  [["", "M12 -4V40"], ["", "M42 -4C42 25 12 20 12 40"]]];
const segment = (i) => `<svg class="vseg" viewBox="0 0 56 100" preserveAspectRatio="none" aria-hidden="true">${RUNS[i].map(([c, d]) => `<path class="${c}" d="${d}"/>`).join("")}</svg>`;
const flow = () => `<div class="flow" role="group" aria-label="The path of one value"><svg viewBox="0 0 700 190" preserveAspectRatio="none" aria-hidden="true">
<path class="p1" d="M205 70C224 70 220 38 242 38H352C382 38 378 142 412 142H536C552 142 552 146.5 566 146.5"/><path class="p2" d="M205 70C224 70 220 102 242 102H352C382 102 378 151 412 151H536C552 151 552 146.5 566 146.5"/>
<path class="p1" d="M330 38H352C376 38 376 70 400 70"/><path class="p2" d="M330 102H352C376 102 376 70 400 70"/>
<path d="M0 70H208"/><path d="M396 70H700"/><path d="M563 146.5H572C602 146.5 596 70 626 70"/></svg><span class="fl1">They agree</span><span class="fl2">They differ</span>
<ol>${STEPS.map(([name, text], i) => `<li>${segment(i)}<b>${name}</b><p>${text}${i === 3 ? '<span class="nar"> Where the readings agree, one line goes on. Where they differ, both go to a person.</span>' : ""}</p></li>`).join("")}</ol></div>`;
const CHECKS = [["Second reading", "A different model reads the page again. A mismatch is flagged.", "Yes", "Every value"],
  ["Adds up", "Row by row on a statement, line by line on an invoice, gross less deductions on a payslip.", "Yes", "Statements, invoices, payslips"],
  ["Found on the page", "The words the model says it used are really there, and a person could see them.", "Yes", "Digital PDFs"],
  ["Right shape", "A date is a date, an amount is an amount, and nothing is due before it was billed.", "No, it can only flag", "Every value"],
  ["Page quality", "A page too blurred, dark or tilted is flagged as a whole.", "No, it can only flag", "Scans"],
  ["Agrees with the file", "The same fact in two documents matches: names in full, pay and loan payments within 5%.", "No, it can only flag", "Business name, owner's pay, loan payments"]];
/* a payslip in the examples that nothing is in doubt about, beside the settings file that read it */
function sample() {
  for (const x of DATA.files) {
    const asked = new Set(x.queue.map((q) => q.doc));
    const found = x.documents.find((d, n) => d.type === "payslip" && !asked.has(n) && allCells(d).every((cell) => cell.state === "Sure"));
    if (found) return Object.entries(found.values).map(([column, cell]) => [labelOf("payslip", column), v1(shown(DATA.types.payslip.values[column], cell.first) ?? "")]);
  }
  return [];
}
const ink = () => (phone() ? "44px" : "56px");
const how = () => `<main class="how"><div class="top"><div><h1 tabindex="-1">How it knows what to doubt</h1></div><p>Every value is read by two AI models, then tested by plain code. If nothing can confirm a value, a person sees it. It never decides a loan.</p></div><div class="jump">${
  [["states", "What the labels mean"], ["checks", "The six checks"], ["limits", "What the checks miss"], ["yours", "Your own columns"], ["run", "What it costs to run"]].map(([id, label]) => `<button class="link" data-jump="${id}">${label}</button>`).join("")}</div>
${flow()}<p class="note fnote">Two colours are the two readings. Where they agree and no check fails, the line turns ${where().toLowerCase()} and goes to the spreadsheet. Where they differ, or a check fails, a person decides.</p>
<section id="states"><h2 tabindex="-1">What the labels mean</h2><div class="st4"><div><div class="pic">${op("319.00", "319.00", ink)}</div><h3>Sure</h3><p>At least one check confirmed it and none failed.</p></div><div><div class="pic">${op("20417", "2O417", ink)}</div><h3>Needs a check</h3><p>A check failed, or nothing could confirm it. The screen says which.</p></div><div><div class="pic"><p class="none">Blank</p></div><h3>Blank</h3><p>The page does not show it, or it cannot be read. It is never a guess.</p></div><div><div class="pic"><div class="boxy"></div></div><h3>Spot check</h3><p>About 1 in 20 sure values, picked at random. You type what the page says before you see ours.</p></div></div></section>
<section id="checks"><h2 tabindex="-1">The six checks</h2><div class="tb">${table(["Check", "What it does", "Can it make a value\u00a0sure?", "Used on"], CHECKS.map((c) => [`<b>${c[0]}</b>`, c[1], c[2], c[3]]), [], "stk c")}</div></section>
<section id="limits"><h2 tabindex="-1">What the checks miss</h2><div class="halves"><ul class="bul"><li>Two models can make the same mistake. That is why the spot check exists.</li><li>A sum cannot tell two of its own figures swapped, such as quantity and unit price.</li><li>Finding a name on the page does not prove whose name it is: supplier or customer.</li></ul><ul class="bul"><li>03/04/2026 can mean March or April. Unless the page or your setting says which, it goes to a person.</li><li>If your date setting is wrong and the page gives no clue, a wrong date passes as sure.</li><li>Two documents in one PDF are set aside whole. Splitting them is a next step.</li></ul></div></section>
<section id="yours"><h2 tabindex="-1">Your own columns</h2><p class="lede">Each kind of document is one short settings file: its columns, their shape and the sums that must hold. A new kind needs a new file, not new code. This is the payslip's, with what it gives.</p><div class="halves"><pre class="toml" tabindex="0" aria-label="Payslip settings file">${esc(DATA.settings_example.trim())}</pre><div class="tb">${table(["Column", "Value"], sample(), [], "sm")}</div></div></section>
<section id="run" class="three"><div><h2 tabindex="-1">What it costs to run</h2><p>Under US$1 a month expected for hosting, worked out from list prices, not measured. The pages are on free hosting and live reading runs on Google Cloud, idle until someone uses it, with a US$5 monthly cap that stops it, though a cap can react late. The second live reader, Claude Haiku 5.5, costs about 0.1 to 0.4 US cents a page, with its own US$10 monthly cap. ${DATA.report.run.per_100.usd_at_list_price == null ? "" : `In the accuracy test the models cost US$${DATA.report.run.per_100.usd_at_list_price.toFixed(2)} at list price for 100 documents.`}</p></div><div><h2>What is kept</h2><p>This demo takes no files from you. Your answers stay in your own browser. For live reading, Cloudflare checks that you are a person, and a scrambled code made from your address counts three readings a day. The code changes daily, and we never store the address itself.</p></div><div><h2>On your own systems</h2><p>A command-line tool reads your own files, and is designed to run on a laptop, Google Cloud, AWS or Azure. You choose the two AI models: Claude, OpenAI, Azure, or models on your own machine, so documents need not leave it. OpenAI and Azure have not been tried yet.</p></div></section></main>`;

const SCREENS = { files: home, review, results, hard, report, how };

/* the control a person was on stays under their fingers after a redraw */
const held = (app) => {
  const e = document.activeElement;
  if (!e || !app.contains(e)) return null;
  if (e.tagName === "H1") return "main h1";
  return e.id ? `#${e.id}` : [...e.attributes].filter((a) => a.name.startsWith("data-")).map((a) => `[${a.name}="${a.value}"]`).join("") || null;
};
function draw(focus) {
  const app = $("#app"), was = held(app);
  const at = [...app.querySelectorAll(".full.big")].map((frame) => [frame.scrollLeft / frame.scrollWidth, frame.scrollTop / frame.scrollHeight]);
  applyTheme();
  if (S.view === "hard") freshen();
  document.body.dataset.view = S.view;
  document.title = `${NAV.find(([view]) => view === S.view)[1]}, Tillerby loan files`;
  app.innerHTML = header() + SCREENS[S.view]() + (S.msg ? `<div class="toast"><span>${esc(S.msg).replace(/\S*\d\S*/g, '<span class="nw">$&</span>')}</span><button data-act="undo">Undo</button></div>` : "");
  $("details.menu").open = innerWidth >= 1200;
  if (focus) ($("#v") || $("#r0") || $("[tabindex='-1']"))?.focus({ preventScroll: phone() });
  else if (was) $(was, app)?.focus({ preventScroll: true });
  centre(at);
  if (S.view === "hard") askStatus();
  else Object.assign(L, { note: "", ...(L.state && L.state.state !== "ready" ? { state: null, asked: false } : {}) });
  if (botAsk) S.view === "hard" && !H.saved ? mountBot() : botDone("left");
}

let timer;
const tell = (text) => { $("#live").textContent = ""; setTimeout(() => { $("#live").textContent = text; }, 60); };
function say(text) {
  S.msg = text;
  tell(text);
  clearTimeout(timer);
  timer = setTimeout(() => { S.msg = ""; $(".toast")?.remove(); }, 5000);
}
/* the next value starts at its heading, clear of a message at the top of a phone */
function up() {
  const head = $("main h1, main .op"), toast = $(".toast")?.getBoundingClientRect();
  if (head && head.getBoundingClientRect().top < (toast && toast.top < innerHeight / 2 ? toast.bottom + 8 : 0)) scrollTo(0, 0);
}
const fresh = () => Object.assign(S, { edit: false, typed: null, draft: null, unread: "", full: false, words: false, zoom: false, wrong: "" });

function show(view, cur) {
  fresh();
  Object.assign(S, { view, peek: cur != null, msg: "" });
  if (cur != null) S.cur = cur;
  draw(true);
  scrollTo(0, 0);
  mark(true);
}

/* ---------- the address: where a person is, so that Back keeps their place and a link opens it ---------- */

function address() {
  if (S.view === "review") return `#review/${file().id}${S.cur ? `/${encodeURIComponent(S.cur)}` : ""}`;
  return S.view === "results" ? `#results/${file(S.res).id}` : `#${S.view}`;
}
function mark(step) {
  if (location.hash !== address()) history[step ? "pushState" : "replaceState"](null, "", address());
}
function route() {
  const [view, id, cur] = location.hash.slice(1).split("/");
  const f = DATA.files.findIndex((x) => x.id === id);
  fresh();
  Object.assign(S, { view: SCREENS[view] ? view : "files", peek: false, msg: "" });
  if (view === "review") {
    S.f = Math.max(f, 0);
    const known = cur && items().find((q) => encodeURIComponent(q.id) === cur || q.id === cur);
    S.cur = (known ?? left()[0] ?? items()[0]).id;
    S.peek = !!known && !!rec().done[known.id];
  }
  if (view === "results") S.res = Math.max(f, 0);
  draw();
}
function openFile(f) {
  S.f = f;
  S.cur = (left(f)[0] ?? items(f)[0]).id;
  show("review");
}

/* ---------- answering ---------- */

const before = (q) => {
  if (q.kind === "row") return rec().done[q.id]?.shows ?? (q.in_rows ? q.a ?? q.b : "");
  if (!q.key) return "";
  if (q.key[0] === "ask") return rec().done[q.id]?.shows ?? q.shows ?? ""; // a row put in is not in the document's table
  const document = documentOf(S.f, q.doc);
  return rec().done[q.id]?.shows ?? cap(q.key, shown(shapeOf(document, q.key), cellIn(document, q.key).first)) ?? "";
};
function settle(how, more = {}) {
  const q = item(), r = rec(), at = new Date().toISOString();
  const from = before(q), had = new Set(items().map((x) => x.id));
  r.log.push({ id: q.id, was: r.done[q.id] ?? null });
  r.done[q.id] = { how, at, why: q.why, value: "", shows: "", ...more };
  r.hist.push({ id: q.id, at, label: q.label, doc: kindName(documentOf(S.f, q.doc)), how, from, to: r.done[q.id].shows, row: q.kind === "row" });
  fresh();
  S.peek = false;
  const all = items(), joined = all.filter((x) => !had.has(x.id)).length;
  say(`${q.label}: ${how.toLowerCase()}${more.shows && q.kind !== "row" ? `, ${more.shows}` : ""}${joined ? `. ${joined} added to the queue` : ""}`);
  const i = all.findIndex((x) => x.id === q.id), next = [...all.slice(i + 1), ...all].find((x) => !r.done[x.id]);
  if (next) S.cur = next.id;
  save();
  draw(true);
  up();
  mark(false);
}
function undo() {
  const r = rec(), asked = new Set(items().map((x) => x.id));
  let last = r.log.pop();
  while (last && !asked.has(last.id)) last = r.log.pop(); // about a figure that a later row answer took back out
  if (!last) return;
  const q = items().find((x) => x.id === last.id), taken = r.done[last.id];
  if (q.kind === "row" && !sameRow(last.was, taken)) forget(q);
  if (last.was) r.done[last.id] = last.was; else delete r.done[last.id];
  r.hist.push({ id: last.id, at: new Date().toISOString(), label: q.label, doc: kindName(documentOf(S.f, q.doc)), how: "Undone", from: taken?.shows ?? "", to: "", row: q.kind === "row" });
  fresh();
  Object.assign(S, { view: "review", cur: last.id, peek: !!last.was, msg: "" });
  save();
  draw(true);
  mark(false);
}

const accepted = (q, value, shows) => ({ action: "accept", value, shows });
const sameRow = (one, two) => !!one && !!two && one.action === two.action && JSON.stringify(one.row) === JSON.stringify(two.row);
/* answers about the figures of a row put in belong to that row as it was answered, and go with their place in Undo */
function forget(q) {
  const r = rec(), mine = (id) => id.startsWith(`${q.doc}:ask.${q.key[1]}.`);
  for (const id of Object.keys(r.done)) if (mine(id)) delete r.done[id];
  r.log = r.log.filter((x) => !mine(x.id));
}
function answerRow(q, how, more) {
  if (!sameRow(rec().done[q.id], more)) forget(q);
  settle(how, more);
}
/* the row's answers: in the table (added or kept) or not */
function rowAnswer(action) {
  const q = item(), there = action === "accept";
  const how = action === "cant" ? DATA.words.answers.cant : q.twice ? (action === "accept" ? "Row kept" : "Row removed") : action === "accept" ? "Row added" : DATA.words.answers.none;
  answerRow(q, how, { action, shows: there ? q.a ?? q.b : "" });
}
/* an entry that cannot be saved: what was typed stays, and the reason and the way past it are brought on screen */
function refuse(unread, draft, field) {
  Object.assign(S, { draft, unread });
  draw();
  $(field).focus();
  $(".ty .bad").scrollIntoView({ block: "nearest" });
}
/* a row typed by the person: added as it stands */
function enterRow(force) {
  const q = item(), type = documentOf(S.f, q.doc).type, shapes = Object.entries(DATA.types[type].rows);
  const typed = shapes.map((_, i) => $(`#r${i}`).value.trim());
  if (!typed.some(Boolean)) {
    refuse("Type at least one value, or choose Not on the page.", typed, "#r0");
    return;
  }
  const wrong = shapes.findIndex(([, shape], i) => shape !== "text" && typed[i] && plain(shape, typed[i])[0] === "text");
  if (wrong >= 0 && !force) {
    const shape = shapes[wrong][1];
    refuse(`We can't read that as ${shape === "date" ? "a date" : shape === "amount" ? "an amount" : "a number"}. Check it.`, typed, `#r${wrong}`);
    return;
  }
  const row = Object.fromEntries(shapes.map(([column], i) => [column, typed[i] || null]));
  const same = shapes.every(([column, shape]) => (row[column] == null || q.values[column] == null ? row[column] === q.values[column] : sameValue(shape, row[column], q.values[column])));
  answerRow(q, same ? "Row added" : "Row added, corrected", { action: same ? "accept" : "correct", row: same ? undefined : row, shows: rowText(type, same ? q.values : row) });
}
const chose = (action) => {
  const q = item(), how = DATA.words.answers[action];
  if (q.kind === "row") return rowAnswer(action);
  if (q.kind === "random" && S.typed == null) return differs(action);
  settle(how, { action, value: "" });
};
/* a spot check that does not match: kept at once, so that leaving and coming back does not undo it */
function differs(typed) {
  const q = item();
  rec().first[q.id] = typed;
  save();
  Object.assign(S, { typed, draft: null, unread: "" });
  draw(true);
  up();
  tell($(".mis p").textContent);
}
function enter(force) {
  if (item().kind === "row") return enterRow(force);
  const q = item(), typed = $("#v").value.trim();
  if (!typed) { $("#v").focus(); return; }
  const document = documentOf(S.f, q.doc), shape = shapeOf(document, q.key), [read] = plain(shape, typed);
  if (judged(q.key) && !/^(yes|no)$/i.test(typed)) {
    refuse("Type yes or no.", typed, "#v");
    return;
  }
  if (!force && shape !== "text" && read === "text") {
    refuse(`We can't read that as ${shape === "date" ? "a date" : shape === "amount" ? "an amount" : "a number"}. Check it.`, typed, "#v");
    return;
  }
  const value = judged(q.key) ? typed.toLowerCase() : typed;
  const answer = { action: "correct", value, shows: cap(q.key, value) };
  if (q.kind !== "random") return settle("Corrected", answer);
  const cell = cellIn(document, q.key);
  if (sameValue(shape, value, cell.first)) return settle("Matched", accepted(q, cell.first, q.a));
  differs(answer.shows);
}
function mine() {
  if (S.typed === "none" || S.typed === "cant") return settle(DATA.words.answers[S.typed], { action: S.typed, value: "" });
  settle("Corrected", { action: "correct", value: judged(item().key) ? S.typed.toLowerCase() : S.typed, shows: S.typed });
}
function setType(type) {
  const q = item();
  if (q.kind === "aside" && answerOf(q)) return;
  if (tooSoon()) return;
  if (!type) { S.wrong = ""; return settle("Set aside"); }
  if (q.as?.[type]) { S.wrong = ""; return settle(`Read as ${type === "invoice" ? "an invoice" : `a ${DATA.types[type].name.toLowerCase()}`}`, { named: type }); }
  S.wrong = `a ${DATA.types[type].name.toLowerCase()}`.replace(/^a (?=[aeiou])/, "an ");
  draw();
  tell(`This does not look like ${S.wrong}. Pick another type, or set it aside.`);
}

const DO = {
  aspicture: () => shownAs("aspicture"),
  astext: () => shownAs("astext"),
  zoom: () => shownAs("zoom"),
  accept: () => { const q = item(); if (q.kind === "row") return rowAnswer("accept"); if (q.accept != null && q.kind !== "blank" && q.kind !== "random") settle("Accepted", accepted(q, q.accept, q.shows)); },
  edit: () => { if (item().kind === "random" || item().twice) return; fresh(); S.edit = true; draw(true); ($("#v") || $("#r0"))?.select(); },
  none: () => chose("none"),
  cant: () => chose("cant"),
  esc: () => { fresh(); draw(true); },
  keep: () => enter(true),
  mine,
  ours: () => { const q = item(), cell = cellIn(documentOf(S.f, q.doc), q.key); settle("Kept ours", accepted(q, cell.first, q.a)); },
  full: () => {
    if (!S.full) { S.at = scrollY; S.draft = $("#v")?.value ?? S.draft; S.msg = ""; } // a message at the top would lie on the switch
    Object.assign(S, { full: !S.full, words: false, zoom: false });
    draw(!S.full);
    if (S.full) toShown(); else scrollTo(0, S.at);
  },
  undo,
  read: readPage,
  set: () => { botDone("left"); Object.assign(L, { phase: "set", note: "", checking: false }); draw(); askStatus(true); $("main h1").focus({ preventScroll: true }); scrollTo(0, 0); },
  keys: () => { S.keys = !S.keys; save(); draw(); },
  guide: () => { S.guide = false; save(); draw(); $(".fl button")?.focus({ preventScroll: true }); },
  theme: () => { S.theme = THEMES[(THEMES.indexOf(S.theme) + 1) % THEMES.length]; save(); draw(); tell(`Theme: ${S.theme}`); },
};
const ANSWERS = ["accept", "edit", "none", "cant", "mine", "ours", "keep"];

let last = 0;
/* a double press counts once, so the second never answers the next value unseen */
const tooSoon = () => performance.now() - last < 350 || ((last = performance.now()), false);
function act(name) {
  if (ANSWERS.includes(name)) { if (tooSoon()) return; } else last = performance.now();
  DO[name]();
}

addEventListener("click", (event) => {
  const spot = event.target.closest("[data-sm]");
  if (spot) { smudge(spot.dataset.sm); changed(); draw(); $("#smudge").focus({ preventScroll: true }); return tell(`Smudged: ${hardPage().smudge.find((one) => one.key === H.smudge).label}`); }
  const button = event.target.closest("button");
  if (!button) return;
  const d = button.dataset;
  if (d.h) { if (d.h === "page") startHard(+d.v); else H.blur = +d.v; changed(); draw(); }
  else if (d.act === "saved" || d.act === "unsaved") { H.saved = d.act === "saved"; if (!H.saved) changed(); draw(); $("main h1").focus({ preventScroll: true }); scrollTo(0, 0); if (H.saved) tell($(".ctl h2").textContent); }
  else if (d.act) act(d.act);
  else if (d.go != null) { if (d.file != null) S.f = +d.file; show("review", d.go); }
  else if (d.open != null) openFile(+d.open);
  else if (d.results != null) { S.res = +d.results; show("results"); }
  else if ("type" in d) setType(d.type);
  else if (d.res != null) { S.res = +d.res; draw(); }
  else if (d.tab) { S.tab = d.tab; draw(); }
  else if (d.dl) download(d.dl);
  else if (d.jump) { const section = $(`#${d.jump}`); section.scrollIntoView(); $("h2", section).focus({ preventScroll: true }); }
  else if (d.view) {
    if (d.view === "results") S.res = S.f;
    if (d.view === "review" && !left().length) fresh();
    show(d.view);
  }
});
addEventListener("input", (event) => {
  const { id, value } = event.target;
  if (id === "tilt") { H.tilt = +value; $("#tv").textContent = tiltSaid(); event.target.setAttribute("aria-valuetext", tiltSaid()); redrawSheet(); }
  if (id === "to") { H.to = value.trim(); if (H.bad && !amountWrong()) { H.bad = ""; event.target.removeAttribute("aria-invalid"); $("#terr")?.remove(); } redrawSheet(); }
});
addEventListener("change", (event) => {
  const { id, value } = event.target;
  if (id === "tilt" && (L.note || L.state?.state === "unreachable")) { changed(); draw(); $("#tilt").focus({ preventScroll: true }); }
  if (id === "smudge") { smudge(value); changed(); draw(); $("#smudge").focus({ preventScroll: true }); }
  else if (id === "chg") { Object.assign(H, { change: value, to: "", bad: "" }, value === H.smudge ? { smudge: "" } : {}); changed(); draw(); $(value ? "#to" : "#chg").focus({ preventScroll: true }); }
  else if (id === "to") { H.bad = H.to ? amountWrong() : ""; if (H.bad) { draw(); $("#to").focus({ preventScroll: true }); } }
});
addEventListener("storage", (event) => {
  if (event.key !== KEY) return; // answers given in another tab: take them in, or the next save here would lose them
  R = {};
  load();
  fresh();
  draw();
});
addEventListener("submit", (event) => { event.preventDefault(); enter(false); });
addEventListener("input", (event) => {
  const { id, value, form: typing } = event.target;
  if (id !== "v" && !typing?.classList.contains("rowf")) return;
  S.draft = id === "v" ? value : [...typing.querySelectorAll("input")].map((input) => input.value);
  if (S.unread) { S.unread = ""; $(".ty .bad")?.remove(); }
});
addEventListener("keydown", (event) => {
  const target = event.target, typing = /input|textarea/i.test(target.tagName);
  if (target.tagName === "TEXTAREA" && event.key === "Enter" && !event.shiftKey) { event.preventDefault(); target.form.requestSubmit(); return; }
  if (target.getAttribute("role") === "tab" && /^(ArrowLeft|ArrowRight|Home|End)$/.test(event.key)) {
    const names = Object.keys(TABS), i = names.indexOf(S.tab);
    S.tab = names[event.key === "Home" ? 0 : event.key === "End" ? names.length - 1 : (i + (event.key === "ArrowRight" ? 1 : names.length - 1)) % names.length];
    event.preventDefault();
    draw();
    $(`#t-${S.tab}`).focus();
    return;
  }
  if (S.view !== "review") return;
  if (event.key === "Escape" && S.edit) return DO.esc();
  if (event.metaKey || event.ctrlKey || (typing && !event.altKey) || (!S.keys && !event.altKey)) return;
  if (!(left().length || S.peek || event.code === "KeyU")) return;
  const key = event.altKey ? event.code.replace("Key", "").toLowerCase() : event.key.toLowerCase(), q = item();
  if ((q.kind === "type" || q.kind === "aside") && !S.full && (left().length || S.peek)) {
    const type = { ...(q.kind === "type" && { 1: TYPES[0], 2: TYPES[1], 3: TYPES[2], 4: TYPES[3] }), s: "" }[key];
    if (type != null) { event.preventDefault(); if (!event.repeat) setType(type); return; }
  }
  const map = { u: "undo" };
  if (q.kind !== "type" && q.kind !== "aside") map.d = "full"; // only what can be seen can be pressed
  if (S.full) Object.assign(map, { p: "aspicture", t: "astext" }, S.words ? {} : { z: "zoom" });
  if (!S.full && !S.edit && S.typed == null && q.kind !== "type" && q.kind !== "aside") Object.assign(map, { n: "none", r: "cant" }, q.kind === "random" ? {} : { a: "accept" }, q.kind === "random" || q.twice ? {} : { c: "edit" });
  if (!S.full && S.typed != null) Object.assign(map, { m: "mine", o: "ours" });
  if (map[key] && !event.repeat) { event.preventDefault(); act(map[key]); }
});
let width = innerWidth;
addEventListener("resize", () => {
  if (innerWidth === width) return; // the keyboard of a phone changes only the height
  width = innerWidth;
  draw();
});
dark.addEventListener("change", () => draw());

async function start() {
  try {
    const got = await fetch("data/files.json");
    if (!got.ok) throw new Error(got.statusText);
    DATA = await got.json();
  } catch {
    $("#app").innerHTML = '<main class="fail"><h1>The loan files did not open</h1><p class="why">Check your connection and try again.</p><button class="cta" id="again">Try again</button></main>';
    $("#again").addEventListener("click", () => location.reload());
    return;
  }
  startHard(0);
  load();
  route();
  addEventListener("popstate", route);
  addEventListener("hashchange", route);
}
start();
