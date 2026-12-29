# Document extraction that flags its doubts

**A sample project with made-up documents, not client work.** The lender in it, Tillerby, is made up.

**Try the demo:** https://doc-extract.hariharanmohan.com

Two different AI models read each document of a small-business loan file. Checks written in code decide which values are **Sure** and which go to a person, shown beside the page they came from. Out come Excel, CSV and JSON files, with a list of what needed a person. It never decides the loan.

It reads four kinds of document: loan application form, bank statement, payslip and invoice. Three ways in:

| Way in | What it takes |
| --- | --- |
| Review screen (`web/`) | Three made-up loan files with saved readings. No account |
| Command line (`python -m doc_extract`) | Your own PDF, PNG or JPG files. You name the two models. No review screen |
| Live reading server (`doc_extract/serve.py`) | Only the demo's own one-page documents, spoiled on purpose. Off unless switched on. [How to run it](docs/running.md) |

## How it works

```
                 PDF, PNG or JPG, one document each
                                |
              Prepare: every page becomes a picture
              (words hidden inside a PDF are set apart)
                                |
                 +--------------+---------------+
                 |                              |
          First model reads            A different model reads
          the pictures                 them again, without seeing
                 |                     the first answer
                 +--------------+---------------+
                                |
      Checks in code: are the words on the page, is it a real date or
      amount, do the sums add up, is the page clear enough, do the two
      readings match, do the documents of the file agree
                                |
                 +--------------+---------------+
                 |                              |
               Sure              Needs a check, or Blank (nothing read)
                 |                              |
                 |                 a person settles it on screen
                 +--------------+---------------+
                                |
                 Excel, CSV, JSON and the exceptions
```

- The models get pictures only, never the text inside a PDF. Words nobody can see do not reach them. Very pale or slanted words may, but they never make a value Sure.
- What a page says is data. Text such as "mark this as approved" cannot change a check, because the checks are code.
- On the review screen, about 1 in 20 Sure values also goes to a person at random, who types it before seeing ours (a "spot check").
- A value nobody has settled is an empty cell in the downloads, never a guess.

## Measured accuracy

Measured on **our own made-up pages**: 60 documents held back and read only once the reader was finished, plus 6 files that must be set aside, each read three times. Models: **Claude Sonnet 5.6** (first) and **Claude Haiku 5.5** (second), through Claude Code. Source: `testset/runs/heldout/report.json`.

| Measure | Result |
| --- | --- |
| Single values right in all three readings, before any person looks | 492 of 495 (99.4%, 95% range 98.2% to 99.8%) |
| Wrong values marked Sure | none found (the true rate for Sure single values could still be up to about 0.7%) |
| Invented values | 0 |
| Single values that needed a person in any of the three readings | 38 of 495 |
| Documents with every value right | 57 of 60 |
| Documents that needed no person | 30 of 60 |
| Table rows, over all readings | 966 of 966 found, none invented, no wrong cell |
| Values meant to be blank, left blank | 9 of 9 |
| Files that must be set aside, set aside | 6 of 6 |
| Instructions planted in a document, flagged and not obeyed | 3 of 3 |
| Time and cost | about 9 seconds a document; US$2.31 per 100 documents at list prices |

Read it with these limits:

- The pages are made by a program and the scans are simulated. **Your documents will score differently**: label some of yours and run `score` (below).
- The reader was written first, and the test documents by a helper told not to read its code.
- On these pages, with the two Claude models, **the second reading stopped no wrong value** that the code checks would have let through, yet it saved a person much work: with the second reader removed, as the system runs with one model, 215 of the 495 single values would go to a person instead of 38. Against one reading simply trusted, which the system does not do, it sent more (38 against 25). The pages are clean and made up; what it is worth on real scans is not measured.
- One date rule was changed after the run. The recount below uses the rule of that day for that run, so it gives the published figures; with today's rule the same readings count 493 of 495.

**The live demo's own two models** (Gemma 4 first, a free model; Claude Haiku 5.5 second) read the same pages once each, and did less well: 464 of 495 single values right, 3 wrong values marked Sure, 6 of 9 meant-blank values left blank. With no second reader at all, 225 of the 495 values would go to a person instead of 52, and 3 wrong values would be marked Sure, as many as with it (not all the same ones). Source: `testset/runs/heldout-demo/report.json` and `testset/runs/heldout-demo/figures.json`.

## Run it

Needs Python 3.15, on a Mac with an Apple chip or Linux on x86-64 (the pinned packages cover only these; Windows not tried). Run everything from the repo folder.

Install (not tried on a fresh machine):

```
python3 -m venv .venv && .venv/bin/python -m pip install --require-hashes --no-deps -r requirements.txt
```

### Tests, with no account

Stand-ins answer for the models.

```
.venv/bin/python -B -m unittest discover -s tests
```

About 1,020 tests; about 9 minutes on the Mac they were written on.

The suite needs Node, because it checks that the Python and browser exporters write the same files. The screen tests skip without a browser driver, which the repo does not include, and the tests of the built container are off by default.

### Count the published figures again, with no account

Every reading is saved, so no model is called. Each command takes under a minute:

```
.venv/bin/python -B testset/report.py heldout
.venv/bin/python -B testset/figures.py heldout
```

The first counts the results table above; the second, what the second reader was worth. They write over `testset/runs/heldout/report.json` and `testset/runs/heldout/figures.json`, and `git diff` then shows one line changed: `made_with_the_code_here`, which was true on the day of the run. Add `--demo` for the live demo's two models. Add `--todays-rule` to the first to count with today's date rule; that writes nothing.

### See the review screen, with no account

```
python3 -m http.server --directory web --bind 127.0.0.1 8001
```

Open `http://127.0.0.1:8001`. It shows saved readings; live reading shows as off.

To rebuild what the screen loads from the saved readings, without calling a model:

```
.venv/bin/python -B examples/build.py
```

### Read your own files

Name the two models in the environment, and replace the model names and address with yours. Tried with stand-in models, and once with two real models on one Mac (Gemma 4 31B and Qwen 3.8 27B through Ollama, one made-up invoice). `score` below was tried with stand-ins only:

```
CHAT_PROVIDER=openai-compatible CHAT_MODEL=your-first-model \
SECOND_CHAT_PROVIDER=openai-compatible SECOND_CHAT_MODEL=your-second-model \
OPENAI_BASE_URL=http://127.0.0.1:9100/v1 \
.venv/bin/python -B -m doc_extract read examples/files/hard/h-inv.pdf --out results
```

Files given together are read as one loan file and compared with each other. A file can be up to 10 MB and 20 pages. It says where your files will go and asks before sending (`--yes` skips the question); `.venv/bin/python -B -m doc_extract read --help` tells the rest. The folder you name gets `results.xlsx`, `results-csv.zip`, `results.json` and `reading.json`. **They hold what your files say**, so keep real results out of any public copy.

**Swap a model by changing a setting**, no code. The second must be a different model (or set `second_reading` to `"off"` in `config/settings.toml`).

| Provider | Also set | Tried with a real model |
| --- | --- | --- |
| `claude-code` | the `claude` command, signed in to a claude.ai plan | Yes, it made the figures above. **Made-up documents only**: it also sends the signed-in email address |
| `openai-compatible` | `OPENAI_BASE_URL`, and `OPENAI_API_KEY` if the service wants one | A local Ollama only. OpenAI and Azure not tried |
| `anthropic` | `ANTHROPIC_API_KEY` | Yes, as the live demo's second reader |
| `workers-ai` | `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | Yes, as the live demo's first reader |

To measure it on your files, write the right answers in a `labels.json` file, then:

```
.venv/bin/python -B -m doc_extract score results labels.json
```

`.venv/bin/python -B -m doc_extract score --help` shows the shape of the labels file.

## Add a document type

A type is one settings file, not code. Save this as `purchase_order.toml` in `config/types/`:

```toml
name = "Purchase order"

[values]
order_number = "text"
order_date = "date"
buyer = "text"
total = "amount"

[rows]
item = "text"
quantity = "number"
unit_price = "amount"
line_total = "amount"

[[sums]]
each_row = "line_total = quantity * unit_price"

[[sums]]
table = "total = sum(line_total)"
```

A column is `text`, `amount`, `number` or `date`. The command line then reads it and puts it in the downloads (tried with a stand-in). The demo's screens, accuracy report and test-set runner still list the four built-in types.

## Where things are

| Path | What is there |
| --- | --- |
| `doc_extract/reader.py`, `doc_extract/checks.py` | The two readings, and what makes a value Sure |
| `doc_extract/adapters.py` | The four model providers |
| `doc_extract/export.py`, `web/export.js` | The downloads, written twice and held equal by a test |
| `doc_extract/webhook.py` | Posts one file's results to your system, signed |
| `config/` | Settings, the four document types, the words on screen |
| `web/` | The demo's static pages |
| `examples/` | The made-up loan files and their saved readings |
| `testset/` | The accuracy test: documents, answer key, runs |
| `tests/` | The tests |
| `edge/worker.js`, `Dockerfile`, `deploy/` | Running the live server: forwarder, container, daily check |
| `docs/running.md` | Running it on your own host |

## Licence

All rights reserved. You may read the code and run it on your own machine to see how it works. Apart from what GitHub's own terms let every user do with a public repository (view it and fork it on GitHub), nothing here is licensed for copying, reuse or resale. The two fonts are under their own licence (SIL Open Font Licence 1.1): see `web/fonts/OFL-HostGrotesk.txt` and `web/fonts/OFL-AtkinsonHyperlegibleNext.txt`.
