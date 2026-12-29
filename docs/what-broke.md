# What broke and what we changed

Sample project, made-up data. The documents, names and figures are all made up.

## The accuracy result, and what to read with it

On the held-out set, read once, each document three times: 492 of 495 values right before a person looks, and no wrong value marked Sure. The 3 not right are dates that can be read two ways, each sent to a person.

**With the two Claude models, on both test sets the second reading stopped no wrong value** that the checks in code would have let through. What it does save is a person's work, and how much depends on what it is held against.

Both comparisons are counted from the saved readings:

- **Second reader removed** is how the demo works with one model: a value is then Sure only if a sum or the words on the page prove it.
- **One reading trusted** is one reading, believed unless a check in the code stops it. It is a usual way to test a second checker, and the demo does not work this way.

| Set | Single values to a person, with both | Second reader removed | One reading trusted | Wrong but sure, all three |
| --- | --- | --- | --- | --- |
| Held-out | 38 | 215 | 25 | 0 |
| Practice | 33 | 144 | 15 | 0 |

In the held-out tables, over the three readings, it was 255 table values to a person with both, 1,017 with the second reader removed and 246 with one reading trusted. It stays because `SPEC.md` names mistakes that code cannot see, such as two figures swapped or a supplier taken for the customer. Neither test set showed it catching one.

## What broke

### 1. A model was wrong and sounded sure

- **Found:** a small test before the build (one value on one page, so a pointer and not a rate). Claude Sonnet read an awkward invoice number wrong 5 of 5 times on the scan, saying it was 0.85 to 0.90 sure. On the clean page it was right 5 of 5 at 0.80 to 0.85. A different model disagreed.
- **Change:** no percentage is shown beside a value. A second model and checks in code decide what a person sees.

### 2. Our own checks passed wrong values as Sure

- **Found:** a fresh review found 7 ways a wrong value passed as Sure and 5 kinds of crash on untidy model output.
- **Change:** fixed, tests first. A second review found one new wrong pass, the end of a date range taken as its start.
- **After:** that was fixed too: 148 tests passed and 78 of 78 deliberate breakages were noticed.

### 3. Reading the words of a PDF

- **Found:** a review found 20 faults. Parts of a figure still passed at the recheck.
- **Change:** the way letters are grouped into words was designed again: parts are joined only when nothing speaks against it.
- **After:** random hunts at the end found 0 wrong passes.

### 4. A draft answer could be taken as the reading

- **Found:** a quoted or draft answer inside a model's reply could be read as the answer. The first fix failed its recheck.
- **Change:** a reply must be one answer and nothing else.

### 5. Our test set would have marked right readings wrong

- **Found:** before the held-out run, a review found small capitals on the supplier in one invoice layout, which would have counted right readings as wrong on 4 held-out values.
- **Change:** fixed, tests first. Four made-up business names that sat close to real ones were also replaced.

### 6. A date rule of ours swapped a correct date

- **Found:** in one of the three held-out readings, both models read a period start as 2026-07-01 and our code swapped its day and month. The value had still gone to a person.
- **Change:** if any date in the document only fits the other order, neither order now wins.
- **After:** the same saved readings count 493 of 495. The published figure stays 492 of 495, as measured before the change.

### 7. A scan's words gave an answer away

- **Found:** the page shown as text could show a value that was still waiting to be typed blind, through another item on the same page.
- **Change:** a scan's words wait until every spot check on that document is answered.

### 8. No free model would do as the second reader

- **Found:** of the free models tried, one was too dear and slow and filled in a covered total by adding up, one answered empty and one did not answer.
- **Change:** the live demo's second reader is set to be Claude Haiku 5.5, which is paid. On four spoiled test pages it read 29 of 29 uncovered single values and 12 of 12 table rows right, and left the 4 covered values blank. Of 81 values, 47 waited for a person with the free first reader alone and 1 with both.

### 9. Four readings at once did not fit

- **Found:** in the server's container, 512 MB of memory ran out with four readings at once.
- **Change:** the server is given 1 GiB.

### 10. A colour was too faint

- **Found:** the first reading's colour measured 2.76 against its tint, under the 3 needed.
- **Change:** it was deepened, to 3.39.
