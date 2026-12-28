/* The downloads: Excel, CSV and JSON of one loan file (SPEC section 3, item 8), made in the browser so that
   corrections never leave it. The same exporter as doc_extract/export.py, part by part and in the same order; the two
   give the same bytes, and tests/test_export.py checks it, so a change here needs the same change there.
   excel, csv and json take (file, types, words, made) and return a Uint8Array. */

const LIMIT = 32767, CUT = " [cut, full text in the JSON file]"; // characters in one Excel cell, counted as UTF-16
const SPACE = "\\t\\n \\x85\\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff"; // the same list in both languages
const SPACES = new RegExp(`[${SPACE}]+`, "g");
const REFUSED = /[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]|[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/g;
const ASKS = ["Needs a check", "Blank"];
const encode = (text) => new TextEncoder().encode(text);
const has = (object, key) => Object.hasOwn(object, key);
const points = (text) => [...text].length;

/* ---- one value: what it is now, and what may be shown of it */

const clean = (text) => (text == null ? "" : String(text).replace(/\r\n?/g, "\n").replace(REFUSED, ""));
const squash = (text) => text.replace(SPACES, " ").replace(/^ +| +$/g, "");
const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1).toLowerCase();

const MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"];
const month = (name, short) => MONTHS.findIndex((m) => (short ? m.slice(0, 3) : m) === name.toLowerCase()) + 1;
function realDate(year, m, day) {
  const at = new Date(0);
  at.setUTCFullYear(+year, m - 1, +day);
  if (+year < 1 || at.getUTCMonth() !== m - 1 || at.getUTCDate() !== +day) return null;
  return `${year}-${String(m).padStart(2, "0")}-${String(+day).padStart(2, "0")}`;
}
function tidyDate(text) {
  let found = /^([0-9]{4})-([0-9]{1,2})-([0-9]{1,2})$/.exec(text);
  if (found) return realDate(found[1], +found[2], found[3]);
  found = /^([0-9]{1,2}) ([a-z]+) ([0-9]{4})$/i.exec(text);
  if (found) return dated(found[3], month(found[2], true) || month(found[2], false), found[1]);
  found = /^([0-9]{1,2})-([a-z]{3})-([0-9]{4})$/i.exec(text);
  if (found) return dated(found[3], month(found[2], true), found[1]);
  found = /^([a-z]+) ([0-9]{1,2}), ([0-9]{4})$/i.exec(text);
  return found ? dated(found[3], month(found[1], true) || month(found[1], false), found[2]) : null;
}
/* A date in numbers that can be only one date, such as 13/11/2026. 3/4/2026 can be two, so it stays as typed. */
function onlyDate(text) {
  const found = /^([0-9]{1,2})([/.-])([0-9]{1,2})\2([0-9]{4})$/.exec(text);
  const dates = found ? new Set([dated(found[4], +found[3], found[1]), dated(found[4], +found[1], found[3])]) : new Set();
  dates.delete(null);
  return dates.size === 1 ? [...dates][0] : null;
}
const dated = (year, m, day) => (m ? realDate(year, m, day) : null);

export function plain(shape, given) {
  const text = clean(given);
  if (shape === "text" || !/^[\x00-\x7f]*$/.test(text)) return ["text", text];
  let tidy = squash(text);
  if (shape === "date") {
    const found = tidyDate(tidy) ?? onlyDate(tidy);
    return found ? ["date", found] : ["text", text];
  }
  if (shape === "amount") tidy = tidy.replace(/^(-?)\$/, "$1");
  if (!/^-?([0-9]{1,3}(,[0-9]{3})+|[0-9]+)(\.[0-9]+)?$/.test(tidy) || tidy.replace(/[^0-9]/g, "").length > 12) return ["text", text];
  return ["number", tidy.replaceAll(",", "").replace(/^(-?)0+(?=[0-9])/, "$1")];
}

export function same(shape, one, two) {
  const key = (given) => {
    let [kind, text] = plain(shape, given);
    if (kind !== "number") return `${kind} ${squash(text)}`;
    if (text.includes(".")) text = text.replace(/\.?0+$/, "");
    return `${kind} ${text === "-0" ? "0" : text}`;
  };
  return key(one) === key(two);
}

function settle(cell, shape) {
  const { state } = cell, first = cell.first ?? null;
  const reasons = cell.reasons.length ? [...cell.reasons] : state === "Blank" ? ["blank"] : [];
  if (state !== "Sure" && !ASKS.includes(state)) throw new Error(`state ${state} is not known`);
  if (cell.answer == null) {
    if (cell.spot) return { value: null, state: "Spot check", reasons: [], waits: true, listed: false };
    const waits = ASKS.includes(state);
    return { value: waits ? null : first, state, reasons, waits, listed: waits };
  }
  const { action, value = null } = cell.answer, empty = !squash(clean(value));
  if (!["accept", "correct", "none", "cant"].includes(action) || empty !== ["none", "cant"].includes(action)) {
    throw new Error(`answer ${action} with the value ${value} makes no sense`);
  }
  if (state === "Sure" && !empty && same(shape, value, first)) return { value: first, state: "Sure", reasons, waits: false, listed: false };
  if (!reasons.length) reasons.push(cell.spot ? "spot_check" : "changed");
  // a row a person put into the table: the row's own question is listed, once
  const added = action === "accept" && reasons.length === 1 && (reasons[0] === "row_missing" || reasons[0] === "row_twice");
  return { value: empty ? null : value, state: action, reasons, waits: false, listed: !added };
}

/* ---- the whole file, once, for all three formats */

const labelOf = (kind, column) => {
  const labels = kind.labels ?? {};
  return (has(labels, column) && labels[column]) || capital(column.replaceAll("_", " "));
};
const why = (reasons, words) => reasons.map((code) => (has(words.reasons, code) ? words.reasons[code] : code));
const who = (answer) => ({ by: answer?.by ?? null, at: answer?.at ?? null });

function read(file, types, words) {
  const documents = [], exceptions = [];
  for (const document of file.documents) {
    const name = document.type;
    const kind = name != null ? types[name] : { name: words.unknown, values: {}, rows: {} };
    const waiting = [], asks = new Set(), base = { document: document.name, type: kind.name };
    const found = (cells, shapes, row) => {
      const columns = Object.keys(shapes);
      if (Object.keys(cells).length !== columns.length || !columns.every((column) => has(cells, column))) {
        throw new Error(`${document.name}: the values are not the columns of its type`);
      }
      return Object.fromEntries(columns.map((column) => {
        const got = { ...settle(cells[column], shapes[column]), shape: shapes[column] }, cell = cells[column], label = labelOf(kind, column);
        got.word = words.states[got.state] ?? words.answers[got.state];
        if (got.waits) {
          got.note = [words.notes[got.state], ...why(got.reasons, words)].join(" ");
          if (row == null) waiting.push(`${label}: ${got.word.toLowerCase()}`);
        }
        if (got.listed) {
          exceptions.push({ ...base, row, column, label, first: cell.first ?? null, second: cell.second ?? null, other: other(cell, file, types, words),
            reasons: got.reasons, answer: got.waits ? null : got.word, value: got.value, shape: got.shape, ...who(cell.answer) });
        }
        return [column, got];
      }));
    };
    const values = found(document.values ?? {}, kind.values, null);
    const rows = (document.rows ?? []).map((cells, n) => found(cells, kind.rows, n + 1));
    const hide = hasOpenSpot(document);
    const text = (value) => (value == null ? null : hide ? words.hidden : value); // a row's text repeats its values, so it waits for the spot checks
    for (const code of document.flags ?? []) {
      exceptions.push({ ...base, row: null, column: null, label: code === "rows_differ" ? words.table : words.labels.document, first: null, second: null, other: null, reasons: [code],
        answer: code === "rows_differ" ? words.see_rows : "", value: null, shape: "text", by: null, at: null });
    }
    for (const asked of document.questions ?? []) {
      const answer = asked.answer ?? null;
      const row = !answer && asked.reasons.includes("row_missing") ? null : asked.row ?? null; // a row not in the table yet has no number
      exceptions.push({ ...base, row, column: null, label: asked.label, first: text(asked.first), second: text(asked.second),
        other: null, reasons: [...asked.reasons], answer: answer ? answer.says : null, value: text(answer?.value), shape: "text", ...who(answer) });
      if (answer) continue;
      if (row != null) asks.add(row);
      waiting.push(`${asked.label}${row == null ? "" : `, ${words.columns.row.toLowerCase()} ${row}`}: ${words.states["Needs a check"].toLowerCase()}`);
    }
    const inRows = rows.flatMap((row) => Object.values(row)).filter((cell) => cell.waits).length;
    if (inRows) waiting.push(`${inRows} ${words.in_rows}`);
    documents.push({ name: document.name, type: name ?? null, kind, values, rows, asks: [...asks].sort((a, b) => a - b), waiting: waiting.join("; ") });
  }
  return [documents, exceptions];
}

const hasOpenSpot = (document) => [document.values ?? {}, ...(document.rows ?? [])]
  .some((part) => Object.values(part).some((cell) => cell.spot && cell.answer == null));

/* What another document says, unless that could give away one of its spot checks. */
function other(cell, file, types, words) {
  if (cell.other == null) return null;
  const from = cell.other.with;
  const hidden = file.documents.some((d) => d.type === from && hasOpenSpot(d));
  return `${types[from].name}: ${hidden ? words.hidden : clean(cell.other.found)}`;
}

/* ---- tables, shared by Excel and CSV */

const asText = (value) => (value == null || value === "" ? null : { text: value });
function asCell(got) {
  if (got.value == null) return got.waits ? { note: got.note } : null;
  const [kind, text] = plain(got.shape, got.value);
  if (kind === "text") return asText(text);
  return got.shape === "amount" ? { [kind]: text, money: true } : { [kind]: text };
}
const asRow = (n) => (n ? { number: String(n) } : null);
function time(at) {
  const found = /^([0-9]{4}-[0-9]{2}-[0-9]{2})T([0-9]{2}:[0-9]{2}):[0-9]{2}(?:\.[0-9]+)?Z$/.exec(clean(at));
  return found ? `${found[1]} ${found[2]} UTC` : at;
}

function sheetsOf(file, types, words) {
  const [documents, exceptions] = read(file, types, words), say = words.columns, name0 = asText(file.name);
  const values = [], rows = [];
  for (const name of new Set(documents.map((d) => d.type))) {
    const mine = documents.filter((d) => d.type === name), { kind } = mine[0], key = name || "unknown-document";
    values.push({ key: `values-${key}`, title: kind.name,
      head: [say.file, say.document, ...Object.keys(kind.values).map((c) => labelOf(kind, c)), say.waiting],
      rows: mine.map((d) => [name0, asText(d.name), ...Object.values(d.values).map(asCell), asText(d.waiting)]) });
    const lines = mine.flatMap((d) => d.rows.map((row, n) => [name0, asText(d.name), asRow(n + 1), ...Object.values(row).map(asCell),
      asText([...(d.asks.includes(n + 1) ? [`${words.this_row}: ${words.states["Needs a check"].toLowerCase()}`] : []),
        ...Object.entries(row).filter(([, got]) => got.waits).map(([c, got]) => `${labelOf(kind, c)}: ${got.word.toLowerCase()}`)].join("; "))]));
    if (lines.length) {
      rows.push({ key: `rows-${key}`, title: kind.name,
        head: [say.file, say.document, say.row, ...Object.keys(kind.rows).map((c) => labelOf(kind, c)), say.waiting], rows: lines });
    }
  }
  const states = documents.flatMap((d) => [d.values, ...d.rows].flatMap((cells, n) => Object.entries(cells).map(([column, got]) =>
    [name0, asText(d.name), asText(d.kind.name), asRow(n), asText(labelOf(d.kind, column)), asText(got.word), asText(got.reasons.join(", "))])));
  const listed = exceptions.map((e) => [name0, asText(e.document), asText(e.type), asRow(e.row), asText(e.label), asText(e.first), asText(e.second),
    asText(e.other), asText(why(e.reasons, words).join(" ")), asText(e.answer == null ? words.waiting : e.answer),
    asText(e.value == null ? null : plain(e.shape, e.value)[1]), asText(e.by), asText(time(e.at))]);
  const head = (...columns) => columns.map((c) => say[c]);
  return [[words.sheets.values, values], [words.sheets.rows, rows],
    [words.sheets.exceptions, [{ key: "exceptions", title: null, rows: listed,
      head: head("file", "document", "type", "row", "value", "first", "second", "other", "why", "answer", "final", "by", "at") }]],
    [words.sheets.states, [{ key: "states", title: null, rows: states, head: head("file", "document", "type", "row", "value", "state", "codes") }]]];
}

/* ---- JSON: amounts are text, so that no digit is lost; dates are YYYY-MM-DD */

export function json(file, types, words, made) {
  const [documents, exceptions] = read(file, types, words);
  const value = (got) => (got.value == null ? null : plain(got.shape, got.value)[1]);
  const cells = (part) => Object.fromEntries(Object.entries(part).map(([c, got]) => [c, { value: value(got), state: got.word, reasons: got.reasons }]));
  const maybe = (text) => (text == null ? null : clean(text));
  return encode(JSON.stringify({ file: clean(file.name), made,
    documents: documents.map((d) => ({ document: clean(d.name), type: d.type, waiting: !!d.waiting, rows_to_check: d.asks, values: cells(d.values), rows: d.rows.map(cells) })),
    exceptions: exceptions.map((e) => ({ document: clean(e.document), row: e.row, column: e.column, label: clean(e.label), first: maybe(e.first),
      second: maybe(e.second), other: e.other, reasons: e.reasons, answer: maybe(e.answer), value: value(e), by: maybe(e.by), at: maybe(e.at) })),
  }, null, 2) + "\n");
}

/* ---- CSV: a zip with one .csv a table. Every field is quoted, and a text that could run as a formula starts with a tab */

const line = (text) => clean(text).replace(/[\t\n]+/g, " "); // a cell with line breaks or tabs is hard to read and to import

const AFTER_SEMICOLON = new RegExp(`;(?=[${SPACE}"]*[=+\\-@＝＋－＠])`, "g");

export function csv(file, types, words, made) {
  const field = (cell) => {
    if (!cell || "note" in cell) return '""';
    let text = cell.number || cell.date || line(cell.text);
    if ("text" in cell && /^[=+\-@＝＋－＠]/.test(squash(text)) && !/^-?[0-9][0-9,]*(\.[0-9]+)?$/.test(text)) text = "\t" + text;
    if ("text" in cell) text = text.replace(AFTER_SEMICOLON, ";\t"); // where a semicolon separates, a new cell starts after it
    return `"${text.replaceAll('"', '""')}"`;
  };
  const parts = sheetsOf(file, types, words).flatMap(([, tables]) => tables.map((table) =>
    [`${table.key}.csv`, "\ufeff" + [table.head.map((text) => ({ text })), ...table.rows].map((row) => row.map(field).join(",") + "\r\n").join("")]));
  return zip(parts, made); // the mark in front tells Excel it is UTF-8
}

/* ---- Excel */

const MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main", REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
const PACK = "http://schemas.openxmlformats.org/package/2006", KIND = "application/vnd.openxmlformats-officedocument.spreadsheetml.";
const TOP = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n';
const PLAIN = 0, HEAD = 1, TITLE = 2, MONEY = 3, DATE = 4, NUMBER = 5, WAITS = 6;
const STYLES = `<styleSheet xmlns="${MAIN}"><numFmts count="1"><numFmt numFmtId="164" formatCode="d\\ mmm\\ yyyy"/></numFmts>`
  + '<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font>'
  + '<font><b/><sz val="14"/><name val="Calibri"/></font></fonts>'
  + '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
  + '<fill><patternFill patternType="solid"><fgColor rgb="FFE3F5F8"/><bgColor indexed="64"/></patternFill></fill></fills>'
  + '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
  + '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="7">'
  + [[49, 0], [49, 1], [49, 2], [4, 0], [164, 0], [0, 0]].map(([number, font]) =>
    `<xf numFmtId="${number}" fontId="${font}" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1"/>`).join("")
  + '<xf numFmtId="0" fontId="0" fillId="2" borderId="0" xfId="0" applyFill="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>';

function fit(given) {
  const text = line(given).replace(/_(?=x[0-9A-Fa-f]{4}_)/g, "_x005F_"); // _x0041_ is how Excel writes a character code
  return text.length <= LIMIT ? text : clean(text.slice(0, LIMIT - CUT.length)) + CUT; // clean drops half a character
}
const xml = (text) => text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
function columnName(n) {
  let out = "";
  for (; n >= 0; n = Math.floor(n / 26) - 1) out = String.fromCharCode(65 + (n % 26)) + out;
  return out;
}
const days = (iso) => {
  const at = new Date(0);
  at.setUTCFullYear(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8));
  return (at - Date.UTC(1899, 11, 30)) / 864e5;
};

/* Whether it is a plain number or a price with parts of a cent, shown in full. Other amounts show as 1,234.50. */
const isFine = (cell) => !cell.money || (cell.number.split(".")[1] ?? "").length > 2;

/* About how many characters Excel shows. */
function shown(cell) {
  if (!cell || "note" in cell) return 0;
  if ("number" in cell && !isFine(cell)) {
    const [whole] = cell.number.split(".");
    return whole.length + Math.floor((whole.replace("-", "").length - 1) / 3) + 3;
  }
  return points(cell.number || cell.date || line(cell.text));
}

function put(row, column, cell, style) {
  const at = `r="${columnName(column)}${row + 1}"`;
  if (!cell) return "";
  if ("note" in cell) return `<c ${at} s="${WAITS}"/>`; // tinted, because some viewers do not show notes
  if ("number" in cell) return `<c ${at} s="${isFine(cell) ? NUMBER : MONEY}"><v>${cell.number}</v></c>`;
  if ("date" in cell && days(cell.date) > 60) return `<c ${at} s="${DATE}"><v>${days(cell.date)}</v></c>`; // Excel's calendar has a day too many before March 1900
  return `<c ${at} s="${style}" t="inlineStr"><is><t xml:space="preserve">${xml(fit(cell.text || cell.date))}</t></is></c>`;
}

/* The rows of one sheet: [cells, style], each table under its title, with an empty row between. */
function gridOf(tables) {
  const grid = [];
  for (const table of tables) {
    if (grid.length) grid.push([[], PLAIN]);
    if (table.title != null) grid.push([[{ text: table.title }], TITLE]);
    grid.push([table.head.map((text) => ({ text })), HEAD], ...table.rows.map((row) => [row, PLAIN]));
  }
  return grid;
}

function widthsOf(grid) {
  const most = Array(Math.max(1, ...grid.map(([cells]) => cells.length))).fill(9);
  for (const [cells, style] of grid) {
    if (style === TITLE) continue;
    cells.forEach((cell, column) => {
      most[column] = Math.max(most[column], Math.min(shown(cell) + 3, 48));
    });
  }
  return most;
}

function sheet(tables) {
  const grid = gridOf(tables), single = tables.length === 1 && tables[0].title == null;
  const widths = widthsOf(grid).map((wide, n) => `<col min="${n + 1}" max="${n + 1}" width="${wide}" customWidth="1"/>`).join("");
  const pane = single ? '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>' : "";
  const body = grid.map(([cells, style], r) => (cells.length ? `<row r="${r + 1}">${cells.map((cell, c) => put(r, c, cell, style)).join("")}</row>` : "")).join("");
  const notes = grid.flatMap(([cells], r) => cells.flatMap((cell, c) => (cell && "note" in cell ? [[r, c, cell.note]] : [])));
  return [`${TOP}<worksheet xmlns="${MAIN}" xmlns:r="${REL}"><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr><sheetViews>`
    + `<sheetView workbookViewId="0">${pane}</sheetView></sheetViews><cols>${widths}</cols><sheetData>${body}</sheetData>`
    + '<pageMargins left="0.5" right="0.5" top="0.5" bottom="0.5" header="0.3" footer="0.3"/>'
    + '<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/>'
    + `${notes.length ? '<legacyDrawing r:id="rId1"/>' : ""}</worksheet>`, notes];
}

const comments = (notes) => `${TOP}<comments xmlns="${MAIN}"><authors><author>Review</author></authors><commentList>${notes.map(([r, c, text]) =>
  `<comment ref="${columnName(c)}${r + 1}" authorId="0"><text><r><t xml:space="preserve">${xml(fit(text))}</t></r></text></comment>`).join("")}</commentList></comments>`;

const blocksOf = (notes) => 1 + Math.floor(notes.length / 1024);

/* The box each note opens in. Excel still wants this old format (VML) for notes, numbered in blocks of 1,024 that no
   other sheet uses; block is the first. */
const drawing = (block, notes) => '<xml xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" '
  + 'xmlns:x="urn:schemas-microsoft-com:office:excel"><o:shapelayout v:ext="edit"><o:idmap v:ext="edit" '
  + `data="${Array.from({ length: blocksOf(notes) }, (_, n) => block + n).join(",")}"/></o:shapelayout><v:shapetype id="_x0000_t202" coordsize="21600,21600" o:spt="202" `
  + 'path="m,l,21600r21600,l21600,xe"><v:stroke joinstyle="miter"/><v:path gradientshapeok="t" o:connecttype="rect"/>'
  + "</v:shapetype>"
  + notes.map(([r, c], i) => `<v:shape id="_x0000_s${block * 1024 + i + 1}" type="#_x0000_t202" style="position:absolute;width:160pt;height:60pt;`
    + 'visibility:hidden" fillcolor="#ffffe1" o:insetmode="auto"><v:fill color2="#ffffe1"/>'
    + '<v:path o:connecttype="none"/><v:textbox style="mso-direction-alt:auto"/><x:ClientData ObjectType="Note">'
    + `<x:MoveWithCells/><x:SizeWithCells/><x:Anchor>${c + 1}, 15, ${r}, 2, ${c + 3}, 15, ${r + 4}, 2</x:Anchor>`
    + `<x:AutoFill>False</x:AutoFill><x:Row>${r}</x:Row><x:Column>${c}</x:Column></x:ClientData></v:shape>`).join("") + "</xml>";

const links = (list) => `${TOP}<Relationships xmlns="${PACK}/relationships">${list.map(([kind, target], n) =>
  `<Relationship Id="rId${n + 1}" Type="${REL}/${kind}" Target="${target}"/>`).join("")}</Relationships>`;

export function excel(file, types, words, made) {
  const sheets = sheetsOf(file, types, words), done = sheets.map(([, tables]) => sheet(tables));
  const kinds = done.map(([, notes], i) => `<Override PartName="/xl/worksheets/sheet${i + 1}.xml" ContentType="${KIND}worksheet+xml"/>`
    + (notes.length ? `<Override PartName="/xl/comments${i + 1}.xml" ContentType="${KIND}comments+xml"/>` : "")).join("");
  const parts = [
    ["[Content_Types].xml", `${TOP}<Types xmlns="${PACK}/content-types"><Default Extension="rels" `
      + 'ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" '
      + 'ContentType="application/xml"/><Default Extension="vml" '
      + 'ContentType="application/vnd.openxmlformats-officedocument.vmlDrawing"/>'
      + `<Override PartName="/xl/workbook.xml" ContentType="${KIND}sheet.main+xml"/>`
      + `<Override PartName="/xl/styles.xml" ContentType="${KIND}styles+xml"/>${kinds}</Types>`],
    ["_rels/.rels", links([["officeDocument", "xl/workbook.xml"]])],
    ["xl/workbook.xml", `${TOP}<workbook xmlns="${MAIN}" xmlns:r="${REL}"><bookViews><workbookView/></bookViews><sheets>${sheets.map(([name], n) =>
      `<sheet name="${xml(name)}" sheetId="${n + 1}" r:id="rId${n + 1}"/>`).join("")}</sheets></workbook>`],
    ["xl/_rels/workbook.xml.rels", links([...sheets.map((_, n) => ["worksheet", `worksheets/sheet${n + 1}.xml`]), ["styles", "styles.xml"]])],
    ["xl/styles.xml", TOP + STYLES]];
  let block = 1;
  done.forEach(([text, notes], i) => {
    const n = i + 1;
    parts.push([`xl/worksheets/sheet${n}.xml`, text]);
    if (!notes.length) return;
    parts.push([`xl/worksheets/_rels/sheet${n}.xml.rels`, links([["vmlDrawing", `../drawings/vmlDrawing${n}.vml`], ["comments", `../comments${n}.xml`]])],
      [`xl/comments${n}.xml`, comments(notes)], [`xl/drawings/vmlDrawing${n}.vml`, drawing(block, notes)]);
    block += blocksOf(notes);
  });
  return zip(parts, made);
}

/* ---- a plain zip, not compressed, so that both languages give the same bytes */

const TABLE = Uint32Array.from({ length: 256 }, (_, n) => {
  for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1;
  return n >>> 0;
});
function crc32(data) {
  let c = ~0;
  for (const byte of data) c = TABLE[(c ^ byte) & 255] ^ (c >>> 8);
  return ~c >>> 0;
}
function join(chunks) {
  const out = new Uint8Array(chunks.reduce((sum, c) => sum + c.length, 0));
  let at = 0;
  for (const c of chunks) { out.set(c, at); at += c.length; }
  return out;
}
const numbers = (...pairs) => Uint8Array.from(pairs.flatMap(([value, size]) => Array.from({ length: size }, (_, i) => (value >>> (8 * i)) & 255)));

function zip(parts, made) {
  const [year, mon, day, hour, minute, second] = /^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.[0-9]+)?Z$/.exec(made).slice(1).map(Number);
  const clock = (hour << 11) | (minute << 5) | (second >> 1), today = ((year - 1980) << 9) | (mon << 5) | day;
  const body = [], index = [];
  let at = 0;
  for (const [title, text] of parts) {
    const name = encode(title), data = encode(text);
    const about = numbers([20, 2], [0, 2], [0, 2], [clock, 2], [today, 2], [crc32(data), 4], [data.length, 4], [data.length, 4], [name.length, 2], [0, 2]);
    index.push(encode("PK\x01\x02"), numbers([20, 2]), about, numbers([0, 2], [0, 2], [0, 2], [32, 4], [at, 4]), name);
    body.push(encode("PK\x03\x04"), about, name, data);
    at += 4 + about.length + name.length + data.length;
  }
  const list = join(index);
  return join([...body, list, encode("PK\x05\x06"), numbers([0, 2], [0, 2], [parts.length, 2], [parts.length, 2], [list.length, 4], [at, 4], [0, 2])]);
}
