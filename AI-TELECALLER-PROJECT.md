# AI Telecaller — Native SIM, iPhone + macOS

Public project page: [README.md](README.md). This file is the original implementation brief.

> Historical brief. The current prototype is Gotchu. Live cellular audio, Gemini Live, WhatsApp Web, and the Mac app were validated after this brief was written. Use [README.md](README.md) and [docs/VALIDATION.md](docs/VALIDATION.md) for current status. Do not treat the status table below as the present state of the repo.

## 1. Project goal

Build an AI voice receptionist / telecaller for Indian businesses that uses an existing physical Jio or Airtel SIM and the customer's regular mobile number.

Start with inbound, consent-based test calls on my own iPhone and Mac. The AI should eventually hold natural, two-way phone conversations, understand English, Hindi, Hinglish and Marathi, answer FAQs, qualify enquiries, collect callback details, and produce call summaries.

Longer term, the same conversation engine should support a Raspberry Pi + Android hardware prototype. Keep the voice engine independent of the phone/audio integration.

### Non-negotiable constraints

- No virtual telephone number, cloud telephony provider, number porting or call forwarding for this prototype.
- The remote caller dials the existing mobile number; the iPhone handles actual cellular telephony.
- Use native macOS Phone/Continuity call relay, not an ordinary FaceTime internet call.
- No rooting, private iOS APIs, patched OS, or disabling macOS security protections.
- Start with manual answer/hang-up. Automatic answering is a later experiment, not a prerequisite.
- Start with one simultaneous call; no bulk dialling or cold-call automation.
- Test only with informed, consenting participants. Disclose the AI and cloud audio processing before enabling the AI session. Recording and persistent transcripts must be opt-in and disabled by default.
- Never assume a regular mobile SIM is authorized for mass commercial outreach. Verify applicable TRAI rules, consent, carrier terms and permitted numbering arrangements before any outbound commercial deployment.

## 2. Existing environment and status

| Item | Status |
|---|---|
| Computer | Apple Silicon MacBook, M4 Pro |
| macOS | Golden Gate 27.0.1 (user-reported) |
| Phone | iPhone with existing Indian SIM |
| OS-level relay | Apple Continuity / macOS Phone app |
| Virtual devices | BlackHole 2ch and BlackHole 16ch |
| Language | Python 3 |
| Audio I/O | sounddevice (PortAudio) + NumPy |
| Development tool | Cursor |
| Current stage at brief time | Mac setup completed; two-way audio probe prepared; physical-call test not confirmed |
| AI integration at brief time | Not implemented or tested yet |
| Current stage now | See README.md and docs/VALIDATION.md. Live cellular and WhatsApp calls were later confirmed. |

The existing Python file is `audio_bridge.py`. It has CLI modes `devices`, `listen`, `speak` and `duplex`. Its syntax and simulated stream logic have been tested, but the macOS speech conversion and actual cellular-call audio path require testing on this Mac. Keep the script as a diagnostic utility.

If the file is missing from the workspace, ask me to add it, or implement an equivalent local-only probe from the requirements below. Do not claim a real hardware test has passed until I confirm both directions.

## 3. System architecture

```text
Caller on regular cellular network
              |
      Existing Jio/Airtel SIM
              |
            iPhone
              |
     Apple Continuity / Wi-Fi
              |
        macOS Phone app
          |          ^
          |          |
   Output: BH 2ch    Input: BH 16ch
          |          ^
          v          |
    Python capture   Python playback
          |          ^
          v          |
  mono PCM -> resample -> AI engine
               (streaming)
```

Two separate local virtual devices are critical:

| Audio path | macOS Phone app | Python |
|---|---|---|
| Caller -> AI | Output: BlackHole 2ch | Input: BlackHole 2ch |
| AI -> caller | Input: BlackHole 16ch | Output: BlackHole 16ch |

Select those macOS defaults in System Settings > Sound before connecting the test call, unless the Phone app exposes its own device selectors. Verify the real route; macOS may ignore virtual default devices for relayed cellular audio. If so, diagnose it rather than silently substituting laptop microphone/speakers or claiming success.

The remote caller's voice should never be automatically copied directly back to the caller. Keep capture and playback isolated, prevent feedback, and do not capture notification sounds or other apps as conversation input.

## 4. Local setup

Mac and iPhone must be signed into the same Apple Account, nearby, and connected to the same Wi-Fi network.

On iPhone: Settings > Apps > Phone > Calls on Other Devices > enable the Mac. Enable required Wi-Fi/FaceTime settings and verify that an ordinary SIM call can be manually answered on Mac.

Homebrew setup, if not already completed:

```bash
brew install --cask blackhole-2ch blackhole-16ch
brew install portaudio
# Save work and reboot following BlackHole installation.
mkdir -p ~/ai-telecaller
cd ~/ai-telecaller
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install sounddevice numpy websockets python-dotenv
python -m sounddevice
```

Check Audio MIDI Setup and confirm both BlackHole devices appear. In System Settings > Sound select output BlackHole 2ch and input BlackHole 16ch. Grant microphone permission to Terminal/Python only if necessary.

Keep normal audio settings available to restore after testing. The Mac speakers may be silent when BlackHole is selected; this is expected.

## 5. Phase 1: prove the two-way audio path (current priority)

Use `audio_bridge.py` in the project directory:

```bash
python audio_bridge.py devices
python audio_bridge.py listen --seconds 20
python audio_bridge.py speak
python audio_bridge.py duplex
```

Test with a consenting second person on an ordinary cellular call. Answer from the Mac. Ask them to speak in the initial listening period. In duplex mode, play a locally generated test response after about five seconds while continuing to monitor caller audio.

The probe must:
- Enumerate audio devices, channels, and actual sampling rates.
- Explicitly select the separate BlackHole devices; reject missing/ambiguous devices, rather than falling back.
- Display input RMS/peak levels in dBFS and I/O overflow/underflow counters.
- Generate a local test phrase using macOS speech synthesis and play it into BlackHole 16ch.
- Support simultaneous input capture and output playback.
- Default to no recording, no API key, no network transmission. Optional WAV capture only after explicit caller consent.
- Stop cleanly on Ctrl+C; restore original sound devices manually if needed.

**Acceptance criteria:**
1. Python detects both BlackHole devices.
2. Caller speech produces a correlated meter change; silence lowers the level.
3. The remote caller hears the Python-generated phrase clearly.
4. The remote caller can speak while the generated phrase is playing and input capture continues.
5. The caller's reply is captured, without the injected phrase being mistaken for caller audio.
6. No obvious echoes, clipping or repeated feedback. Distinguish output queued from sound actually heard.
7. Stop the application and manually hang up; the laptop can return to normal audio.

If any check fails, print device names, channels/rates, default routes, levels, and a clear next diagnostic. Do not proceed to live AI until I approve this milestone. Possible failure points: wrong input/output selection, microphone privacy permissions, virtual-device support in the Phone app, mismatched sample rates, wrong channel map, OS noise processing, or system-wide sounds contaminating the input. A moving meter alone does not prove correct caller audio.

## 6. Phase 2: live AI voice conversations

After Phase 1 passes, integrate a supported OpenAI realtime speech-to-speech model using an authenticated Python WebSocket client. Use current official documentation; do not combine event names/configuration from incompatible Realtime/GPT-Live versions or beta examples. Choose one supported API/model, verify model availability in my API account, and document the chosen version and audio format.

Official starting references:
- https://developers.openai.com/api/docs/guides/realtime-conversations
- https://developers.openai.com/api/reference/resources/realtime/client-events
- https://developers.openai.com/api/docs/guides/voice-websockets

For the Realtime API configured for PCM, verify the documented format (24 kHz mono PCM); never assume the device runs at the API sample rate. Implement input/output resampling and correct signed 16-bit little-endian PCM conversion where the chosen API requires it. Preserve resampler continuity across chunks and avoid clipping. Convert returned audio to the output device's actual rate, duplicating mono into the required channels.

### Streaming design

- Python capture callback: read small audio frames, enqueue non-blockingly to bounded thread-safe buffers. No network calls or slow work in audio callbacks.
- Async sender: resample, encode according to API protocol, continuously send to the AI.
- Async receiver: decode streaming model audio, enqueue for playback, handle speech events, errors, response lifecycle and optional transcripts.
- Audio playback callback: dequeue frames, play immediately; fill with silence on underflow. Track audio actually played, not just received.
- Implement VAD/turn detection, natural conversational pauses, interruption/barge-in, and removal of stale queued audio when a caller interrupts.
- For APIs requiring explicit conversation truncation, track item ID/content index and actual played milliseconds; cancel or truncate as documented. Do not duplicate cancellation or response creation if server already manages it.
- Handle invalid credentials, timeouts, dropped connections, buffer overflow, device unplug, end-of-test and Ctrl+C. Stop streaming and playback on exit, clear buffers, close device streams and socket, and fail silent.
- Use bounded queues and backpressure; never allow minutes of stale audio to accumulate.
- Add structured diagnostics for latency (speech end to first output frame), queue lengths, dropped chunks, sample rates, disconnects, and response events. No secrets or raw audio in logs by default.
- No audio capture or cloud streaming before I explicitly start a test session and the caller has been informed. One API session per call; stop promptly when the call ends. Manual start/stop may be necessary until native call-state detection is verified.

Example environment variables (`.env.example`; never commit actual API keys):

```dotenv
OPENAI_API_KEY=
OPENAI_REALTIME_MODEL=
AUDIO_INPUT_DEVICE=BlackHole 2ch
AUDIO_OUTPUT_DEVICE=BlackHole 16ch
AI_LANGUAGE=auto
RECORD_CALL_AUDIO=false
SAVE_TRANSCRIPTS=false
MAX_CALL_SECONDS=300
```

Use an environment-configurable, currently available model and voice. Never print keys. Add a call duration/cost safeguard; estimate costs using current official pricing only if needed.

## 7. AI agent behaviour

Initial persona: an inbound AI receptionist for a configurable business.

Example greeting:
"Hi, I'm the AI assistant for [business name]. How can I help you today?"

Requirements:
- Speak naturally in English, Hindi, Hinglish or Marathi based on caller preference; language quality must be tested rather than assumed.
- Keep spoken responses concise and human-friendly; avoid long monologues.
- Ask one question at a time. Allow interruptions and short pauses.
- Use only verified business information supplied in a knowledge file.
- Admit unknowns; do not invent price, availability, bookings, policy or account details.
- Never request OTPs, passwords, full card credentials or unnecessary sensitive information.
- Obtain consent before retaining personal data or recording.
- If caller wants a person, capture a callback request with consent; don't promise a live transfer before that feature is implemented.
- Confirm any proposed booking or action before committing it; do not claim a booking, message or CRM update unless the backend confirmed success.
- End politely. Actual hang-up remains manual in the MVP.

Example application: NextGen Fitness Studio, Pune — inbound membership enquiries, facilities, hours, plan details, trials and callback requests. All actual business facts must be configured by me; don't hardcode unverified offers. The architecture should also work for Pokkee, Fit9 and Vatsaly later.

## 8. Suggested project structure

```text
ai-telecaller/
├── AI-TELECALLER-PROJECT.md
├── README.md
├── audio_bridge.py             # existing local hardware probe
├── requirements.txt
├── .env.example
├── .gitignore
├── config/
│   ├── agent.yaml
│   └── business.md
├── app/
│   ├── __init__.py
│   ├── main.py                 # manual CLI session orchestration
│   ├── settings.py
│   ├── audio/
│   │   ├── devices.py
│   │   ├── capture.py
│   │   ├── playback.py
│   │   └── formats.py
│   ├── ai/
│   │   ├── provider.py         # interface
│   │   └── openai_realtime.py  # concrete provider
│   ├── call/
│   │   ├── controller.py       # abstract call control
│   │   └── manual.py           # initial start/stop adapter
│   └── observability.py
└── tests/
    ├── test_formats.py
    ├── test_queues.py
    ├── test_playback.py
    └── test_session.py
```

This is a proposed structure, not a claim that these files exist. Avoid unnecessary abstractions or web frameworks for the first working call. Keep the MVP runnable from Terminal. Add dependencies only when needed; document tested Python versions and pin tested versions for reproducibility.

## 9. Phase 3: call control (only after live AI works)

Investigate supported macOS mechanisms for incoming call notification, call state, answering and hang-up. There is no verified public complete call-control API for this setup in the project yet.

- Preserve manual controls as a fallback.
- Treat any Accessibility-based UI control as optional and experimental; obtain user permission, target only the Phone app, and verify call state before and after each action.
- Do not bypass privacy/security controls or automate indiscriminate answering/dialling.
- For an inbound business prototype, answer only configured eligible/test calls with a clear enable/disable control and safe timeout.
- If native UI automation is unreliable, remain manual rather than misrepresenting capability.

## 10. Phase 4: product features

After a stable single-call prototype:
- Local admin dashboard for agent status, test/start/stop, input/output meters and health.
- Agent profiles and business knowledge configuration.
- With consent: transcript, outcome (enquiry / callback / qualified / resolved), optional summary, and approved CRM integrations.
- Real human escalation only once a verified handoff workflow is built.
- SQLite initially, local-only data, with opt-in retention policy, deletion and access controls.
- Explicit user confirmation for consequential external actions.
- Extend to multiple business configurations, not concurrent calls on one SIM.

## 11. Phase 5: Raspberry Pi migration

Investigate Android + Raspberry Pi via a Bluetooth hands-free profile using BlueZ/PipeWire, or another carrier-approved method. Validate audio direction, call detection and call control with the exact phone/OS and Pi configuration before committing to that architecture. Do not assume a Bluetooth audio setup supports reliable telephony control.

Reuse the provider, prompts, conversation state, audio-format conversion and observability modules. Replace only the platform audio/call adapter. This is a later hardware experiment, not needed for current Mac testing.

## 12. Testing and definition of done

| Milestone | Required evidence |
|---|---|
| M1: local audio | Devices detected, independent listen/speak pass, live duplex confirmation |
| M2: AI conversation | One consenting inbound caller completes five genuine conversational turns; AI hears and responds correctly |
| M3: robust voice | Interruption, language switching, normal silence and network failure terminate or recover safely |
| M4: call control | Verified test-only auto answer/hang-up or explicitly documented manual fallback |
| M5: business agent | Answers only verified FAQs, handles unknowns and records approved callback requests |
| M6: migration | Equivalent real call test on the Pi platform |

Unit tests should mock the API and audio device interfaces; never trigger a real phone call in automated tests. Test resampling/PCM conversion, clipping, playback queue order, interruption cleanup, device mismatch, disconnect, opt-in storage, and graceful shutdown. Actual hardware tests must be reported separately from simulated tests.

## 13. Instructions for Cursor

1. Inspect the workspace, existing files, installed Python environment and local available audio devices without overwriting my previous work.
2. Begin at Phase 1. Review or create the local probe, provide exact run commands, and help me verify physical two-way audio. Ask me to confirm the result, because you cannot infer what the remote caller heard.
3. Fix issues incrementally, with a clear diagnostic reason for each change.
4. Only after the hardware test passes, implement the smallest working live AI conversation in Phase 2.
5. Use the currently supported API protocol, not deprecated examples. Keep credentials in environment variables.
6. Add tests for each module. Run available tests and distinguish runtime/hardware tests from mock checks.
7. Document commands, architecture, troubleshooting, limitations, and actual validation status in README.
8. Stop and ask before moving into automatic calling, external CRM actions, retention of call data, or buying hardware.
9. Do not call random phone numbers or launch unattended outbound calls.
10. Prioritize one stable, natural inbound conversation over a dashboard or unnecessary features.

**Start now:** check the existing audio probe and guide me through its two-way test on the Mac.
