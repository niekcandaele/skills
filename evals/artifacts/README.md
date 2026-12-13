# Artifact evaluations

Does a builder turn a brief into a page its reader can follow? This measures
the guidance a builder works under, not any one page.

The bar is **story first, depth within reach**: the page opens calmly on its
conclusion and a picture of the whole, walks a busy newcomer through its
findings one at a time, each stated and then shown, and keeps the detail
behind every finding on the page for the reader who digs. How the page looks
is the builder's call and is never graded; pages that all share one look are
a failure of their own.

## Vocabulary

- **Case** — a brief, the sources it points to, and a hidden answer key.
- **Arm** — one version of the guidance: `arms/common.md` plus what
  `arms.json` adds (a guidance file, or a skill from this repository).
- **Trial** — one arm building one case, in a harness home that holds that
  arm's guidance and nothing else.
- **Round** — a named set of trials graded together.

## Commands

```bash
python3 evals/artifacts/run.py build r1 --cases my-case --arms baseline,rich-page
python3 evals/artifacts/run.py shoot r1      # screenshot every page, no model calls
python3 evals/artifacts/run.py grade r1      # judge, quiz, detail and sameness
python3 evals/artifacts/run.py report r1     # table, report.json, picks.html
python3 evals/artifacts/run.py carry r1 r2   # r1's picked pages face r2's guidance
python3 evals/artifacts/run.py calibrate     # grade the pages with known verdicts
```

Needs `python3`, `node` 22 or newer, `google-chrome` and a logged-in `claude`
CLI. Builds and grades use the local subscription; `shoot` and `report` call
no model. `build` and `grade` skip trials that already have a result, so a
round can be extended or resumed; `grade --redo judge,depth` grades those
parts again after a rubric or key change.

## Where things live

Cases, built pages, screenshots and grades stay out of the repository, under
`$SKILL_EVALS_STATE` or `~/.local/state/skill-evals/artifacts`:

```
cases/<case>/brief.md      what the builder receives: reader, story, findings, no design
cases/<case>/sources/      the evidence the brief points to
cases/<case>/key.json      hidden: conclusion, next_step, questions [{q, a}]
cases/<case>/depth.json    hidden: questions [{q, a, where}] about second-level detail
calibration/<name>/page.html   pages whose verdict the maintainer already gave
rounds/<round>/<case>/<arm>/   page.html, build.json, shots/, judge.json, quiz.json, depth.json
rounds/<round>/picks.json      the maintainer's picks: {"<case>": "<letter on picks.html>"}
```

Cases come from real work and hold private material, which is why they are
not committed. A brief states who reads the page, the story, and every
finding, number and decision the reader should see. It says nothing about
layout, sections, chart types, libraries or skills.

## How a trial is isolated

Each trial gets a fresh `HOME` and `CLAUDE_CONFIG_DIR` holding only the
login (a symlink) and the arm's skill, if it has one. The arm's guidance is
appended to the system prompt, because a `CLAUDE.md` in an overridden config
directory was not loaded when probed. The maintainer's own instructions,
installed skills and MCP servers never reach a builder. The harness's
built-in skills do, in every arm alike. A builder receives a named few
environment variables (`PASSED_ENV` in `run.py`) and none of the rest. It
still works with your login and may run shell commands, so build only cases
you wrote yourself. A skill arm builds with the skill as
it stands in the checkout; the copy each trial used stays in its
`claude-home/skills/`.

## How a page is graded

`shoot.mjs`, the script the `rich-page` skill gives its builders, renders the
page as a reader who never clicks would see it: one screenshot per screen in
scroll order, with reduced motion on and the page scrolled through once so
anything revealed on scroll is revealed.

1. **Story** (`rubric.md`, 22 points) — a judge reads the screenshots and
   scores eleven criteria with quoted evidence.
2. **First screen** (2 points) — a reader sees only the first screen and
   states the conclusion; it is marked against the key.
3. **Quiz** (8 points) — a reader sees every screen and answers the key's
   questions. This checks that the story survived the build. It does not
   measure ease: a model reads a dense board as easily as a clear page.
4. **Detail** (10 points, twice) — a reader answers the depth key's
   questions about second-level detail. `held` reads everything the page
   holds, shown or behind a click; `seen` reads only the screenshots. A low
   `held` means the builder dropped detail; a gap between the two means the
   detail sits behind interaction.
5. **Sameness** (0 to 3 per arm) — a judge sees every page one arm built
   and says whether they share a look. The reading order is asked of every
   page and does not count. Lower is better.
6. **Facts** — script errors, sideways overflow at phone width, dark ground.

The judge is only trusted while it agrees with the maintainer. `calibrate`
grades pages with a known human verdict, and `report` writes `picks.html`, a
shuffled, unlabelled page for the maintainer's own choice per case. Save the
picks as `picks.json` in the round and `report` ranks each picked page by
its story score. When the picks and the story scores disagree, fix the
rubric before reading anything into the scores.
