/* What a person's answer about a table row makes of the table, and which figures that leaves to be checked (SPEC
   section 5). The sums are doc_extract/sums.py again, over the table as answered; tests/test_rows.py holds the two
   together. */
import { plain, same } from "./export.js";

const PLACES = 12; // no figure here has more digits than this, so whole numbers hold every one exactly
const TEN = (n) => 10n ** BigInt(n);

function units(shape, value) {
  if (value == null) return null;
  const [kind, text] = plain(shape, value);
  if (kind !== "number") return null;
  const [, sign, whole, part = ""] = /^(-?)(\d+)(?:\.(\d+))?$/.exec(text);
  return BigInt(sign + whole + part.padEnd(PLACES, "0").slice(0, PLACES));
}
/* half a cent goes away from zero */
function toCents(number, places) {
  const step = TEN(places - 2), size = number < 0n ? -number : number;
  const cents = size / step + ((size % step) * 2n >= step ? 1n : 0n);
  return number < 0n ? -cents : cents;
}
const money = (number) => {
  const cents = toCents(number, PLACES), size = String(cents < 0n ? -cents : cents).padStart(3, "0");
  return `${cents < 0n ? "-" : ""}${size.slice(0, -2).replace(/\B(?=(\d{3})+$)/g, ",")}.${size.slice(-2)}`;
};

const parts = (rule, pattern) => pattern.exec(rule ?? "")?.slice(1);
const total = (list) => list.reduce((a, b) => a + b, 0n);

/* the figures the sums over the whole table flag, and those of a sum that a blank or unreadable figure stops */
export function failing(kind, values, rows) {
  const flagged = new Set(), unknown = new Set(), confirmed = new Set(), broken = new Map();
  const shape = (key) => (key.startsWith("values.") ? kind.values[key.slice(7)] : kind.rows[key.split(".")[2]]);
  const read = (key) => {
    const [part, a, b] = key.split(".");
    return units(shape(key), part === "values" ? values[a] : rows[+a]?.[b]);
  };
  for (const rule of kind.sums) {
    const each = parts(rule.each_row, /^(\w+) = (\w+) \* (\w+)$/);
    if (!each) continue;
    rows.forEach((_, n) => {
      const [sum, a, b] = each.map((column) => read(`rows.${n}.${column}`));
      if (sum == null || a == null || b == null) return;
      const product = toCents(a * b, 2 * PLACES) * TEN(PLACES - 2);
      if (product !== sum) broken.set(n, { column: each[0], product });
    });
  }
  const judge = (keys, holds, flag) => {
    const numbers = keys.map(read);
    if (numbers.includes(null)) return keys.forEach((key) => unknown.add(key));
    if (holds(numbers)) return keys.forEach((key) => confirmed.add(key));
    flag(numbers).forEach((key) => flagged.add(key));
  };
  for (const rule of kind.sums) {
    const table = parts(rule.table, /^(\w+) = sum\((\w+)\)$/), running = parts(rule.running, /^(\w+) = previous \+ (\w+)$/);
    if (table) {
      const [sum, column] = table, keys = [...rows.map((_, n) => `rows.${n}.${column}`), `values.${sum}`];
      judge(keys, (v) => total(v.slice(0, -1)) === v.at(-1), (v) => {
        // the broken lines, already flagged, explain the difference
        const explained = broken.size && total(v.slice(0, -1).map((x, n) => (broken.get(n)?.column === column ? broken.get(n).product : x))) === v.at(-1);
        return explained ? [] : keys;
      });
    } else if (running) {
      const [balance, amount] = running;
      rows.forEach((_, n) => {
        const keys = [n ? `rows.${n - 1}.${balance}` : `values.${rule.start}`, `rows.${n}.${amount}`, `rows.${n}.${balance}`];
        judge(keys, ([a, b, c]) => a + b === c, () => (n && confirmed.has(keys[0]) ? keys.slice(1) : keys));
      });
      const keys = [rows.length ? `rows.${rows.length - 1}.${balance}` : `values.${rule.start}`, `values.${rule.end}`];
      judge(keys, ([a, b]) => a === b, () => keys);
    }
  }
  return { flagged, unknown, broken };
}

const label = (kind, column) => (kind.labels?.[column] || (column[0].toUpperCase() + column.slice(1)).replaceAll("_", " ")).toLowerCase();

/* the sentence over a line that does not multiply out */
function lineSaid(kind, words, cells, { column, product }) {
  const [, a, b] = kind.sums.map((rule) => parts(rule.each_row, /^(\w+) = (\w+) \* (\w+)$/)).find(Boolean);
  const read = (name) => (kind.rows[name] === "amount" ? money(units("amount", cells[name])) : cells[name]);
  return words.row_line.replace("{a}", read(a)).replace("{b}", read(b)).replace("{product}", money(product))
    .replace("{name}", label(kind, column)).replace("{total}", read(column));
}

/* the sentence over a figure of a sum over the whole table */
function said(kind, words, values, table) {
  for (const rule of kind.sums) {
    const found = parts(rule.table, /^(\w+) = sum\((\w+)\)$/);
    if (!found) continue;
    const [sum, column] = found, lines = table.map((row) => units(kind.rows[column], row.cells[column])), page = units(kind.values[sum], values[sum]);
    if (page == null || lines.includes(null)) return words.row_unread;
    return words.row_lines.replace("{lines}", money(total(lines))).replace("{total_name}", label(kind, sum)).replace("{total}", money(page));
  }
  return words.row_balances;
}

const firsts = (cells) => Object.fromEntries(Object.entries(cells).map(([column, cell]) => [column, cell.first]));

/* entries: the queue's row questions on this document; answers: the person's answer to each, in the same order, or
   nothing. Gives the table as answered ({from: the row's number in the document, or null for one put in; ask: the
   question about it; cells}), the figures to be asked about and what to say over each, and the blank figures that now
   need their own question. A figure is named by its number
   in the document ("rows.1.amount"), one of a row put in by the question about it ("ask.0.amount"). */
export function recheck(kind, words, document, entries, answers) {
  const open = entries.some((_, i) => !answers[i]);
  const added = new Map(), dropped = new Set(), asking = new Map();
  entries.forEach((entry, i) => {
    const answer = answers[i];
    if (entry.in_rows) {
      if (!answer) asking.set(entry.at, i);
      else if (answer.action !== "accept") dropped.add(entry.at); // a copy nobody confirmed is not a row
    } else if (!answer || answer.action === "accept" || answer.action === "correct") {
      if (!added.has(entry.at)) added.set(entry.at, []);
      added.get(entry.at).push({ from: null, ask: i, pending: !answer, cells: answer?.row ?? entry.values });
    }
  });
  const table = [];
  document.rows.forEach((cells, r) => {
    table.push(...(added.get(r) ?? []));
    if (!dropped.has(r)) table.push({ from: r, ask: asking.get(r) ?? null, pending: asking.has(r), cells: firsts(cells) });
  });
  table.push(...(added.get(document.rows.length) ?? []));
  const asked = new Set(), blank = new Set(), whys = {}, codes = {};
  if (open) return { open, table, asked, blank, whys, codes };
  /* a blank that waited for the row, or in a row added as read, is asked like any blank; one the person left empty in
     a row they typed is their answer */
  const waited = (cell) => cell.reasons.includes("row_open") && cell.first == null;
  for (const [column, cell] of Object.entries(document.values)) if (waited(cell)) blank.add(`values.${column}`);
  for (const row of table) {
    if (row.from != null) {
      for (const [column, cell] of Object.entries(document.rows[row.from])) if (waited(cell)) blank.add(`rows.${row.from}.${column}`);
    } else if (answers[row.ask].action === "accept") {
      for (const [column, value] of Object.entries(row.cells)) if (value == null) blank.add(`ask.${row.ask}.${column}`);
    }
  }
  const values = firsts(document.values), { flagged, unknown, broken } = failing(kind, values, table.map((row) => row.cells));
  const here = (key) => {
    const [part, n, column] = key.split(".");
    if (part === "values") return key;
    return table[+n].from == null ? `ask.${table[+n].ask}.${column}` : `rows.${table[+n].from}.${column}`;
  };
  const held = (key) => {
    const [part, a, b] = key.split(".");
    return part !== "ask" && (part === "values" ? document.values[a] : document.rows[+a][b]).reasons.includes("row_open");
  };
  const add = (key, sentence, code = "sum") => {
    asked.add(key);
    if (!(whys[key] ??= []).includes(sentence)) whys[key].push(sentence);
    if (!(codes[key] ??= []).includes(code)) codes[key].push(code);
  };
  /* a row put in: what was wrong with it as read, wherever the person left that as it was, and its own line */
  table.forEach((row, n) => {
    if (row.from != null) return;
    const entry = entries[row.ask];
    for (const [column, found] of Object.entries(entry.doubts ?? {})) {
      const shape = kind.rows[column], read = entry.values[column], now = row.cells[column];
      if (now != null && read != null && same(shape, now, read)) for (const code of found) add(`ask.${row.ask}.${column}`, words.reasons[code], code);
    }
    if (broken.has(n)) {
      const line = kind.sums.map((rule) => parts(rule.each_row, /^(\w+) = (\w+) \* (\w+)$/)).find(Boolean);
      for (const column of line) add(`ask.${row.ask}.${column}`, lineSaid(kind, words, row.cells, broken.get(n)));
    }
  });
  const sum = said(kind, words, values, table);
  for (const key of flagged) add(here(key), sum);
  for (const key of unknown) if (held(here(key)) && !blank.has(here(key))) add(here(key), sum); // held, and nothing can prove it
  return { open, table, asked, blank, codes, whys: Object.fromEntries(Object.entries(whys).map(([key, list]) => [key, list.join(" ")])) };
}
