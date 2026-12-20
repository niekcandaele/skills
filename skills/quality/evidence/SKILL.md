---
name: evidence
description: >-
  The evidence store contract: where verification evidence (screenshots, before/after
  pairs, command output, error text, HTTP responses) is saved, the entry format, and the
  freshness rule. Use when any verification, exercise, test run, or debugging session
  should leave proof a PR reviewer can see, or when composing a PR's Testing Plan from
  that proof.
metadata:
  group: quality
---

# Evidence store

Verification that leaves no evidence gets done twice: once by the agent, once more by
the reviewer who cannot see what the agent saw. The **evidence store** is where every
capture lands so that `create-pr` can put it in the PR's Testing Plan. A capture skill
writes to the store; `create-pr` reads it and publishes. This file is the contract both
sides share.

## Where it lives

```
$XDG_STATE_HOME/evidence/{project}/{change_key}/
  files/            screenshots (.png), output excerpts (.txt), responses (.json)
  entries/{id}.json one evidence entry per file set
```

Fall back to `~/.local/state/evidence/...`, then `~/.evidence/...`. Never inside the
repository, because captures would land in the diff under review; never in `/tmp`,
because a reboot between verification and PR creation would destroy the proof.

- `project` — the base repository as `owner-repo`: the `upstream` remote when one is
  configured, otherwise `origin`. A fork and its parent then share one store.
- `change_key` — the current branch name with `/` replaced by `--`
  (`feature/pr-evidence` → `feature--pr-evidence`).

Any skill can work the path out from the checkout, so nothing has to be passed around.
A caller that runs a skill in another checkout (a merge-base worktree, a sub-agent's
worktree) passes `--evidence-dir=<path>` instead, and that path wins. With no branch
(detached HEAD) and no `--evidence-dir`, there is no store: capture into a temporary
directory, report the files by path, and write no entries.

Directory mode 0700, files 0600. When creating a store, prune `{change_key}` directories
whose newest entry is older than 30 days.

## Entries

One JSON file per entry, written once and never edited. Skills running in parallel
each write their own files, so there is no shared manifest to race on. Name it
`{capturer}-{UTC yyyymmddThhmmss}-{4 random hex}.json`, and create it exclusively: if
the name exists, draw a new suffix.

```json
{
  "id": "exerciser-20261107T141502-a3f9",
  "claim": "Saving a record keeps it after a page reload",
  "kind": "screenshot",
  "files": ["files/record-saved-1440-a3f9-after.png"],
  "before": "files/record-saved-1440-a3f9-before.png",
  "command": "playwright: /records/42 → click Save → reload",
  "headSha": "<full SHA the capture ran against>",
  "dirty": false,
  "result": "pass"
}
```

- `claim` — the behavior this proves, worded as a Testing Plan check a human could run.
  It is the join key `create-pr` matches on. When a caller hands over an exact check
  list, copy each check's wording verbatim; otherwise write the user-visible behavior,
  not the internal step.
- `kind` — `screenshot` | `recording` | `output` | `log` | `http`.
- `files` — paths relative to the store.
- `before` — the matching capture from before the change, or `"new-feature"` when there
  was nothing to capture, or `null` when the kind has no meaningful before (a test-suite
  count).
- `command` — what produced it, exact enough to re-run.
- `dirty` — `true` when the working tree had uncommitted changes during the capture.
- `result` — `pass` | `fail` | `observed` (captured without a pass/fail judgement).

## Capturing

**Screenshots** are named `{slug}-{width}-{suffix}-{before|after}.png`, where `{suffix}`
is the entry's random suffix, so a later round never overwrites a file an older entry
points at. Capture full-page at the viewports the change affects.

**Output** is an excerpt: the command line, the summary counts, the failing assertion
with its stack frame, the response body. Ten meaningful lines beat a ten-thousand-line
log a reviewer will never open. Keep the full log beside it as a second file only when
the excerpt cannot stand alone.

**Terminal screenshots** prove output whose look is the claim: color, alignment, layout,
a prompt, a TUI, a statusline. Plain output (a printed value, an exit code, a test count)
stays an excerpt, because text a reviewer can search and copy beats a picture of it.
Render the terminal with VHS (`vhs`, which drives `ttyd`, `ffmpeg` and a headless Chrome)
from a tape saved as `files/{slug}-{width}-{suffix}-after.tape`, where `{width}` is the
tape's `Set Width`. Its before twin, `-before.tape`, is identical but for its output paths. Run each tape from
its own checkout (the branch, or the merge-base worktree) and set the entry's `command` to
`cd <checkout> && vhs <store>/files/{slug}-{width}-{suffix}-after.tape`, so the tape is
the recipe to reproduce it. A re-run is a new capture: copy the tape under a new suffix,
change its output paths to match, and write a new entry:

```tape
Set Shell bash
Set Width 1000
Set Height 400
Set FontSize 18
Set TypingSpeed 10ms
Hide
Type `export HOME=$(mktemp -d) && cp -r config/my-cli "$HOME/.my-cli"`
Enter
Ctrl+L
Show
Type `./bin/my-cli status; echo "cap""tured"`
Enter
Wait+Screen /captured/
Screenshot "/abs/store/files/status-1000-a3f9-after.png"
```

- **Run the checkout's own code.** The tape's commands run in the current directory, so
  call the checkout's build or script by relative path (`./bin/my-cli`, `go run .`) and
  copy the checkout's config into the scratch `HOME`. A command found on `PATH`, or config
  read from the real `HOME`, is the same in both checkouts and makes before and after
  identical.
- **Wait on a marker** the typed line cannot match: split it in the command
  (`"cap""tured"`) and wait with `Wait+Screen`. A plain `Wait` reads only the last line,
  which is the prompt again by the time the output has printed.
- **Keep setup off screen**: `Hide`, the setup, `Enter`, `Ctrl+L`, `Show`. `Hide` stops
  frames but leaves the typed text on screen; `Ctrl+L` clears it.
- **Quote absolute paths.** The tape parser splits an unquoted path at `-`.
- **Fix the size.** Keep Width, Height and FontSize identical for before and after, and
  make Height hold the whole command and its output; anything taller scrolls off the
  screenshot.
- **Look at the PNG** before writing the entry. It must show the claim, and a tape that
  timed out writes no file.

The PNG is `kind: screenshot`, paired with its before capture like a browser screenshot.
When motion or interaction is the claim (a prompt answered, a live redraw), add
`Output "/abs/store/files/{slug}-{width}-{suffix}-after.gif"` to the after tape (without
`Output`, VHS writes no GIF) and record the GIF as `kind: recording` with `before: null`;
the PNG pair carries the comparison.

When `vhs` or a tool it drives (`ttyd`, `ffmpeg`, Chrome) is missing or fails to start,
capture an excerpt instead, and record its real command with the reason appended:
`<command>  # terminal screenshot unavailable: <reason>`. An excerpt cannot show how output
looks, so give that entry `result: "observed"`: the visual claim stays unverified until a
human or a later screenshot checks it.

**Before captures** are the default whenever the change alters something that existed at
the merge base: a reviewer judges a change by comparing it. Capture the same view or
command against the merge base in a scratch worktree, with `--evidence-dir` pointing at
this store. The user's `wt` helper is present only when `wt new --help` and `wt rm --help`
both succeed (Worktrunk also installs a `wt`, with different commands). With the helper,
create the worktree with `wt new <scratch-name> --base <merge-base>`; it prints the path.
Otherwise run
`dir=$(mktemp -d) && git worktree add --detach "$dir" <merge-base> && echo "$dir"`.
Record the printed path for the captures and the cleanup: shell variables do not survive
between tool calls. Remove it once the captures are saved: `wt rm <path>` (it snapshots the
working state first), else `git worktree remove --force <path>` then `git worktree prune`.
Run the two instances one at a time: stop the current app, start the merge-base one,
capture, stop it, and restart the current one. Two copies of one app collide on
ports and share database state. Record `before: "new-feature"` when the thing did not
exist at the merge base, and say so in the claim. When there is no merge base (a
non-branch scope) or the before instance cannot be run, record `before: null` and state
why in the entry's `command`.

Write the entry only after its files exist, so an entry never points at a missing file.

## Freshness

An entry is **fresh** when its `headSha` equals the head the PR shows and `dirty` is
`false`. Anything else proved something about code that is not what the PR contains. It
is a hint for what to capture again, not proof. `create-pr` presents only fresh entries
as verified.

## Returning to a caller

Capture skills report entry ids, not file contents. The caller's context stays lean,
and the proof is still on disk for `create-pr` to read.

## Publishing

`create-pr` publishes. It reads the fresh entries, uploads their files through its
forge binding's `attach` operation, and embeds them in the Testing Plan. A capture skill
never uploads anything itself.
