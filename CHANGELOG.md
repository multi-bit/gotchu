# Changelog

All notable prototype milestones are listed here. Dates are from live validation on the development Mac.

## 0.1.1 — 27 Dec 2026

Public-repo cleanup. No new call path.

### Changed

- Removed the 11.8 MB design HTML export so the repo is no longer mostly HTML
- Receptionist instructions quote prices only from the business knowledge file
- Stop restores the Mac devices saved before the call, with a built-in speaker and microphone fallback
- Accessibility messages name Terminal, Python, or Gotchu instead of a development tool
- README and safety notes say the Mac app answers Phone calls while the receptionist is on
- Original brief is marked historical

### Tests

- 54 unit tests. They still never place a phone call.

## 0.1.0 — 26 Dec 2026

Working desk prototype named Gotchu.

### Added

- Native SIM call path: iPhone → Apple Continuity → macOS Phone app
- Isolated BlackHole 2ch / 16ch duplex audio
- Gemini Live speech-to-speech receptionist
- Standby greeting cache before answer
- Test-only auto-answer, outbound hello-wait, and hang-up
- Consent-gated mixed caller + AI recording
- WhatsApp Web inbound and outbound voice path
- Verified business knowledge file and inbound sales persona
- Gotchu SwiftUI Mac app for setup, business facts, AI settings, and call history
- 49 unit tests that never place a phone call (54 after the 27 Dec cleanup)

### Validated

- Phase 1 two-way cellular audio, 21 Dec 2026
- First live Gemini conversation, 21 Dec 2026
- WhatsApp Web outbound AI audio, 24 Dec 2026
- WhatsApp Web inbound AI audio, 26 Dec 2026

### Limits

- One call at a time
- OpenAI Realtime is configured in the Mac app and remains a later call path
- Hindi, Hinglish, and Marathi still need dedicated live tests
- Raspberry Pi + Android migration is planned, not built
