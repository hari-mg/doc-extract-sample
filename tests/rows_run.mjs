// Runs web/rows.js for tests/test_rows.py: jobs on stdin, their results on stdout.
import { failing, recheck } from "../web/rows.js";

let input = "";
for await (const part of process.stdin) input += part;
const { jobs, types, words } = JSON.parse(input);
process.stdout.write(JSON.stringify(jobs.map((job) => {
  if (job.what === "failing") {
    const got = failing(types[job.type], job.values, job.rows);
    return { flagged: [...got.flagged].sort(), unknown: [...got.unknown].sort() };
  }
  const got = recheck(types[job.document.type], words, job.document, job.entries, job.answers);
  return { ...got, asked: [...got.asked].sort(), blank: [...got.blank].sort() };
})));
