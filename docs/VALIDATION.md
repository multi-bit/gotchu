# Validation

This log records what was actually tested. A local loopback pass is not Phase 1 acceptance. Live acceptance needs a consenting second person on the other end of the call.

Hardware: Apple Silicon MacBook, macOS 27.0.1, iPhone with an existing Indian SIM, BlackHole 2ch and 16ch, Python 3.14.6.

## Automated / local checks (21 Dec 2026)

These checks did **not** place a phone call.

- Unit tests at the time: `python -m unittest tests.test_audio_bridge` — 14 tests passed. Covers device rejection, metering, routing warnings, and consent-gated recording.
- `python audio_bridge.py devices` — passed. Capture `BlackHole 2ch`, 2 ch, 48 kHz. Playback `BlackHole 16ch`, 16 ch, 48 kHz.
- Idle `listen --seconds 2` — BlackHole 2ch opened, meters stayed at digital silence, 0 overflows.
- `speak` — macOS `say` wrote a 48 kHz mono phrase and PortAudio played every queued frame to BlackHole 16ch with 0 underflows.
- `self-check` — passed:
  - Isolation: playback into BlackHole 16ch did not appear on BlackHole 2ch (`-240.0 dBFS`, 102 capture callbacks).
  - BlackHole 2ch loopback peak `-14.0 dBFS`.
  - BlackHole 16ch loopback peak `-14.0 dBFS`.
- Local `duplex --seconds 8 --delay 2` with no call — phrase played fully to BlackHole 16ch while BlackHole 2ch capture stayed silent.
- Local duplex overlap check — a 440 Hz tone written into BlackHole 2ch stayed at about `-14.0 dBFS` on the capture meter while duplex played a phrase to BlackHole 16ch.

macOS note: independent input and output streams on the **same** BlackHole device fail with Core Audio error `-10863`. Same-device loopback therefore uses one duplex stream. The live call path uses different devices for capture and playback.

Current suite: `python -m unittest discover -s tests -v` — 49 tests. These tests never place a phone call.

## Hardware / call checks

### First live call, 21 Dec 2026, about 12:20–12:23 IST

Phase 1 was **not** passed.

- The Mac Phone app answered a relayed cellular call.
- `avconferenced` selected output `BlackHole 2ch` and input `BlackHole 16ch`.
- `listen`: Python captured BlackHole 2ch with peak `-22.0 dBFS`. The remote person did not speak, only “normal sound”. Caller speech was not confirmed.
- `speak --monitor`: Python wrote the full phrase to BlackHole 16ch. Phone mic peak was about `-11 dBFS`, but uplink peak was only about `-45 dBFS`. The remote caller did not hear the phrase.
- Follow-up 880 Hz tone: Phone mic peak about `-22 dBFS`, uplink peak about `-112 dBFS`. The remote caller heard nothing.
- Call ended about 12:24:42 IST.

### Second call, about 12:27 IST

- First beep/phrase was heard by the remote caller. Phone uplink peak was about `-2 dBFS`.
- Immediate replay on the same call was not heard. Phone mic still received the audio (`-11 dBFS`), but uplink fell to about `-84 dBFS`.
- A later retry using only BlackHole channels 1-2 and a lower playback level restored uplink peak to about `-2 dBFS`. The remote caller heard that retry and said yes.

Working hypothesis: 16 identical uplink channels plus a hot playback level can make Phone voice processing gate the call uplink after the first successful burst. Speak was confirmed on the safer path.

### Third call, about 12:31–12:37 IST

- `listen --seconds 20`: two speech bursts, capture peak `-12.9 dBFS`. The remote person spoke a clear sentence. Caller → Mac confirmed.
- First `duplex` at 12:33: phrase played fully, Phone uplink peak about `-1.2 dBFS`. The remote caller heard the sentence, spoke after it, heard no echo, and could talk during it.
- Second `duplex` at 12:35: phrase played fully, 0 underruns. Phone uplink peak about `-0.5 dBFS`. The remote caller heard the sentence, kept talking during it, and did not hear their own voice back.
- Call ended 12:37:13 IST.

### Fourth call, about 12:45–12:47 IST

- Phone selected output `BlackHole 2ch` and input `BlackHole 16ch`.
- `duplex --seconds 40 --delay 8` played a counting prompt.
- Capture continued during the 3.0s phrase. Phrase played fully: 142560/142560 frames, 0 underruns.
- Overall capture peak `-15.1 dBFS`, 0 overflows, no clipping.
- Remote caller heard the sentence, kept counting while it played, and did not hear their own voice back.
- Call ended 12:47:57 IST.

Phase 1 acceptance: both BlackHole devices detected; caller speech moved the meter; remote caller heard the phrase; overlapping speech was captured during playback; the phrase was not mistaken for caller audio; no echo or clipping reported; after hang-up the laptop returned to normal audio.

### First live AI call, 21 Dec 2026, about 12:53–12:57 IST

- Caller was told this was an AI cloud test. Call answered on the Mac Phone app.
- Session used Gemini Live `gemini-live-1`. Recording and transcripts stayed off.
- Session ran the full 180s limit: 17902 capture chunks sent, 152 AI audio chunks received, 0 capture drops, 0 playback drops, 0 interruptions.
- Remote caller heard the AI greeting; replies were correct; no echo.
- Remaining issue at the time: AI started about 5–10 seconds after the call connected.

### Later AI calls, 21 Dec 2026

- Standby greeting local check, about 13:19 IST: Gemini setup succeeded and the greeting was cached in 3683 ms before any live playback.
- Second live AI call, about 13:07–13:11 IST: conversation had no reported delay. The earlier gap was startup.
- Faster-greeting live call, about 13:25 IST: standby cached the greeting in 3631 ms. After answer, playback started immediately, 0 ms after go. Operator confirmed the greeting felt fast.

### Call control and recording, 21 Dec 2026

- Auto-answer live calls, about 18:53–18:58 IST: Phone `Answer` / `Decline` buttons were seen, the call was answered, and the cached greeting played 0 ms after go. A later call saved `recordings/test-call.wav` (54.5s) and auto hang-up was sent.
- Outbound Mac call test, about 19:01–19:03 IST: one requested call was placed from the Mac through the iPhone.
- Outbound hello-wait retry, about 19:07–19:08 IST: after the connected timer appeared, the session waited for speech, then played the cached greeting. Operator said the hello-wait start felt right.
- Mixed recording retries, about 19:16–19:20 IST: WAV files contained both caller and AI audio. Operator confirmed both voices were present.

The 21 Dec 2026 test WAV files were later removed during cleanup. `recordings/` stays in place for a later consented recording.

### WhatsApp Web

- 24 Dec 2026: outbound WhatsApp call. The other person heard the AI.
- 26 Dec 2026: incoming WhatsApp call. The other person heard the AI. Accepting the incoming call stayed manual in the browser.

## What this log does not claim

- Multi-call concurrency
- Unattended commercial deployment
- Hindi, Hinglish, or Marathi live quality
- OpenAI Realtime live calls
- Raspberry Pi migration
