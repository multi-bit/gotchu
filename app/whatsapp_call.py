"""Detect a WhatsApp Web call state from the Mac screen. Does not click or dial."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

WATCH_SRC = Path(__file__).with_name("whatsapp_watch.swift")
WATCH_BIN = Path("/tmp/gotchu-whatsapp-watch")
TIMER_RE = re.compile(r"\b\d{1,2}:\d{2}\b")


class WhatsAppWatchError(RuntimeError):
    """WhatsApp call-state detection failed."""


def classify_call_text(text: str) -> str:
    lowered = text.lower()
    if "calling" in lowered or "ringing" in lowered:
        return "ringing"
    if "in call" in lowered or TIMER_RE.search(text):
        return "connected"
    return "idle"


def ensure_watch_binary() -> Path:
    if WATCH_BIN.exists() and WATCH_BIN.stat().st_mtime >= WATCH_SRC.stat().st_mtime:
        return WATCH_BIN
    result = subprocess.run(
        ["swiftc", "-O", str(WATCH_SRC), "-o", str(WATCH_BIN)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0 or not WATCH_BIN.exists():
        detail = (result.stderr or result.stdout or "swiftc failed").strip()
        raise WhatsAppWatchError(f"Could not build WhatsApp call watcher. {detail}")
    return WATCH_BIN


def call_state() -> str:
    binary = ensure_watch_binary()
    result = subprocess.run(
        [str(binary), "state"],
        capture_output=True,
        text=True,
        timeout=8,
        check=False,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "watch failed").strip()
        raise WhatsAppWatchError(detail)
    state = (result.stdout or "").strip()
    if state not in {"idle", "ringing", "connected"}:
        raise WhatsAppWatchError(f"Unexpected WhatsApp call state: {state}")
    return state
