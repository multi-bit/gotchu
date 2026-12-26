# Contributing to Gotchu

Thanks for helping. This project talks on real phone lines, so changes need to stay conservative.

## Ground rules

- Automated tests must never place, answer, or hang up a real call.
- Do not commit `.env`, API keys, recordings, transcripts, or caller numbers.
- Keep capture and playback on separate BlackHole devices.
- Do not add a silent fallback to the MacBook microphone or speakers.
- Recording stays off unless the caller consents.
- Bulk dialling and unattended outreach stay out of scope.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

Hardware tests need a Mac, BlackHole, an iPhone, and a consenting second person. Report those separately from unit tests.

## Pull requests

1. Keep the change focused.
2. Add or update unit tests for logic that can run without a phone call.
3. Update README or `docs/` if setup, commands, or limits change.
4. Say what you tested locally, and what still needs a live call.

## Code style

- Python 3.11+
- Keep CLI entry points at the repo root: `audio_bridge.py`, `voice_session.py`
- Prefer small modules in `app/`
- Never print API keys

## Reporting bugs

Use the GitHub bug report template. Include macOS version, Python version, BlackHole device names, and the command you ran. Redact phone numbers and keys.
