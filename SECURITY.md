# Security policy

## Secrets

- Store API keys in `.env` or in `~/Library/Application Support/Gotchu/`
- Never commit `.env`
- Never print keys in logs, screenshots, or issue reports
- `.env.example` must stay empty of real credentials

## Call data

- Recording is off by default
- A WAV is written only when recording and caller consent are both set
- Transcript saving is off by default
- Do not attach call audio or transcripts to public issues

## Supported use

Gotchu is a consent-based prototype. Use it only after the caller is told the conversation is an AI test and that cloud audio processing may apply.

Do not use this repository for spam, impersonation, covert recording, or unattended bulk calling.

## Reporting a vulnerability

Open a private report if GitHub private vulnerability reporting is enabled. Otherwise email the.multibit@gmail.com and include:

- Affected command or screen
- Steps to reproduce
- Whether a key, recording, or live call is involved

Do not post exploit details in a public issue.
