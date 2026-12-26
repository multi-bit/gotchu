# Safety

Gotchu speaks on a real phone line. Treat every live call as a consented test.

## Before a call

- Tell the other person this is an AI test
- Say that audio may be processed on the Mac and by the cloud voice provider
- Say whether recording is on
- Keep one call at a time

## Defaults

| Control | Default |
|---|---|
| Cloud session | Off until `--caller-informed` |
| Recording | Off |
| Transcripts | Off |
| CLI auto-answer | Off |
| CLI auto hang-up | Off |
| Mac app Phone auto-answer | On while the receptionist is on |
| WhatsApp click / dial | Never automated |

## Call control

Manual answer and hang-up always work. CLI auto-answer needs:

- `--standby`
- a visible Phone call
- Accessibility / Device Control permission

The Mac app uses the same Accessibility path for Phone calls after Setup is complete.

If UI control is unreliable, stay manual.

## Knowledge

The agent may use only configured business facts. It must not invent prices, address, trials, or bookings. It must not ask for OTPs, passwords, or card numbers.

## Commercial use

A regular mobile SIM is not automatically approved for mass outreach. Check carrier terms, consent rules, and applicable telemarketing law before any business deployment.

## Restore the Mac

After testing, restore speakers and microphone in **System Settings → Sound**.
