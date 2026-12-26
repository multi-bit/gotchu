"""WhatsApp Web call path for a consenting test.

WhatsApp Web carries the call over the internet. The linked phone must stay
online. This module never opens WhatsApp, never dials, and never clicks a
call button. The operator answers or starts the call in the browser.
"""

from __future__ import annotations

from pathlib import Path

WHATSAPP_WEB_URL = "https://web.whatsapp.com"
BROWSER_APPS = (
    ("Google Chrome", Path("/Applications/Google Chrome.app")),
    ("Microsoft Edge", Path("/Applications/Microsoft Edge.app")),
    ("Safari", Path("/Applications/Safari.app")),
    ("Firefox", Path("/Applications/Firefox.app")),
)


def installed_browsers() -> tuple[str, ...]:
    return tuple(name for name, path in BROWSER_APPS if path.exists())


def routing_lines() -> tuple[str, ...]:
    browsers = installed_browsers()
    browser_text = ", ".join(browsers) if browsers else "none found"
    return (
        "WhatsApp Web call path. No call will be placed.",
        "  transport    : WhatsApp Web, internet call, not the cellular Phone app",
        f"  url          : {WHATSAPP_WEB_URL}",
        f"  browsers     : {browser_text}",
        "  linked phone : must stay online and connected to WhatsApp Web",
        "  mac output   : BlackHole 2ch, so Python can hear the caller",
        "  mac input    : BlackHole 16ch, so WhatsApp can hear the AI",
        "  chrome mic   : BlackHole 16ch, in Chrome microphone settings",
        "  answer       : manual, in the WhatsApp Web call window",
        "  hang up      : manual, in the WhatsApp Web call window",
        "Allow the browser microphone when WhatsApp asks. Use Chrome if the call button is missing.",
    )


def phone_controls_blocked(whatsapp_web: bool) -> str:
    if not whatsapp_web:
        return ""
    return (
        "WhatsApp Web calls are answered and ended in the browser. "
        "Phone auto-answer, connect detection, and hang-up do not apply."
    )
