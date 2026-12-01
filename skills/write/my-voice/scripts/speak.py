#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# ///
"""Speak text in the owner's cloned ElevenLabs voice.

Usage:
  speak.py script.txt -o narration.mp3
  echo "Short line." | speak.py -o line.mp3
  speak.py --check

Voices come from ~/.config/my-voice/config.toml, the API key from
~/.config/my-voice/credentials.env. Long text is split at paragraph breaks,
generated one chunk after another and joined into one MP3.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "my-voice"
CONFIG_FILE = CONFIG_DIR / "config.toml"
CREDENTIALS_FILE = CONFIG_DIR / "credentials.env"
KEY_NAME = "ELEVENLABS_API_KEY"
# Pinned: this process receives the API key, and the flags below are version-specific.
CLI = ["npx", "-y", "@elevenlabs/cli@1.15.0"]
MAX_CHARS = 2500
CONTEXT_CHARS = 300


def read_key():
    for line in CREDENTIALS_FILE.read_text().splitlines():
        name, _, value = line.partition("=")
        if name.strip() == KEY_NAME:
            return value.strip().strip("\"'")
    return ""


def setup_problems():
    problems = []
    if not CONFIG_FILE.exists():
        problems.append(f"{CONFIG_FILE} is missing. It is installed by the dotfiles voice role (roles/voice/install.sh).")
    if not CREDENTIALS_FILE.exists() or not read_key():
        problems.append(
            f"No ElevenLabs API key in {CREDENTIALS_FILE}.\n"
            "  The owner of this machine has to do this once, by hand:\n"
            "  1. Create a key at https://elevenlabs.io/app/settings/api-keys with access to Text to Speech and read access to Voices.\n"
            f"  2. Paste it after {KEY_NAME}= in that file, in an editor. Never paste it into a chat."
        )
    for tool in ("npx", "ffmpeg"):
        if not shutil.which(tool):
            problems.append(f"{tool} is not on the PATH.")
    return problems


def chunks(text):
    paragraphs = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    # A paragraph longer than one request allows is cut at sentence ends instead.
    pieces = [piece for p in paragraphs for piece in ([p] if len(p) <= MAX_CHARS else re.split(r"(?<=[.!?])\s+", p))]
    current = ""
    for piece in pieces:
        if current and len(current) + len(piece) > MAX_CHARS:
            yield current
            current = ""
        current = f"{current}\n\n{piece}".strip()
    if current:
        yield current


def elevenlabs(arguments, work):
    # cwd outside any project: the CLI loads a .env from the current folder
    subprocess.run(CLI + arguments, check=True, cwd=work, stdin=subprocess.DEVNULL,
                   env={**os.environ, KEY_NAME: read_key()})


def speak(parts, voice, model, output, work):
    files = []
    for index, part in enumerate(parts):
        target = Path(work) / f"{index:03d}.mp3"
        arguments = ["text-to-speech", "convert", "--voice-id", voice["voice_id"], "--model-id", model,
                     "--voice-settings.clone-strength", str(voice["clone_strength"]),
                     "--output-format", "mp3_44100_192", f"--text={part}", "--output", str(target), "-q"]
        if index > 0:
            arguments.append(f"--previous-text={parts[index - 1][-CONTEXT_CHARS:]}")
        if index < len(parts) - 1:
            arguments.append(f"--next-text={parts[index + 1][:CONTEXT_CHARS]}")
        elevenlabs(arguments, work)
        files.append(target)
    inputs = [argument for file in files for argument in ("-i", str(file))]
    streams = "".join(f"[{i}]" for i in range(len(files)))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", f"{streams}concat=n={len(files)}:v=0:a=1",
                    "-c:a", "libmp3lame", "-b:a", "192k", str(output)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("text", nargs="?", default="-", help="text file, or - for stdin (default)")
    parser.add_argument("-o", "--output", type=Path, help="MP3 file to write")
    parser.add_argument("--voice", help="voice name from config.toml (default: its `default`)")
    parser.add_argument("--turbo", action="store_true", help="the voice's turbo model: half the credits, slightly lower quality")
    parser.add_argument("--check", action="store_true", help="verify setup and key without spending credits")
    args = parser.parse_args()

    problems = setup_problems()
    if problems:
        sys.exit("my-voice is not set up on this machine:\n- " + "\n- ".join(problems))

    config = tomllib.loads(CONFIG_FILE.read_text())
    name = args.voice or config["default"]
    voice = config["voices"][name]

    with tempfile.TemporaryDirectory() as work:
        if args.check:
            elevenlabs(["voices", "get", "--voice-id", voice["voice_id"], "-q"], work)
            print(f"OK: voice '{name}' is reachable. Voices: {', '.join(config['voices'])}")
            return
        if not args.output:
            parser.error("-o/--output is required")
        text = sys.stdin.read() if args.text == "-" else Path(args.text).read_text()
        parts = list(chunks(text))
        if not parts:
            parser.error("no text to speak")
        output = args.output.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        speak(parts, voice, voice["turbo_model"] if args.turbo else voice["model"], output, work)

    characters = sum(len(part) for part in parts)
    credits = characters // 2 if args.turbo else characters
    print(f"{output}: voice '{name}', {len(parts)} chunk(s), {characters} characters, about {credits} credits")


if __name__ == "__main__":
    main()
