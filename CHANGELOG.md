# Changelog

All notable prototype milestones are listed here. Dates are from live validation on the development Mac.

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
- 49 unit tests that never place a phone call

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
