---
version: alpha
name: Two Inks (Document extraction that flags its doubts, sample 6)
description: Each AI reading is one ink. Where they agree the value is black; where they differ each stands in its own colour. Picked from three mock-ups.
colors:
  light:
    ground: "#FFFFFF"
    ink: "#0B2320"
    first: "#008FAA"
    second: "#F2432F"
    first-wash: "#008FAA59"
    second-wash: "#F2432F4D"
    tint: "#E3F5F8"
    soft: "#48605D"
    line: "#0B232026"
    on-ink: "#FFFFFF"
    wash: "#0B23200F"
    scan: "#F4F3F1"
  dark:
    ground: "#0A1514"
    ink: "#F1FBFA"
    first: "#10EDEB"
    second: "#FF7A66"
    first-wash: "#008FAA59"
    second-wash: "#F2432F4D"
    tint: "#12302F"
    soft: "#A9C2BF"
    line: "#F1FBFA2E"
    on-ink: "#0A1514"
    wash: "#F1FBFA17"
    scan: "#F4F3F1"
typography:
  text-font:
    fontFamily: '"Host Grotesk", Helvetica, sans-serif'
  value-font:
    fontFamily: '"Atkinson Hyperlegible Next", Verdana, sans-serif'
  scale:
    key: 0.8125rem
    small: 0.875rem
    ui: 0.9375rem
    body: 1rem
    lead: 1.125rem
    reason: 1.25rem
    section: 1.5rem
    heading: 1.75rem
    display: "clamp(2rem, 3.6vw, 3.25rem)"
    blank: 3.5rem
    label: 4rem
    figure: "clamp(56px, 11vw, 168px)"
    split: 0.56em
rounded:
  mark: 3px
  key: 4px
  field: 8px
  pill: 99px
  round: 50%
spacing:
  unit: 4px
  steps: [4, 8, 12, 16, 24, 32, 48]
motion:
  quick:
    duration: 150ms
  inks:
    duration: 450ms
    timingFunction: cubic-bezier(.2, .8, .2, 1)
  settle:
    duration: 400ms
---

# Two Inks: design system for sample 6

This file is the source of the look. `tests/test_design_tokens.py` recomputes the contrast table below, and fails when a style file of the pages (`web/`) uses a colour, font, font size, corner radius or animation time that is not listed above. A review finding about the look changes this file in the same turn. Format: Google's DESIGN.md (alpha), as sample 1 uses it; its linter was not run (an install, not approved).

## Overview

**Idea.** Two different AI models read every value. Each reading is one ink. Printed together they make black; a doubt shows as two colours, before a word is read.

**Who reads it.** A possible client, in a minute or two, often not technical; then their engineer.

**Differences from the other samples.** White ground, no brand colour field, no serif, no paper texture. The two inks are the only colour, and they always mean "first reading" and "second reading".

## Colors

| Pair | Light | Dark | Needs | Use |
|---|---|---|---|---|
| ink on ground | 16.46 | 17.62 | 4.5 | text, agreed values |
| soft on ground | 6.76 | 9.87 | 4.5 | notes, second lines |
| on-ink on ink | 16.46 | 17.62 | 4.5 | main button, current item |
| first on ground | 3.81 | 12.68 | 3 | large characters, key dots |
| second on ground | 3.74 | 7.28 | 3 | large characters, key dots |
| first on tint | 3.39 | 9.62 | 3 | the first reading's differing character |
| second on tint | 3.32 | 5.52 | 3 | the second reading's differing character |

- **The inks mean the two readings and nothing else.** Never for buttons, links, errors or decoration. The hero, the mark on the page and the finished word use both inks together. One exception: where two documents disagree, each document is marked in one ink, the form in `first` and the other in `second`, as its key names them.
- **An ink is never small text.** Both inks pass only at large size (3 to 1). Beside a dot of its ink, the reading is always written out in `ink`.
- **Agreed characters are drawn in solid `ink`** over the two inks, never mixed by the browser: on a wide-colour screen mixing gave brown, not black (seen in Chrome, 2026-12-22).
- `tint` sits only behind characters that differ, or behind a table row that only one reader found. `scan` is the paper of a scanned page and stays light in both themes, because it is a picture of paper.
- **The mark on a page keeps its light colours in the dark theme too** (#008FAA and #F2432F), because it is drawn on paper, which stays light. If only one reader answered, the mark is the first ink alone.
- Colour never carries a state alone: "Needs a check", "Blank" and "Spot check" are words.

## Typography

- **Host Grotesk** for everything a person reads as language. **Atkinson Hyperlegible Next** for every extracted value, because its zero has a line through it and cannot be taken for the letter O. Both are on Google Fonts; the build ships them from its own address, with the licence text checked and kept beside them.
- Not the reverse: marked zeros in ordinary text make "2026" look odd (sample 1 found the same).
- Sizes in `rem`. The big value is the one exception: it is sized to its own length, at most a width of about 8 characters. A value over 16 characters (a full description) is set in two lines instead, one per reading, each in `ink` with its dot; the words that differ sit on `tint` with a 4 px underline in that reading's ink. Past 90 characters the lines drop to `reason` size.
- `figure` is only for the one number on the accuracy report; `label` and `blank` are the hatched word Blank outside the big value.
- Sentence case. No tracked capitals, no middle dots, no arrows on links. Never the `font:` shorthand (it hides the size from the test).

## Layout

- **Top navigation**, icon and word on every item; a Menu button under 1200 px. Between 1200 and 1359 px the name stacks over "Loan files", so the row holds without tighter padding.
- **Review, laptop.** As drawn and picked: the strip of the page across the top with its row label, the value under it, the reason, the answers, and the queue on the right. The big value needs the width, and the number on the page sits right above the number we read.
- **Review, phone.** Page strip, value, reason, answers in two columns, then the queue.
- **Two documents disagree.** Two captioned strips cut close to the value: side by side from 1280 px, one above the other below that (design review, 2026-12-25: side by side they were too small to read).
- **Whole document.** Replaces the strip and the value. "Back to the value" stays in view.
- A strip always shows the row's own label, so the person can see what the number is. On a phone a whole table row, and a figure in a statement row, is cut into two strips, the item or date above its figures, so no number is off the edge. A single value whose label is too far off to fit beside it has the blank between them taken out, so the two stand side by side. At every width, a strip of a table holds the names of its columns at the top when the table's own are out of sight.
- After each answer the next value starts at its heading, also when the person had scrolled down.
- **Results.** Which file, its name with the downloads, the bar strip, what is still waiting, then tabs. Under 1200 px a table with many columns becomes name and value pairs; it never scrolls sideways. The preview on Files does the same under 1400 px, where its place is narrower (found with the real files, 2026-12-24).
- **Try a hard page.** The page on the left stays in view beside its controls. On a phone it is small and stays at the top while the controls scroll, and anything focused stays clear of it. A tilted page is drawn smaller so no corner is cut.
- **Everything starts on one line.** The big value, headings, the queue's items and the text under them share the same left edge; the dark mark on the current item reaches 12 px out past it.
- **Accuracy report.** One number first, then every miss, then every measure. Until a test has run it says "No run yet" and shows no figure.

## Room inside controls (strict)

- No dropdown uses the browser's own arrow. Ours sits as far from the right edge as the words sit from the left, 12 px or more.
- Words, icons and key hints stay 12 px or more from the sides of their button, field, pill, tab, menu or box, and 6 px or more from its top and bottom, also when the words take two lines. A key hint keeps 4 px inside its own small frame, and the coloured mark behind a differing word 6 px at its sides (the numbers are ours, the 12 is from the shared rule).
- `design/tools/room.mjs` measures this on screenshot pixels, on every kind of control, at seven widths and in both themes. `tests/test_room.py` runs a short version with the other tests. The built screens get the same test.

## Components

- **Big value.** Agreed characters: both inks a hair apart (0.018em, 0.012em) with solid ink on top. Differing characters: one above the other at 0.56 of the size, first reading on top, on `tint`.
- **Key.** A dot of each ink, its name and its full reading. For two documents the names are the documents.
- **Whole-document bar.** Picture and Text are two pills, the chosen one filled, because it is a setting; Zoom in beside them is outlined. The bar stays at the top while the page scrolls. Closer, the page is 2.2 times its width inside a frame at most 70% of the window's height, opened at the marked value. As text, the words are in the text font, 16 px, lines 1.75 apart, in an outlined box. The three show their keys (P, T, Z) like every other answer. Opening the whole document takes away the message after an answer, which would lie on the bar. On a window 320 px tall or less, or under 400 px both wide and tall, nothing is pinned.
- **Strip of the page.** Print that an edge would cut is covered with plain paper: whole lines at the top and bottom (also when they end within 6 px of the edge), whole phrases at the sides, and a drawn line right beside the edge. A row whose words are covered takes its line with it, or it would read as an empty row. The marked value and its row are never covered. The close cut (phone, and two documents) is 0.13 of the page's width high, the wide one 0.17.
- **Header line.** "Sample project by Hariharan Mohan, made-up data" sits on one line at 1440 px and wider, and on two beside the menu from 700 to 899 px and 1200 to 1439 px, so the header stays one row from 700 px up (as built 2026-12-26).
- **Message after an answer.** On a laptop or tablet it is at the bottom, 12 px from the window's edge. On a phone (under 700 px wide, or on its side, under 500 px tall) it is at the top, 6 px from the edge, over the header only, and tall enough (68 px) to cover the sample line whole: at the bottom it lay over the next value's answers. If the page is scrolled so far that it would touch the next heading, the page goes back to its top. A 2 px ring of `ground` keeps it from melting into a dark item behind it. It goes after 5 seconds, because Undo is also a button on the page. `design/tools/message.mjs` measures all of this.
- **Mark on the page.** A 3 px outline in both inks, a hair apart, the second to the right and below so that neither reaches the label at the left; on a strip it stands 3 px or more clear of the print above and below. On a whole small page it is 2 px with the second ink 1 px right and 2 px down, so neither lies on the print. On the hard page, where it is drawn narrower than 500 px (a narrow or a short window), those thin with the page, to 1 px at the least, because at full size they covered printed figures. On a phone's whole page there is no room for a line between the prints, so the mark is colour laid over the words like a marker pen: half `first`, half `second`, or all `first` when only one reader answered. The colour is see-through (`first-wash`, `second-wash`) so the print reads through it, the same in both themes because a page is always paper. Over a smudge, where a marker vanishes, it is a thin ring in each ink instead.
- **Answers.** Four outlined pills of equal weight: Accept with the value it saves, Correct, Not on the page, Can't read. None is filled, because a filled Accept would push a tired person to accept a wrong value (judgment).
- **Accept on a long value** (over 16 characters) shows the part the two readings differ on, and saves the whole value. If more than one part differs, or the part is missing from the reading it saves or is itself over 16 characters, it names that reading: "Accept first reading" (ours). When two documents disagree it names the document: "Accept the form's 38,400" (ours).
- **Site icon.** A T for Tillerby: solid `ink` over `first` and `second` set a little apart, on white (`web/icon.svg`, with `icon.png` for browsers that take no SVG).
- **Blank.** The word in hatched ink, 3 px lines 5 px apart at the big size, so it reads as empty before it is read.
- **A row in a table.** Both readings under each other; a row one reader did not find says "No row here". Answers: Add row, Correct, Not on the page, Can't read. A row read twice: Remove row, Keep row, Can't read.
- **Unknown document.** The page beside one button a type. Set aside stands apart, with a lighter outline, because it is not a type. A wrong choice says so in place.
- **Bar strip.** A document nothing was read from has its own bar in both inks. One bar a value: solid is sure, two inks need a check, hatched is blank, outlined is a spot check. The last three are wider, so they are found first. Its words are read out as one sentence.
- **Tabs.** The current one on `ink`, with a count where there is something to count. Arrow keys move between them.
- **Choices on a row of pills** (page, blur, loan file). The chosen one is filled, because it is a setting and not an answer about a value.
- **Hatched word at small sizes** (Blank, No run yet, nn), and every hatched word under 1000 px, has 2 px lines 4 px apart and an outline of 1.5 to 2 px, or it fades.
- **Range chart.** One line a kind, 90% to 100%, the pass mark drawn across it, the likely range hatched, the measured share as a short mark. The same figures stand beside it as text. On narrow screens each group repeats the 90, 98 and 100% above its lines.
- **Path diagram.** The two inks split where the models read, join where they agree, and go on to a person where they differ. Under 1000 px it runs down the side of the steps.
- **Under the pointer and the finger.** An open control gets `wash`, a thin layer of ink; pressed, `line`. A filled one steps to `soft` in both, and its words stay at 4.5:1 (`design/tools/press.mjs` measures every button at rest, under the pointer and pressed). Words that work as a link get no fill. A link's underline goes from 2 to 3 px. A row that opens something (a loan file) has its name underlined, so it looks pressable before it is touched.
- **Spot check that does not match.** "Keep mine" and "Keep ours" are both outlined: neither is suggested.
- **Key hints while typing** show the form that works there: Option on a Mac, Alt elsewhere, plus the letter. A spot check that does not match has M for Keep mine and O for Keep ours.
- **The whole document** opens with the marked value in sight, and "Back to the value" returns to where the person was. Undo and a new window width keep the mark in sight too. What a person has typed stays through a look at the whole document, a new width or a new theme. While it is open the answer buttons are away, so the answer keys rest too. A spot check is marked here as in its strip: the place is no secret, our reading is.
- **A form field whose name the strip would cut** is left out whole, with its writing line. A field whose name is out of sight goes too. On a phone, a smudge gets a ring, one ink inside the other: a see-through mark vanishes on black. On the small hard page the second ink sits at the left and below, clear of the name above. On a wide screen the box goes round the smudge, not into it.
- **Keys switch.** "Turn shortcut keys off" sits beside Undo (WCAG 2.1.4). Touch phones do not show it, or the key hints.
- **Queue.** Name and state; the current one on `ink`; a settled one says how it was settled.
- **A value nobody has settled** stays empty in the preview on Files, in Results and in the downloads, and its cell is marked. On screen a doubtful cell carries both dots and "Needs a check"; a spot-checked cell says it is hidden until checked. Both readings of a doubtful value stay in Exceptions.

## Motion

The two inks slide into line once for each value, then the solid ink settles. Everything else answers a press. With reduced motion nothing moves.

## Do's and Don'ts

Do
- Let the big value be the only loud thing on a screen.
- Write both readings out in full under it.
- Give the reason in one plain sentence with the numbers in it.

Don't
- No third accent colour, no green or red for right and wrong.
- No cards, no shadows, no gradients.
- No blending of the inks by the browser.
- No filled answer button. One filled button a screen, for the next step.
- No two or three words alone on a last line where the browser can avoid it (`text-wrap: pretty`).
- No colour, font, size, radius or time that is not in this file.
