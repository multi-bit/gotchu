# Gotchu

**Open-source AI phone receptionist for businesses that keep their existing mobile number.**

Gotchu answers inbound calls on a real Jio or Airtel SIM. An iPhone handles cellular telephony. A Mac uses Apple Continuity and the macOS Phone app. Two BlackHole virtual audio devices carry the call to a Gemini Live speech-to-speech agent and back to the caller.

The same engine also holds a live WhatsApp Web voice call.

[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![macOS](https://img.shields.io/badge/macOS-14%2B-000000?logo=apple&logoColor=white)](https://support.apple.com/macos)
[![Gemini Live](https://img.shields.io/badge/voice-Gemini%20Live-4285F4?logo=google&logoColor=white)](https://ai.google.dev/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Status](https://img.shields.io/badge/status-working%20prototype-orange.svg)](docs/VALIDATION.md)
[![Tests](https://img.shields.io/badge/unit%20tests-54%20passing-brightgreen.svg)](#tests)

> Working prototype. Live calls were tested with informed, consenting participants. This is a desk receptionist for one call at a time.

The Gotchu Mac app is the desk shell around the same engine.

![Gotchu Mac app Setup screen](docs/gotchu-mac-app.png)

## Why this exists

Customers already have the business number. Gotchu puts the AI on that existing SIM line.

| Constraint | Gotchu choice |
|---|---|
| Phone number | Existing SIM and the regular mobile number |
| Cellular network | iPhone, native call, Apple Continuity |
| Mac audio | BlackHole 2ch capture, BlackHole 16ch playback |
| Voice model | Gemini Live, free-tier friendly first path |
| Second call path | WhatsApp Web in a visible browser |
| Knowledge | Only facts written in the business file |
| Recording | Off unless the caller consents |

## What it does

- Answers an inbound cellular call relayed to the Mac Phone app
- Holds a two-way spoken conversation with Gemini Live
- Qualifies a gym or studio enquiry from verified hours, classes, and plan prices
- Admits unknown facts instead of inventing an address, trial, or discount
- Asks for a join or callback, and stops if the caller says no
- Caches the greeting before answer so the first line plays immediately
- Optionally auto-answers, waits for hello on an outbound test call, and hangs up
- Records a mixed caller + AI WAV only after explicit consent
- Runs the same receptionist over WhatsApp Web
- Stores business facts, AI settings, and call history in the Gotchu Mac app

## Architecture

```text
Caller on the cellular network
            |
     Existing SIM in iPhone
            |
   Apple Continuity / Wi-Fi
            |
      macOS Phone app
       |            ^
       |            |
 Output: BlackHole 2ch     Input: BlackHole 16ch
       |            ^
       v            |
 Python capture      Python playback
       |            ^
       v            |
 mono PCM  ->  Gemini Live  ->  resampled AI audio
```

| Path | Phone app / WhatsApp | Python |
|---|---|---|
| Caller → AI | Output: BlackHole 2ch | Capture: BlackHole 2ch |
| AI → caller | Input: BlackHole 16ch | Playback: BlackHole 16ch |

Capture and playback stay on separate devices. Caller audio is never looped back to the caller. Missing BlackHole devices are rejected. The MacBook microphone and speakers are not used as a silent fallback.

Full diagrams and module map: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Status

Validated on an Apple Silicon MacBook running macOS 27, with a live iPhone SIM.

| Milestone | Result |
|---|---|
| BlackHole device isolation | Passed |
| Live cellular listen / speak / duplex | Passed, 21 Dec 2026 |
| First Gemini Live conversation | Passed, 21 Dec 2026 |
| Standby greeting | Cached in 3631 ms; playback started 0 ms after go |
| Auto-answer, hello-wait, hang-up | Passed on consenting test calls |
| Mixed both-voice recording | Passed after caller consent |
| WhatsApp Web outbound call | Other person heard the AI, 24 Dec 2026 |
| WhatsApp Web inbound call | Other person heard the AI, 26 Dec 2026 |
| Gotchu Mac app | Desk shell around the same engine |

Call-by-call evidence, including the first failed audio routes: [docs/VALIDATION.md](docs/VALIDATION.md).

A moving meter or a local BlackHole loopback is not proof that the remote caller heard the Mac. Live acceptance needs a second person on the other end.

## Requirements

- Apple Silicon or Intel Mac, macOS 14 or later, with the Phone app
- iPhone signed into the same Apple Account, nearby, on the same Wi-Fi
- **Calls on Other Devices** enabled for this Mac
- [BlackHole 2ch](https://existential.audio/blackhole/) and BlackHole 16ch
- Python 3.11 or later
- Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey)
- Chrome, for WhatsApp Web calls

Tested stack: macOS 27.0.1, Python 3.14.6, `sounddevice` 0.5.6, BlackHole 2ch and 16ch at 48 kHz.

## Quick start

```bash
git clone https://github.com/multi-bit/gotchu.git
cd gotchu
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env
```

Install virtual audio devices, then reboot:

```bash
brew install --cask blackhole-2ch blackhole-16ch
brew install portaudio
```

On the iPhone: **Settings → Apps → Phone → Calls on Other Devices** → enable this Mac.

In **System Settings → Sound**:

- Output: **BlackHole 2ch**
- Input: **BlackHole 16ch**

Put a Gemini key in `.env`. Never commit `.env`.

```bash
python audio_bridge.py devices
python voice_session.py --check
python voice_session.py --standby --caller-informed
```

Wait for `Greeting ready`. Answer the call on the Mac Phone app, then press Enter.

Detailed hardware setup: [docs/SETUP.md](docs/SETUP.md).

## Gotchu Mac app

Gotchu is the desk app around the call engine. It does not place a call by itself.

```bash
scripts/build_mac_app.sh
open "dist/Gotchu.app"
```

The app keeps business facts, AI settings, and call history in `~/Library/Application Support/Gotchu/`. The API key stays in that folder and is never printed. Turn the receptionist on only after Setup confirms that callers will be told this is an AI test. On the Phone path, the Mac app answers and hangs up through Accessibility. WhatsApp stays in the visible browser on the WhatsApp screen. Accept an incoming WhatsApp call there. Stop restores the Mac speakers and microphone that were in use before the call.

## Common commands

Audio probe, no cloud, no API key:

```bash
python audio_bridge.py devices
python audio_bridge.py self-check
python audio_bridge.py listen --seconds 20
python audio_bridge.py speak --monitor
python audio_bridge.py duplex --seconds 45 --delay 5
```

Live receptionist:

```bash
python voice_session.py --check
python voice_session.py --standby --caller-informed
python voice_session.py --standby --caller-informed --auto-answer --auto-hangup
```

WhatsApp Web:

```bash
python voice_session.py --check --whatsapp-web
python voice_session.py --standby --caller-informed --whatsapp-web
```

`--standby` and `--start-session` refuse to start unless `--caller-informed` is set. Recording needs both `--record-wav` and `--caller-consent`.

## Business knowledge

The sample business is NextGen Fitness Studio, Pune. Hours, monthly and yearly plans, and the listed classes are configured. Address, trials, and any other plan stay unknown until they are written in [`config/business.md`](config/business.md).

The agent may use only that file. If a detail is marked unknown, it says so.

## Tests

Unit tests never place a phone call.

```bash
source .venv/bin/activate
python -m unittest discover -s tests -v
```

Current suite: 54 tests covering device rejection, metering, PCM conversion, Gemini message framing, greeting cache, consent gates, call-button classification, WhatsApp call-state text, audio restore selection, and the local store.

Hardware acceptance is separate. See [docs/VALIDATION.md](docs/VALIDATION.md).

## Safety and limits

- One call at a time
- Manual answer and hang-up remain the fallback
- CLI auto-answer and hang-up are test-only, need Accessibility permission, and stay behind explicit flags
- The Mac app turns Phone auto-answer and hang-up on while the receptionist is on
- Bulk dialling, cold-call lists, and unattended outreach are out of scope
- Recording and persistent transcripts stay off by default
- WhatsApp answer and hang-up stay manual in the browser
- Carrier terms, TRAI rules, and consent law still apply before any commercial use
- Gemini free-tier audio may be reviewed by Google; tell the caller before a cloud test

Read [docs/SAFETY.md](docs/SAFETY.md) before a live call.

## Repository layout

```text
gotchu/
├── README.md
├── LICENSE
├── audio_bridge.py          # Phase 1 two-way audio probe
├── voice_session.py         # Live Gemini session for Phone and WhatsApp
├── desktop_bridge.py        # Mac app bridge to the local database
├── app/                     # Audio, Gemini, call control, recording, store
├── config/                  # Agent profile and verified business facts
├── macos/                   # Gotchu SwiftUI app
├── tests/                   # Unit tests; no live calls
├── docs/                    # Setup, architecture, validation, safety
└── recordings/              # Empty until a consented WAV is saved
```

The original implementation brief is [AI-TELECALLER-PROJECT.md](AI-TELECALLER-PROJECT.md).

## Documentation

| Doc | Contents |
|---|---|
| [Setup](docs/SETUP.md) | Continuity, BlackHole, Python, first call |
| [Architecture](docs/ARCHITECTURE.md) | Audio path, modules, Mac app |
| [Validation](docs/VALIDATION.md) | Local checks and live-call evidence |
| [Safety](docs/SAFETY.md) | Consent, recording, call control |
| [FAQ](docs/FAQ.md) | Number, SIM, WhatsApp, Twilio, languages |
| [Contributing](CONTRIBUTING.md) | How to change and test the project |
| [Security](SECURITY.md) | Keys, recordings, disclosure |
| [Changelog](CHANGELOG.md) | Prototype milestones |

## FAQ

**Can callers keep dialling the current business number?**  
Yes. The iPhone keeps the existing SIM. The Mac answers through Continuity.

**Does this need a virtual number or Twilio?**  
This prototype uses the phone’s own SIM and number. Cloud telephony is outside the current design.

**Does it work with WhatsApp?**  
Yes, as a second path. The call is answered in WhatsApp Web. The same BlackHole pair carries the audio.

**Which languages are targeted?**  
English first. Hindi, Hinglish, and Marathi are product goals and still need live testing.

More answers: [docs/FAQ.md](docs/FAQ.md).

## Contributing

Issues and pull requests are welcome. Keep tests free of live calls. Do not commit API keys, recordings, or caller data.

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Credits

- [BlackHole](https://existential.audio/blackhole/) by Existential Audio, virtual audio devices
- [Gemini Live](https://ai.google.dev/) , speech-to-speech voice
- [Barlow](https://github.com/jpt/barlow), Mac app typeface, SIL Open Font License

## License

[MIT](LICENSE). Barlow fonts in `macos/Fonts/` are under the [SIL Open Font License](macos/Fonts/OFL.txt).
