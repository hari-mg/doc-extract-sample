// Runs the browser's exporter on a list of files, for tests/test_export.py. In: JSON on stdin. Out: JSON of base64 files.
import { readFileSync } from "node:fs";
import * as out from "../web/export.js";
const { jobs, types, words } = JSON.parse(readFileSync(0, "utf8"));
const b64 = (bytes) => Buffer.from(bytes).toString("base64");
const run = (make) => { try { return b64(make()); } catch (e) { return "refused"; } };
console.log(JSON.stringify(jobs.map(({ file, made }) => ["excel", "csv", "json"].map((kind) => run(() => out[kind](file, types, words, made))))));
