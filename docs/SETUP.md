# Setup

Gotchu needs a Mac, an iPhone with the business SIM, Apple Continuity, and two BlackHole devices.

## 1. Continuity

Mac and iPhone must use the same Apple Account, stay nearby, and share Wi-Fi.

On the iPhone:

**Settings → Apps → Phone → Calls on Other Devices** → enable this Mac.

Place an ordinary SIM call to the iPhone and confirm the Mac Phone app can answer it. Use a cellular call, not a FaceTime internet call.

## 2. Virtual audio devices

```bash
brew install --cask blackhole-2ch blackhole-16ch
brew install portaudio
```

Save work and reboot after installing BlackHole.

Confirm both devices in **Audio MIDI Setup**:

- BlackHole 2ch: 2 in / 2 out, 48 kHz
- BlackHole 16ch: 16 in / 16 out, 48 kHz

## 3. Python

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env
```

Create a Gemini key at [Google AI Studio](https://aistudio.google.com/apikey) and set `GEMINI_API_KEY` in `.env`.

## 4. Sound routing

In **System Settings → Sound**:

- Output: **BlackHole 2ch**
- Input: **BlackHole 16ch**

Mac speakers going silent is expected. Restore the MacBook speakers and microphone after testing.

Grant microphone permission to Terminal, Python, or Gotchu if macOS asks.

## 5. Local audio proof

```bash
python audio_bridge.py devices
python audio_bridge.py self-check
```

`self-check` is a virtual-cable test. It does not replace a cellular call.

Live Phase 1 check, with a consenting second person:

1. Tell them this is an audio-path test.
2. They call the iPhone number.
3. Answer on the Mac Phone app.
4. Run `listen`, `speak --monitor`, then `duplex`.
5. Ask what they heard. A local meter is not enough.

## 6. First AI call

Tell the caller this is an AI cloud test.

```bash
python voice_session.py --check
python voice_session.py --standby --caller-informed
```

Wait for `Greeting ready`. Answer on the Mac, then press Enter.

## 7. WhatsApp Web

Set Mac output to BlackHole 2ch and Mac input to BlackHole 16ch. In Chrome, set the microphone to BlackHole 16ch. Open [WhatsApp Web](https://web.whatsapp.com), allow the microphone, and place or answer the call in the browser.

```bash
python voice_session.py --check --whatsapp-web
python voice_session.py --standby --caller-informed --whatsapp-web
```

The linked phone must stay online. Answer and hang-up stay manual.

## 8. Mac app

```bash
scripts/build_mac_app.sh
open "dist/Gotchu.app"
```

Complete Setup in the app before turning the receptionist on.

## Restore audio

**System Settings → Sound**

- Output: the speakers you were using before the call
- Input: the microphone you were using before the call
