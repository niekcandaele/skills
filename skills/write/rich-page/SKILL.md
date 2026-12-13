---
name: rich-page
description: >-
  Build one self-contained HTML page that walks a reader through findings:
  the conclusion first, one drawn finding per screen, the detail a layer
  below. Use when the user wants a page, report, explainer, write-up, deck or
  "something visual" made from material such as research, a plan, a review, a
  spec or data. Not for Markdown documents (use technical-writer) or for
  interface code a team will maintain.
allowed-tools:
  - Read
  - Write
  - Edit
  - Bash
  - Grep
  - Glob
metadata:
  group: write
---

# rich-page

A page translates what an agent knows into what a person can take in. Its reader is busy, new to the subject, and about to decide something. The page works when that reader can retell its story after one scroll, and can then dig into any finding and find its detail still there.

The page is an **argument**, drawn. This skill fixes how the page reads. How it looks is yours to invent, new for every page.

## Three layers

Every finding lives at three depths, and the reader chooses how deep to go:

- **Glance**: the finding as one sentence.
- **Look**: the one drawing that proves the sentence.
- **Dig**: the detail behind it: figures, names, conditions, caveats, evidence.

Glance and look are loud and own the screen. Dig is quiet and within reach. Density belongs in the dig layer and in the reference part at the end.

## Steps

1. **Write the spine before any design.** In a scratch file, write the page's conclusion as one sentence, then the findings a newcomer needs to believe it, each as one sentence, in the order they need them. Seven findings at most: a finding earns its place when the conclusion would fall without it. Then file every other fact, figure and decision in the material under the finding it supports, as that finding's dig layer, or on a reference list. Done when the sentences read top to bottom tell the whole story, and everything in the material sits under a finding or on the reference list. When the material does not let you write the conclusion sentence, ask who reads the page and what they will decide from it; otherwise build without asking.

2. **Open on the conclusion and a picture of the whole.** The first screen says the conclusion sentence large, and beside or under it shows one overview drawing of the entire argument: how the system fits together, where the path leads, what changes between before and after, where things rank, what each branch of a choice costs. The rest of the page walks through that drawing part by part. The first screen holds these two things and the least context a newcomer needs, so a reader takes it in within five seconds.

3. **Give each finding its own screen.** Its sentence is the heading. With it goes the one visual that proves that sentence, with the proof marked on the visual itself: the bar that matters highlighted, the threshold drawn, a note pointing at the gap. A line of prose carries the reader to the next finding by saying why it follows.

4. **Invent each visual from its claim.** Ask what the sentence asserts (a share of a whole, a gap between two things, a change over time, a chain of dependency, a place, a mechanism) and draw the form that makes that assertion visible at a glance. Draw it yourself in SVG, canvas or 3D when a stock chart would only approximate it. When the claim is about movement (messages passing through a system, the steps of a process, a state changing), animate the thing happening, and give it a resting frame that already makes the point.

5. **Put each finding's dig layer within reach.** Choose per finding where its detail lives: in smaller type under the visual, on the marks themselves (hover or tap a bar or a node), in a column beside the drawing, behind a labelled fold, or in the reference part with a pointer from the finding. A reader who wants the detail sees that it is there; a reader who does not passes it without slowing.

6. **End with the reference part.** The reference list becomes the page's last part, under a heading that says it is for lookup: full tables, every-item lists, boards and maps.

7. **Take the look from the subject.** Typeface, colour and motif come from the subject's own world, so that pages on two subjects look unrelated. The reader's stated preferences (theme, language) come first.

8. **Read it as the reader.** Run `node <this skill's directory>/scripts/shoot.mjs page.html shots` (Node 22 or newer, and Chrome or Chromium). It saves every desktop screen in scroll order, the first phone screens, and `shots/shots.json` with what code can establish. Read the screenshots in order, and judge from them alone. Fix and shoot again until all of these hold:
   - The first screen states the conclusion and shows the overview drawing, and nothing competes with them.
   - Each screen of the walk-through holds one finding, and the headings alone retell the spine.
   - Every visual has its proof marked on it.
   - Every finding shows where its detail is.
   - The smallest text is 13px, and nothing overlaps, is cut off or is empty.
   - `shots.json` lists no script errors and no sideways overflow on the phone.

   Where Node or Chrome is missing, take the same screenshots with whatever browser tooling the harness offers.

## The file

One `.html` file that works when opened from disk or sent to someone: styles and scripts inline, images as data URIs, libraries from a public CDN at pinned versions. A library that makes the page more visual is worth its import: charts, diagrams, 3D, motion.

Hand over the file's path with the conclusion sentence, and name anything on the page you could not check.

When the reader asks for a PDF, run `scripts/export-pdf.sh page.html` from this skill's directory.
