# Architecture

Gotchu keeps the conversation engine separate from the phone path. The current phone paths are macOS Phone / Continuity and WhatsApp Web.

## Cellular path

```text
Caller
  -> cellular network
  -> iPhone with the existing SIM
  -> Apple Continuity
  -> macOS Phone app
  -> BlackHole 2ch
  -> Python capture
  -> 16 kHz PCM
  -> Gemini Live
  -> 24 kHz PCM
  -> resample to 48 kHz
  -> BlackHole 16ch
  -> macOS Phone app
  -> iPhone
  -> Caller
```

Two virtual devices keep the directions isolated:

| Direction | System role | Device |
|---|---|---|
| Caller to AI | Mac / Phone output | BlackHole 2ch |
| AI to caller | Mac / Phone input | BlackHole 16ch |

Python opens those devices by name. If a device is missing or ambiguous, the session stops.

## WhatsApp Web path

WhatsApp Web uses the same BlackHole pair. Chrome microphone must be BlackHole 16ch. The call is answered and ended in the browser. Phone auto-answer does not apply.

## Voice session

`voice_session.py` owns the live loop:

1. Optional standby: connect Gemini and cache the greeting before answer
2. Capture caller audio from BlackHole 2ch
3. Resample and stream PCM to Gemini Live
4. Play returned audio to BlackHole 16ch
5. Clear queued playback on barge-in
6. Stop when the call ends, the time limit hits, or the operator interrupts

`audio_bridge.py` is the local probe. It has no API key and no network path.

## Modules

| Path | Role |
|---|---|
| `audio_bridge.py` | Device enumeration, meters, listen / speak / duplex |
| `voice_session.py` | Live AI session CLI |
| `app/formats.py` | PCM conversion and resampling |
| `app/gemini_live.py` | Gemini Live WebSocket protocol |
| `app/playback.py` | Greeting cache and playback queue |
| `app/call_control.py` | Phone Accessibility watch, answer, hang-up |
| `app/whatsapp_web.py` | WhatsApp routing instructions |
| `app/whatsapp_call.py` | WhatsApp call-state watcher |
| `app/recording.py` | Consent-gated mixed WAV |
| `app/knowledge.py` | Agent profile and business facts |
| `app/store.py` | Local SQLite for the Mac app |
| `desktop_bridge.py` | Mac app commands |
| `macos/GotchuApp.swift` | Desk UI |

## Knowledge and persona

`config/agent.yaml` names the business and greeting. `config/business.md` is the only fact source. The system prompt does not hardcode plan prices. Unknown fields stay unknown.

## Mac app data

Gotchu stores local state in `~/Library/Application Support/Gotchu/`:

- business profile
- AI provider settings
- API key file
- call history

The public repo does not include that folder.

## Later path

The project brief keeps a later Raspberry Pi + Android Bluetooth hands-free experiment. That adapter is not in this prototype. The voice engine is meant to stay reusable when the phone path changes.
