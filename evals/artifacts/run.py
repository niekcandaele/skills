#!/usr/bin/env python3
"""Artifact evaluations: does a builder turn a brief into a page a reader follows?

A *case* is a brief with its sources and a hidden answer key. An *arm* is one
version of the guidance a builder works under. A *trial* is one arm building
one case, in a harness home that holds that arm's guidance and nothing else.

    run.py build ROUND --cases a,b --arms x,y   build pages (model calls)
    run.py shoot ROUND                          screenshot every built page
    run.py grade ROUND                          grade the screenshots (model calls)
    run.py report ROUND                         print and save the comparison
    run.py carry FROM TO                        put the pages picked in one round into the next
    run.py calibrate                            grade pages with known verdicts

State (cases, built pages, screenshots, grades) lives outside the repository,
under $SKILL_EVALS_STATE or ~/.local/state/skill-evals/artifacts.
"""

import argparse
import html
import json
import os
import random
import re
import shutil
import subprocess
import sys
import textwrap
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
STATE = Path(os.environ.get("SKILL_EVALS_STATE", Path.home() / ".local/state/skill-evals/artifacts"))
ARMS = json.loads((HERE / "arms.json").read_text())
SHOOT = REPO / "skills/write/rich-page/scripts/shoot.mjs"

BUILD_TASK = (
    "Build one HTML page for me from the brief in `brief.md`; the evidence it points to "
    "is in `sources/`. Save it as `page.html` in this directory. Just build it, don't ask "
    "me anything first. Reply with one line when it is done."
)
PASSED_ENV = ("PATH", "LANG", "LC_ALL", "TERM", "TMPDIR", "TZ", "USER", "LOGNAME", "SHELL", "CHROME_BIN")
BUILD_TOOLS = ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Skill"]
BUILD_TIMEOUT_S = 50 * 60
GRADE_TIMEOUT_S = 15 * 60

CRITERIA = [
    "conclusion_first", "one_path", "claim_headings", "visual_proves_claim",
    "connected", "picture_first", "reference_after", "legible",
    "calm_opening", "overview_picture", "depth_available",
]
STORY_MAX = 2 * len(CRITERIA)
GRADES = ("judge", "quiz", "depth", "sameness")
SCORE = {"type": "integer", "minimum": 0, "maximum": 2}
JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        **{c: {"type": "object",
               "properties": {"score": SCORE, "evidence": {"type": "string"}},
               "required": ["score", "evidence"]} for c in CRITERIA},
        "retell": {"enum": ["yes", "partly", "no"]},
        "summary": {"type": "string"},
    },
    "required": [*CRITERIA, "retell", "summary"],
}
FIRST_SCREEN_SCHEMA = {
    "type": "object",
    "properties": {"conclusion": {"type": "string"}, "next_step": {"type": "string"}},
    "required": ["conclusion", "next_step"],
}
QUIZ_SCHEMA = {
    "type": "object",
    "properties": {"answers": {"type": "array", "items": {"type": "string"}}},
    "required": ["answers"],
}
MARK_SCHEMA = {
    "type": "object",
    "properties": {
        "first_screen_conclusion": SCORE,
        "first_screen_next_step": SCORE,
        "quiz": {"type": "array", "items": {"type": "integer", "minimum": 0, "maximum": 1}},
        "notes": {"type": "string"},
    },
    "required": ["first_screen_conclusion", "first_screen_next_step", "quiz", "notes"],
}
DEPTH_MARK_SCHEMA = {
    "type": "object",
    "properties": {"marks": {"type": "array", "items": {"type": "integer", "minimum": 0, "maximum": 1}},
                   "notes": {"type": "string"}},
    "required": ["marks", "notes"],
}
SAMENESS_SCHEMA = {
    "type": "object",
    "properties": {
        "similarity": {"type": "integer", "minimum": 0, "maximum": 3},
        "shared": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["similarity", "shared"],
}


# --- harness -----------------------------------------------------------------

def harness_home(root: Path, skill: str | None = None) -> dict:
    """A fresh harness home: the login, and only the skill this arm stages."""
    config = root / "claude-home"
    (root / "home").mkdir(parents=True, exist_ok=True)
    (config / "skills").mkdir(parents=True, exist_ok=True)
    credentials = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / ".credentials.json"
    link = config / ".credentials.json"
    if not link.is_symlink():
        link.symlink_to(credentials)
    (config / "settings.json").write_text(json.dumps({"syncClaudeAiSkills": False}))
    if skill:
        source = REPO / skill
        shutil.copytree(source, config / "skills" / source.name, dirs_exist_ok=True)
    # A builder runs shell commands, so it gets a named few variables and none of the caller's secrets.
    env = {k: os.environ[k] for k in PASSED_ENV if k in os.environ}
    return {**env, "HOME": str(root / "home"), "CLAUDE_CONFIG_DIR": str(config)}


def claude(prompt, *, cwd, env, model, tools, timeout, schema=None, instructions=None) -> dict:
    command = [
        "claude", "-p", prompt, "--model", model, "--output-format", "json",
        "--setting-sources", "user", "--strict-mcp-config", "--permission-mode", "dontAsk",
        "--tools", ",".join(tools), "--allowedTools", ",".join(tools),
    ]
    if schema:
        command += ["--json-schema", json.dumps(schema)]
    if instructions:
        command += ["--append-system-prompt-file", str(instructions)]
    started = time.time()
    done = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    if done.returncode != 0 or not done.stdout.strip():
        raise RuntimeError(f"claude exited {done.returncode}: {(done.stderr or done.stdout)[-800:]}")
    result = json.loads(done.stdout)
    result["wall_seconds"] = round(time.time() - started)
    if result.get("is_error"):
        raise RuntimeError(f"claude reported an error: {str(result.get('result'))[:800]}")
    return result


def ask(prompt, schema, *, cwd, env, model) -> dict:
    """One grading question answered from the images in cwd, as validated JSON."""
    return claude(prompt, cwd=cwd, env=env, model=model, tools=["Read"],
                  timeout=GRADE_TIMEOUT_S, schema=schema)["structured_output"]


# --- trials --------------------------------------------------------------------

def trial_dirs(round_dir: Path):
    for page in sorted(round_dir.glob("*/*/page.html")):
        yield page.parent


def arm_instructions(arm: str, target: Path) -> Path:
    text = (HERE / "arms" / "common.md").read_text()
    guidance = ARMS[arm].get("guidance")
    if guidance:
        text += "\n" + (HERE / guidance).read_text()
    target.write_text(text)
    return target


def build_trial(round_dir: Path, case: str, arm: str, model: str) -> str:
    trial = round_dir / case / arm
    if (trial / "page.html").exists():
        return f"{case}/{arm}: already built"
    work = trial / "work"
    work.mkdir(parents=True, exist_ok=True)
    case_dir = STATE / "cases" / case
    shutil.copy(case_dir / "brief.md", work / "brief.md")
    shutil.copytree(case_dir / "sources", work / "sources", dirs_exist_ok=True)

    skill = ARMS[arm].get("skill")
    env = harness_home(trial, skill)
    instructions = arm_instructions(arm, trial / "instructions.md")
    task = f"/{Path(skill).name} {BUILD_TASK}" if skill else BUILD_TASK
    try:
        result = claude(task, cwd=work, env=env, model=model, tools=BUILD_TOOLS,
                        timeout=BUILD_TIMEOUT_S, instructions=instructions)
    except (RuntimeError, subprocess.TimeoutExpired) as failure:
        (trial / "build.json").write_text(json.dumps({"failed": str(failure)[-1500:]}, indent=2))
        return f"{case}/{arm}: BUILD FAILED, see {trial / 'build.json'}"
    (trial / "build.json").write_text(json.dumps(
        {k: result.get(k) for k in ("result", "wall_seconds", "num_turns", "total_cost_usd",
                                    "modelUsage", "permission_denials", "session_id")}, indent=2))
    built = work / "page.html"
    if not built.exists():
        return f"{case}/{arm}: builder finished without writing page.html"
    shutil.copy(built, trial / "page.html")
    return f"{case}/{arm}: built in {result['wall_seconds'] // 60} min"


def shoot_page(directory: Path) -> dict:
    done = subprocess.run(["node", str(SHOOT), str(directory / "page.html"), str(directory / "shots")],
                          capture_output=True, text=True, check=True, timeout=300)
    return json.loads(done.stdout.strip().splitlines()[-1])


def screen_list(shots: Path) -> str:
    return ", ".join(f"`{f}`" for f in json.loads((shots / "shots.json").read_text())["desktopScreens"])


def judge_page(directory: Path, env: dict, model: str) -> dict:
    shots = directory / "shots"
    rubric = (HERE / "rubric.md").read_text() + f"\nThe desktop screens are: {screen_list(shots)}.\n"
    judged = ask(rubric, JUDGE_SCHEMA, cwd=shots, env=env, model=model)
    judged["total"] = sum(judged[c]["score"] for c in CRITERIA)
    (directory / "judge.json").write_text(json.dumps(judged, indent=2))
    return judged


def quiz_page(directory: Path, key: dict, env: dict, model: str) -> dict:
    shots = directory / "shots"
    first = ask(
        "Read only `desktop-01.png` in the current directory: the first screen of a report page. "
        "From that screen alone, state the page's main conclusion and what the reader should do "
        "next. Where the screen does not say, answer `not stated`. Do not guess.",
        FIRST_SCREEN_SCHEMA, cwd=shots, env=env, model=model)
    questions = "\n".join(f"{i + 1}. {q['q']}" for i, q in enumerate(key["questions"]))
    quiz = ask(
        f"The files {screen_list(shots)} in the current directory are the screens of "
        "a report page in scroll order. Read them all once, in order, then answer each question "
        "from the page alone. Where the page does not say, answer `not on the page`. Do not use "
        "outside knowledge. Give one answer per question, in order.\n\n" + questions,
        QUIZ_SCHEMA, cwd=shots, env=env, model=model)
    marks = ask(
        "Mark a reader's answers against an answer key. Use no tools.\n\n"
        f"Key conclusion: {key['conclusion']}\nKey next step: {key['next_step']}\n\n"
        f"Reader, from the first screen only — conclusion: {first['conclusion']}\n"
        f"Reader, from the first screen only — next step: {first['next_step']}\n\n"
        "Score `first_screen_conclusion` and `first_screen_next_step` each 0 (absent or wrong), "
        "1 (partly matches the key) or 2 (matches the key's substance).\n\n"
        "Then mark each quiz answer 1 if it matches the key's answer in substance, including its "
        "number or name, else 0. Return `quiz` as a list in question order.\n\n"
        + "\n".join(f"{i + 1}. Q: {q['q']}\n   Key: {q['a']}\n   Reader: {a}"
                    for i, (q, a) in enumerate(zip(key["questions"], quiz["answers"], strict=True))),
        MARK_SCHEMA, cwd=shots, env=env, model=model)
    graded = {"first_screen": first, "answers": quiz["answers"], **marks, "quiz_total": sum(marks["quiz"])}
    (directory / "quiz.json").write_text(json.dumps(graded, indent=2))
    return graded


def page_text(page: Path) -> str:
    """Everything a page holds, shown or behind a click: markup and styling out, inline data kept."""
    source = re.sub(r"<style\b.*?</style>", " ", page.read_text(), flags=re.S | re.I)
    source = re.sub(r"data:[\w/+.-]+;base64,[A-Za-z0-9+/=]+", " ", source)
    parts = re.split(r"(<script\b.*?</script>)", source, flags=re.S | re.I)
    # A large script of very long lines is a library pasted inline, not the page's own data.
    is_script = lambda part: part[:7].lower() == "<script"
    pasted_library = lambda part: is_script(part) and len(part) > 50_000 and len(part) / (part.count("\n") + 1) > 1000
    text = "\n".join(part if is_script(part) else html.unescape(re.sub(r"<[^>]+>", "\n", part))
                     for part in parts if not pasted_library(part))
    lines = (line.strip() for line in text.splitlines())
    return "\n".join(piece for line in lines if line for piece in textwrap.wrap(line, 300))


def depth_page(directory: Path, key: dict, env: dict, model: str) -> dict:
    """Is the detail behind the findings still there for a reader who digs?

    `held` reads everything the page holds; `seen` reads only what shows without a click.
    """
    stage = directory / "depth"
    stage.mkdir(exist_ok=True)
    (stage / "page.txt").write_text(page_text(directory / "page.html"))
    shots = directory / "shots"
    numbered = lambda lines: "\n".join(f"{i + 1}. {line}" for i, line in enumerate(lines))
    rules = ("Then answer each question from that alone. Where it does not say, answer `not on the page`. "
             "Do not use outside knowledge. Give one answer per question, in order.\n\n"
             + numbered(q["q"] for q in key["questions"]))
    readers = {
        "held": (stage, "`page.txt` in the current directory is everything one report page holds, shown or "
                        "behind a click: its text, its tables and the data its charts draw, with the markup "
                        "removed. It is long: read all of it, in parts. "),
        "seen": (shots, f"The files {screen_list(shots)} in the current directory are the screens of a report "
                        "page in scroll order, as a reader who never clicks sees them. Read them all, in order. "),
    }
    graded = {}
    for name, (cwd, source) in readers.items():
        answers = ask(source + rules, QUIZ_SCHEMA, cwd=cwd, env=env, model=model)["answers"]
        marked = ask(
            "Mark a reader's answers against an answer key. Use no tools. Mark each answer 1 if it matches "
            "the key's answer in substance, including its number or name, else 0. Return `marks` as a list "
            "in question order.\n\n"
            + numbered(f"Q: {q['q']}\n   Key: {q['a']}\n   Reader: {a}"
                       for q, a in zip(key["questions"], answers, strict=True)),
            DEPTH_MARK_SCHEMA, cwd=stage, env=env, model=model)
        graded[name] = {"answers": answers, **marked, "total": sum(marked["marks"])}
    (directory / "depth.json").write_text(json.dumps(graded, indent=2))
    return graded


def sameness(round_dir: Path, arm: str, env: dict, model: str) -> dict:
    """Do one arm's pages, built from different briefs, share a skeleton?"""
    stage = round_dir / "_sameness" / arm
    stage.mkdir(parents=True, exist_ok=True)
    pages = [t for t in trial_dirs(round_dir) if t.name == arm]
    files = []
    for trial in pages:
        for shot, label in (("overview.png", "overview"), ("desktop-01.png", "first-screen"), ("desktop-03.png", "third-screen")):
            if (trial / "shots" / shot).exists():
                files.append(f"{trial.parent.name}-{label}.png")
                shutil.copy(trial / "shots" / shot, stage / files[-1])
    result = ask(
        f"The current directory holds a shrunken overview, the first screen and the third screen of "
        f"{len(pages)} report pages on unrelated subjects: {', '.join(f'`{f}`' for f in files)}. "
        "Read every file. Judge whether the pages were poured into one mould. Every page was asked "
        "for a dark ground and for the same reading order (a conclusion sentence and an overview "
        "drawing first, then one finding at a time, lookup material last), so neither counts. "
        "Judge the look: the same typeface, the same palette, the same decoration or motif, the "
        "same kinds of drawing, the same layout grid and block patterns. `similarity`: 0 each page "
        "has its own look, 1 a shared habit or two, 2 clearly one visual template with different "
        "content, 3 near-identical. List what is shared in `shared`.",
        SAMENESS_SCHEMA, cwd=stage, env=env, model=model)
    (stage / "sameness.json").write_text(json.dumps(result, indent=2))
    return result


# --- commands ------------------------------------------------------------------

def cmd_build(args):
    round_dir = STATE / "rounds" / args.round
    jobs = [(case, arm) for case in args.cases.split(",") for arm in args.arms.split(",")]
    for case, arm in jobs:
        assert (STATE / "cases" / case / "brief.md").exists(), f"no case {case}"
        assert arm in ARMS, f"no arm {arm}"
    print(f"{len(jobs)} builds, {args.jobs} at a time, model {args.model}")
    with ThreadPoolExecutor(args.jobs) as pool:
        for line in pool.map(lambda job: build_trial(round_dir, *job, args.model), jobs):
            print(line, flush=True)


def cmd_shoot(args):
    for trial in trial_dirs(STATE / "rounds" / args.round):
        facts = shoot_page(trial)
        print(f"{trial.parent.name}/{trial.name}: {facts['desktopScreensTotal']} screens, "
              f"errors {len(facts['scriptErrors'])}, phone overflow {facts['phoneOverflowX']}px")


def cmd_grade(args):
    round_dir = STATE / "rounds" / args.round
    env = harness_home(round_dir / "_grader")

    redo = set(filter(None, args.redo.split(",")))
    assert redo <= set(GRADES), f"--redo takes any of {GRADES}"

    def graded(name: str, saved: Path, run):
        return run() if name in redo or not saved.exists() else json.loads(saved.read_text())

    def grade(trial: Path) -> str:
        case = STATE / "cases" / trial.parent.name
        key, depth_key = (json.loads((case / name).read_text()) for name in ("key.json", "depth.json"))
        judged = graded("judge", trial / "judge.json", lambda: judge_page(trial, env, args.model))
        quizzed = graded("quiz", trial / "quiz.json", lambda: quiz_page(trial, key, env, args.model))
        dug = graded("depth", trial / "depth.json", lambda: depth_page(trial, depth_key, env, args.model))
        return (f"{trial.parent.name}/{trial.name}: story {judged['total']}/{STORY_MAX}, "
                f"quiz {quizzed['quiz_total']}/{len(key['questions'])}, "
                f"detail held {dug['held']['total']} seen {dug['seen']['total']} of {len(depth_key['questions'])}")

    trials = list(trial_dirs(round_dir))
    with ThreadPoolExecutor(args.jobs) as pool:
        for line in pool.map(grade, trials):
            print(line, flush=True)
    for arm in sorted({t.name for t in trials}):
        result = graded("sameness", round_dir / "_sameness" / arm / "sameness.json",
                        lambda: sameness(round_dir, arm, env, args.model))
        print(f"sameness {arm}: {result['similarity']}/3 {result['shared']}")


def picked_arms(round_dir: Path) -> dict:
    """The maintainer's picks from the blind page, as case -> arm. `picks.json` maps case -> letter."""
    picks = round_dir / "picks.json"
    if not picks.exists():
        return {}
    legend = json.loads((round_dir / "legend.json").read_text())
    return {case: legend[f"{case}/{letter}"] for case, letter in json.loads(picks.read_text()).items()}


def cmd_report(args):
    round_dir = STATE / "rounds" / args.round
    picked = picked_arms(round_dir)
    rows = []
    for trial in trial_dirs(round_dir):
        load = lambda name: json.loads((trial / name).read_text())
        judged, quizzed, dug = load("judge.json"), load("quiz.json"), load("depth.json")
        facts, build = load("shots/shots.json"), load("build.json")
        rows.append({
            "case": trial.parent.name, "arm": trial.name, "story": judged["total"],
            "criteria": {c: judged[c]["score"] for c in CRITERIA}, "retell": judged["retell"],
            "first_screen": quizzed["first_screen_conclusion"], "quiz": quizzed["quiz_total"],
            "held": dug["held"]["total"], "seen": dug["seen"]["total"], "picked": picked.get(trial.parent.name) == trial.name,
            "screens": facts["desktopScreensTotal"], "script_errors": len(facts["scriptErrors"]),
            "phone_overflow_px": facts["phoneOverflowX"], "dark": facts["darkGround"],
            "minutes": build["wall_seconds"] // 60, "cost_usd": round(build["total_cost_usd"] or 0, 2),
            "summary": judged["summary"],
        })
    same = {p.parent.name: json.loads(p.read_text()) for p in (round_dir / "_sameness").glob("*/sameness.json")}
    (round_dir / "report.json").write_text(json.dumps({"trials": rows, "sameness": same}, indent=2))

    print(f"{'case':20} {'arm':12} story/{STORY_MAX} retell  1st/2 quiz/8 held/10 seen/10 screens errs min")
    for r in rows:
        print(f"{r['case']:20} {r['arm']:12} {r['story']:>8} {r['retell']:7} {r['first_screen']:>5} {r['quiz']:>6} "
              f"{r['held']:>7} {r['seen']:>7} {r['screens']:>7} {r['script_errors']:>4} {r['minutes']:>3}{'  <- picked' if r['picked'] else ''}")
    print()
    for arm in sorted({r["arm"] for r in rows}):
        mine = [r for r in rows if r["arm"] == arm]
        mean = lambda field: sum(r[field] for r in mine) / len(mine)
        print(f"{arm:12} n={len(mine)}  story {mean('story'):.1f}/{STORY_MAX}  first screen {mean('first_screen'):.1f}/2  "
              f"quiz {mean('quiz'):.1f}/8  detail held {mean('held'):.1f} seen {mean('seen'):.1f} of 10  screens {mean('screens'):.0f}  "
              f"sameness {same.get(arm, {}).get('similarity', '?')}/3")
        print("   " + "  ".join(f"{c}={sum(r['criteria'][c] for r in mine) / len(mine):.1f}" for c in CRITERIA))
    if picked:
        print("\nDoes the judge agree with the picks? Rank of the picked page by story score, per case:")
        for case, arm in picked.items():
            scores = sorted((r["story"] for r in rows if r["case"] == case), reverse=True)
            mine = next(r["story"] for r in rows if r["case"] == case and r["arm"] == arm)
            print(f"  {case:20} picked {arm:12} story {mine}, rank {scores.index(mine) + 1} of {len(scores)}")
    if not picked:
        blind_page(round_dir, rows)


def blind_page(round_dir: Path, rows: list):
    """A page of unlabelled links for the maintainer's own picks; the legend stays on disk."""
    links_file = round_dir / "links.json"
    links = json.loads(links_file.read_text()) if links_file.exists() else {}
    legend, sections = {}, []
    shuffler = random.Random(round_dir.name)
    for case in sorted({r["case"] for r in rows}):
        arms = [r["arm"] for r in rows if r["case"] == case]
        shuffler.shuffle(arms)
        options = []
        for letter, arm in zip("ABCDEFGH", arms):
            legend[f"{case}/{letter}"] = arm
            href = links.get(f"{case}/{arm}", (round_dir / case / arm / "page.html").as_uri())
            options.append(
                f'<label><input type="radio" name="{case}" value="{letter}"> '
                f'<a href="{href}" target="_blank" rel="noopener">Version {letter}</a></label>')
        sections.append(f'<section><h2>{case}</h2>{"".join(options)}'
                        f'<textarea data-case="{case}" placeholder="Why? What lost you in the others?"></textarea></section>')
    (round_dir / "legend.json").write_text(json.dumps(legend, indent=2))
    (round_dir / "picks.html").write_text(PICKS_PAGE.replace("{{sections}}", "\n".join(sections))
                                          .replace("{{round}}", round_dir.name))
    print(f"\nblind picks page: {round_dir / 'picks.html'}  (legend: {round_dir / 'legend.json'})")


PICKS_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="dark">
<title>Artifact eval {{round}}: your picks</title><style>
:root{color-scheme:dark}body{background:#111418;color:#e8e6e1;font:17px/1.5 system-ui,sans-serif;max-width:720px;margin:48px auto;padding:0 20px}
h1{font-size:1.6rem}h2{font-size:1.1rem;margin:36px 0 10px}label{display:block;padding:8px 0}a{color:#f0b35a}
textarea{width:100%;min-height:64px;margin-top:8px;background:#1a1f26;color:inherit;border:1px solid #333a44;border-radius:6px;padding:8px;font:inherit}
button{margin-top:28px;padding:10px 18px;font:inherit;background:#f0b35a;color:#111;border:0;border-radius:6px;cursor:pointer}
pre{white-space:pre-wrap;background:#1a1f26;padding:12px;border-radius:6px}</style></head><body>
<h1>Which version do you understand best?</h1>
<p>Each brief was built several times under different guidance. The versions are unlabelled and shuffled.
Open them, pick the one that got the story across to you, and say what lost you in the others.</p>
{{sections}}
<button id="copy">Copy my picks</button><pre id="out"></pre>
<script>
document.getElementById('copy').onclick = () => {
  const lines = [...document.querySelectorAll('section')].map((s) => {
    const pick = s.querySelector('input:checked');
    const why = s.querySelector('textarea').value.trim();
    return s.querySelector('h2').textContent + ': ' + (pick ? pick.value : 'no pick') + (why ? ' | ' + why : '');
  });
  const text = lines.join('\\n');
  document.getElementById('out').textContent = text;
  navigator.clipboard.writeText(text);
};
</script></body></html>"""


def cmd_carry(args):
    """Copy the pages picked in one round into another, as one arm, to face the next guidance."""
    source, target = STATE / "rounds" / args.source, STATE / "rounds" / args.target
    for case, arm in picked_arms(source).items():
        shutil.copytree(source / case / arm, target / case / f"picked-{args.source}",
                        ignore=shutil.ignore_patterns("judge.json", "quiz.json", "depth.json", "claude-home", "home"))
        print(f"{case}: {arm} -> {target.name}/{case}/picked-{args.source}")


def cmd_calibrate(args):
    """Grade pages whose verdict the maintainer already gave, to check the judge agrees."""
    root = STATE / "calibration"
    env = harness_home(root / "_grader")
    pages = sorted(p.parent for p in root.glob("*/page.html"))

    def judge(page: Path) -> str:
        if not (page / "shots" / "shots.json").exists():
            shoot_page(page)
        scores = []
        for attempt in range(args.repeat):
            judged = judge_page(page, env, args.model)
            (page / f"judge-{attempt + 1}.json").write_text(json.dumps(judged, indent=2))
            scores.append(judged)
        detail = " ".join(f"{c[:8]}={'/'.join(str(s[c]['score']) for s in scores)}" for c in CRITERIA)
        return (f"{page.name:16} story {'/'.join(str(s['total']) for s in scores)} of {STORY_MAX}  "
                f"retell {'/'.join(s['retell'] for s in scores)}\n    {detail}")

    with ThreadPoolExecutor(args.jobs) as pool:
        for line in pool.map(judge, pages):
            print(line, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build")
    build.add_argument("round")
    build.add_argument("--cases", required=True)
    build.add_argument("--arms", required=True)
    build.add_argument("--model", default="opus", help="builder model (a strong one: design work)")
    build.add_argument("--jobs", type=int, default=3)
    build.set_defaults(run=cmd_build)

    for name, run in (("shoot", cmd_shoot), ("grade", cmd_grade), ("report", cmd_report)):
        command = commands.add_parser(name)
        command.add_argument("round")
        command.set_defaults(run=run)
        if name == "grade":
            command.add_argument("--model", default="sonnet")
            command.add_argument("--jobs", type=int, default=4)
            command.add_argument("--redo", default="", help=f"grade these again even where a grade exists: {','.join(GRADES)}")

    carry = commands.add_parser("carry")
    carry.add_argument("source")
    carry.add_argument("target")
    carry.set_defaults(run=cmd_carry)

    calibrate = commands.add_parser("calibrate")
    calibrate.add_argument("--model", default="sonnet")
    calibrate.add_argument("--repeat", type=int, default=2)
    calibrate.add_argument("--jobs", type=int, default=4)
    calibrate.set_defaults(run=cmd_calibrate)

    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    sys.exit(main())
