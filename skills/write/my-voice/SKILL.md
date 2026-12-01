---
name: my-voice
description: Generate speech in the user's own cloned voice (ElevenLabs). Use when the user wants narration, a voiceover or an audio version of a text "in my voice", for example for demo and explainer videos.
metadata:
  group: write
---

# My voice

The user has a trained ElevenLabs voice clone of their own voice. `scripts/speak.py` in this skill's folder turns text into an MP3 in that voice. Voice IDs and settings live in `~/.config/my-voice/config.toml`; read its `note` fields for what each voice is good at.

## Generate speech

```bash
scripts/speak.py script.txt -o narration.mp3           # text file
echo "One short line." | scripts/speak.py -o line.mp3  # stdin
scripts/speak.py script.txt -o narration.mp3 --turbo   # half the credits, slightly lower quality
scripts/speak.py script.txt -o nl.mp3 --voice <name>   # another voice from config.toml
scripts/speak.py --check                               # setup and key, spends no credits
```

The script splits long text at blank lines, generates the chunks in order and joins them into one MP3 (44.1 kHz, 192 kbps). Its last line reports the characters and credits used; pass that on to the user.

## Setup message

When the script exits with "my-voice is not set up on this machine", relay its message to the user word for word and stop. The API key is the user's to place, by hand, in `~/.config/my-voice/credentials.env`. Keys stay out of the chat: if the user pastes one, tell them to put it in the file and revoke the pasted one. Leave `credentials.env` unopened; `--check` is how you test it.

## Rules

- **One ElevenLabs CLI command at a time.** The script calls `npx @elevenlabs/cli`, and concurrent runs corrupt its install. Generate several files one after another.
- **Cost.** One character is one credit, half that with `--turbo`; about 1,150 characters make a minute of speech. Above 10,000 characters, tell the user the credit cost and wait for their go-ahead.
- **Write for the ear.** Plain spoken prose: numbers, symbols and abbreviations spelled the way they are said, with markdown, URLs and code left out. A blank line becomes a pause.
- **This is a real person's voice.** Generate exactly the text the user asked for, and leave the audio on disk for them; sending or publishing it is their call.
