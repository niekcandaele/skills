---
name: google-flow
description: >-
  Make video clips and photoreal or stylised stills with Google Flow (Veo, Omni, Nano Banana)
  on the user's own Flow subscription, through gflow-cli. Use when the user asks for a
  generated video, for a still to film or to keep, or to animate, extend or upscale a Flow
  clip.
metadata:
  group: write
---

# Google Flow

`gflow` (the unofficial `gflow-cli`) drives Google Flow with the user's signed-in session and spends their Flow credits. Work like a director: a brief, a storyboard of stills, the user's pick, then film. A few clips worth keeping beat many cheap ones.

Every command below follows three conventions:

- `$WD` is the absolute path of `scripts/with-display.sh` in this skill's folder. Every command that generates, extends or upscales runs through it: it supplies the display those commands need.
- `--project <id>` and an absolute output folder on every call (`--out` for images and upscales, `--out-dir` for videos).
- `--json` on every `image` and `video` command: the result is on stdout, logs are on stderr. The saved file is `images[].local_path` for a still, `local_path` for a clip, `path` for an upscale. The Flow id is `images[].media_name` for a still, `media_id` for a clip.

## 1. Check the setup

Run `gflow auth status` (it probes the live session: allow two minutes) and `gflow credits user`. Both succeed: note the balance and go on.

- `auth status` fails: run `gflow auth renew` once and check again.
- Still failing, or `gflow` missing: tell the user that gflow-cli must be installed and signed in once in a visible browser (`flow-login` when that command is on the PATH, else `gflow auth login --browser chrome`), and stop. Signing in is the owner's to do.

## 2. Open a project

One Flow project per piece of work:

```bash
GFLOW_CLI_WIRE_WRITES=1 gflow project create --name "<short title>" -o json
```

Done when you hold its `project_id`. A call without `--project` makes gflow create a project through Flow's page, which fails (exit 23).

## 3. Storyboard

Draft 2 to 4 stills that differ in a way the user can choose between (framing, style, light): one call per still, each with its own prompt. Stills cost no credits.

```bash
"$WD" gflow image t2i "<prompt>" --aspect 16:9 --project <id> --out <dir> --json
```

Write each prompt as a shot description: subject, action, setting, light, lens and camera, style. Look at each still yourself and redraft one that misses the brief. Then show the stills to the user and **wait for their pick**. Done when the user has named a still, or asked for another round.

For an image-only request the pick is the deliverable; `"$WD" gflow image upscale <media_name> --scale 2k --project <id> --out <dir> --json` finishes it.

## 4. Film

Animate the picked still by its Flow id, so nothing is uploaded. The still fixes the look, so the prompt describes motion, camera and sound only. Every clip gets an audio track, so say what should be heard. Quote the call first (see Money).

```bash
"$WD" gflow video i2v <media_name> "<motion, camera, sound>" \
  --aspect 16:9 --duration 8 --max-credits <quote> --project <id> --out-dir <dir> --json
```

Done when the file at `local_path` exists, `gflow credits user` has dropped by the quote, and the quote is added to the request's running total.

- Always pass `--duration`: without it the clip's length is not predictable.
- `--model` picks another model; `gflow models list` shows the live ones and their longest clip. Quote the alternatives, and let the user choose when the prices differ.
- Longer: `"$WD" gflow video extend <media_id> "<what happens next>" --duration <s> --max-credits <quote> --project <id> --yes --json`. The result lands in gflow's own output folder; its path is in the JSON.
- An image file of the user's own takes the place of the id. Its first upload stops with exit 46.
- Text-to-video (`gflow video t2v`, same options) only when no still is wanted.

## 5. Review, finish, deliver

Read the clip's length and height with `ffprobe`, pull three frames (start, middle, end) as PNG with `ffmpeg`, and look at them. A clip to deliver is 720p or better, and its frames show the intended subject and action, with any text legible. Regenerate a clip that falls short, or report it.

Then `"$WD" gflow video upscale <media_id> --scale 1080p --project <id> --out <dir> --json`, and show the file to the user. Done when the user has the file's path, the credits spent and the balance left.

## Money

- **Quote first.** A `video` command with `--max-credits 0` exits 45 and returns Flow's price in `error.quoted` without spending. Prices differ per plan and model, so the quote is the only price to trust. Then run the command with `--max-credits` set to that quote.
- **Ask first** when the quote takes the request's running total past 250 credits, or past the budget the user gave. Ask too when the quote is above the machine's cap (`gflow config get GFLOW_CLI_MAX_CREDITS`): `--max-credits` overrides that cap, and going above it is the owner's call, as is `--no-max-credits`.
- Upscales take no `--max-credits`. 1080p video and 2K image upscales cost nothing at the time of writing. A 4K upscale is charged without a quote: run one only when the user asked for 4K.

## Pacing

One generation at a time, stills included, at least 45 seconds apart. A paid call that failed with `"charged": "no"` may be sent again. After `"yes"` or `"maybe"`, compare `gflow credits user` with the balance noted before, report it, and send again only when the user says so.

## When it fails

Errors carry `error.detail`, `error.remediation_hint` and `error.charged`.

| Exit | Meaning | Do |
|---|---|---|
| 10 | Flow refused as unusual activity; nothing charged | Stop generating, tell the user, try again after 30 to 60 minutes |
| 11 | Profile busy with another call, or an option Flow rejects | Wait for the running call; read `error.detail` |
| 23 | Flow's page changed under gflow | Stop and tell the user a newer gflow-cli may be needed |
| 28 | No display, or Flow's editor unreachable; nothing charged | Run it through `$WD`; already through it: stop as for 23 |
| 45 | With `--max-credits 0`: the quote. Otherwise the price passed the cap; nothing charged | Apply Money |
| 46 | Flow wants the owner to confirm their rights to an upload | Stop and relay `error.remediation_hint`; the confirmation is the owner's to give |

Anything else: `gflow docs --search "<question>"` searches the documentation bundled with the installed version, offline.
