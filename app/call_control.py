"""Experimental call control for a consenting test.

Looks at Phone and incoming-call notification UI through Accessibility,
including nested buttons. The Continuity ring often appears as a top-right
banner, so a cropped screen scan can click Accept or End when that banner
is visible. Manual answer and hang-up remain available. Never dials.
"""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

ANSWER_MARKERS = ("accept", "answer")
HANGUP_MARKERS = ("end call", "hang up", "end")
DECLINE_MARKERS = ("decline", "reject")
WATCH_PROCESSES = (
    "Phone",
    "NotificationCenter",
    "UserNotificationCenter",
    "ControlCenter",
    "FaceTimeNotificationExtension",
    "FaceTimeNotificationService",
    "FaceTimeNotificationViewBridgeService",
)
BANNER_SRC = Path(__file__).with_name("call_banner.swift")
BANNER_BIN = Path("/tmp/gotchu-banner")
FULL_SHOT = Path("/tmp/gotchu-full.png")
BANNER_SHOT = Path("/tmp/gotchu-banner.png")


class CallControlError(RuntimeError):
    """Phone call-control action failed."""


@dataclass(frozen=True)
class PhoneSnapshot:
    accessibility: bool
    phone_running: bool
    buttons: tuple[str, ...]
    incoming: bool
    active: bool
    banner: bool = False


@dataclass(frozen=True)
class BannerHit:
    text: str
    x: float
    y: float
    w: float
    h: float

    @property
    def cx(self) -> float:
        return self.x + self.w / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.h / 2.0


def _run_osascript(script: str, timeout: float = 12.0) -> str:
    result = subprocess.run(
        ["osascript", "-"],
        input=script,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        err = (result.stderr or result.stdout or "osascript failed").strip()
        raise CallControlError(err)
    return (result.stdout or "").strip()


def accessibility_enabled() -> bool:
    try:
        value = _run_osascript(
            'tell application "System Events" to return UI elements enabled',
            timeout=8.0,
        )
    except (CallControlError, subprocess.TimeoutExpired):
        return False
    return value.lower() == "true"


def phone_running() -> bool:
    result = subprocess.run(
        ["pgrep", "-x", "Phone"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0


def normalize_label(*parts: str) -> str:
    for part in parts:
        text = " ".join((part or "").split())
        if text and text.lower() != "missing value":
            return text
    return ""


def classify_button(name: str) -> str | None:
    label = " ".join(name.lower().replace("-", " ").split())
    if not label or label == "missing value":
        return None
    if label in {"accept", "answer", "accept call", "answer call"}:
        return "answer"
    if label.startswith("accept ") or label.startswith("answer "):
        return "answer"
    if label in HANGUP_MARKERS or label.startswith("end "):
        return "hangup"
    return None


def _watch_list() -> str:
    return ", ".join(f'"{name}"' for name in WATCH_PROCESSES)


def _recursive_helpers() -> str:
    return '''
using terms from application "System Events"
  on labelOf(targetNode)
    set btnName to ""
    set btnDesc to ""
    try
      set btnName to name of targetNode as text
    end try
    try
      set btnDesc to description of targetNode as text
    end try
    set label to btnName
    if label is "" or label is "missing value" then set label to btnDesc
    if label is "missing value" then set label to ""
    return label
  end labelOf

  on collectButtons(targetNode, depth, procName)
    if depth > 12 then return ""
    set out to ""
    set nodeRole to ""
    try
      set nodeRole to role of targetNode as text
    end try
    if nodeRole is "AXButton" or nodeRole is "AXMenuButton" then
      set label to labelOf(targetNode)
      if label is not "" then set out to out & procName & "|" & label & linefeed
    end if
    try
      set kids to UI elements of targetNode
      repeat with childNode in kids
        set out to out & collectButtons(childNode, depth + 1, procName)
      end repeat
    end try
    return out
  end collectButtons

  on clickMatching(targetNode, depth, wanted)
    if depth > 12 then return ""
    set nodeRole to ""
    try
      set nodeRole to role of targetNode as text
    end try
    if nodeRole is "AXButton" or nodeRole is "AXMenuButton" then
      set label to labelOf(targetNode)
      if label is wanted then
        click targetNode
        return label
      end if
    end if
    try
      set kids to UI elements of targetNode
      repeat with childNode in kids
        set clicked to clickMatching(childNode, depth + 1, wanted)
        if clicked is not "" then return clicked
      end repeat
    end try
    return ""
  end clickMatching
end using terms from
'''


def _list_watched_buttons() -> tuple[str, ...]:
    script = (
        _recursive_helpers()
        + f'''
tell application "System Events"
  set found to ""
  repeat with procName in {{{_watch_list()}}}
    if exists process procName then
      tell process procName
        try
          repeat with w in windows
            set found to found & my collectButtons(w, 0, procName)
          end repeat
        end try
      end tell
    end if
  end repeat
  return found
end tell
'''
    )
    raw = _run_osascript(script, timeout=12.0)
    if not raw:
        return ()
    labels = []
    for line in raw.splitlines():
        if "|" in line:
            labels.append(line.split("|", 1)[1].strip())
        elif line.strip():
            labels.append(line.strip())
    return tuple(labels)


def _ensure_banner_bin() -> Path:
    needs_build = (not BANNER_BIN.exists()) or (
        BANNER_SRC.exists() and BANNER_BIN.stat().st_mtime < BANNER_SRC.stat().st_mtime
    )
    if needs_build:
        result = subprocess.run(
            ["swiftc", "-O", str(BANNER_SRC), "-o", str(BANNER_BIN)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            err = (result.stderr or result.stdout or "swiftc failed").strip()
            raise CallControlError(f"Banner helper compile failed: {err}")
    return BANNER_BIN


def _banner_cmd(args: list[str], timeout: float = 8.0) -> str:
    binary = _ensure_banner_bin()
    result = subprocess.run(
        [str(binary), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        err = (result.stderr or result.stdout or "banner helper failed").strip()
        raise CallControlError(err)
    return (result.stdout or "").strip()


def parse_ocr_hits(raw: str) -> tuple[BannerHit, ...]:
    hits: list[BannerHit] = []
    for line in raw.splitlines():
        if line.startswith("size "):
            continue
        parts = line.split(" ", 2)
        if len(parts) < 3 or "," not in parts[0] or "x" not in parts[1]:
            continue
        try:
            x_text, y_text = parts[0].split(",", 1)
            w_text, h_text = parts[1].split("x", 1)
            hits.append(
                BannerHit(
                    text=parts[2].strip(),
                    x=float(x_text),
                    y=float(y_text),
                    w=float(w_text),
                    h=float(h_text),
                )
            )
        except ValueError:
            continue
    return tuple(hits)


def _whole_label(text: str) -> str:
    return " ".join(text.lower().replace("-", " ").split())


def outbound_connected_from_hits(hits: tuple[BannerHit, ...]) -> bool:
    for hit in hits:
        text = " ".join(hit.text.lower().split())
        if "click to call" in text or text.endswith("calling"):
            return False
        if "using your iphone" in text and any(
            part.count(":") == 1 and part.replace(":", "").isdigit()
            for part in text.replace("-", " ").split()
        ):
            return True
    return False


def banner_action_from_hits(hits: tuple[BannerHit, ...], kind: str) -> BannerHit | None:
    texts = tuple(hit.text for hit in hits)
    if kind == "answer":
        target = next((hit for hit in hits if classify_button(hit.text) == "answer"), None)
        decline = any(_whole_label(text) in {"decline", "reject"} or _whole_label(text).startswith("decline") for text in texts)
        if target and decline:
            return target
        return None
    if kind == "hangup":
        target = next((hit for hit in hits if classify_button(hit.text) == "hangup"), None)
        in_call = any(_whole_label(text) in {"mute", "keypad", "speaker"} for text in texts)
        if target and in_call:
            return target
        return None
    return None


def _screen_metrics() -> tuple[int, int, float]:
    raw = _banner_cmd(["screen"], timeout=5.0)
    width_text, height_text, scale_text = raw.split()
    return int(width_text), int(height_text), float(scale_text)


def _capture_banner_hits() -> tuple[tuple[BannerHit, ...], int, int, float]:
    width, height, scale = _screen_metrics()
    region_x = int(width * 0.68)
    region_y = 0
    region_w = max(1, width - region_x)
    region_h = max(1, int(height * 0.22))
    shot = subprocess.run(
        [
            "screencapture",
            "-x",
            f"-R{region_x},{region_y},{region_w},{region_h}",
            str(BANNER_SHOT),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if shot.returncode != 0 or not BANNER_SHOT.exists():
        return (), region_x, region_y, scale
    raw = _banner_cmd(["ocr", str(BANNER_SHOT)], timeout=35.0)
    return parse_ocr_hits(raw), region_x, region_y, scale


def banner_action_point(kind: str) -> tuple[float, float] | None:
    try:
        hits, region_x, region_y, scale = _capture_banner_hits()
    except (CallControlError, subprocess.TimeoutExpired, ValueError):
        return None
    hit = banner_action_from_hits(hits, kind)
    if hit is None or scale <= 0:
        return None
    point_x = region_x + hit.cx / scale
    point_y = region_y + hit.cy / scale
    return point_x, point_y


def _click_point(x: float, y: float) -> None:
    _banner_cmd(["click", f"{x:.1f}", f"{y:.1f}"], timeout=5.0)


def snapshot() -> PhoneSnapshot:
    enabled = accessibility_enabled()
    running = phone_running()
    buttons: tuple[str, ...] = ()
    if enabled:
        try:
            buttons = _list_watched_buttons()
        except (CallControlError, subprocess.TimeoutExpired):
            buttons = ()
    kinds = {classify_button(name) for name in buttons}
    banner = False
    if "answer" not in kinds:
        banner = banner_action_point("answer") is not None
    incoming = "answer" in kinds or banner
    active = "hangup" in kinds and "answer" not in kinds
    if not active and not incoming:
        active = banner_action_point("hangup") is not None
    return PhoneSnapshot(
        accessibility=enabled,
        phone_running=running,
        buttons=buttons,
        incoming=incoming,
        active=active,
        banner=banner,
    )


def require_accessibility() -> None:
    if not accessibility_enabled():
        raise CallControlError(
            "Device control permission is off. On this Mac open System Settings → "
            "Privacy & Security → Device Control and Data Access, enable Terminal, "
            "Python, or Gotchu, then retry. Manual answer still works."
        )


def _click_classified(kind: str) -> str:
    require_accessibility()
    buttons = _list_watched_buttons()
    target = next((name for name in buttons if classify_button(name) == kind), "")
    if not target:
        raise CallControlError(
            f"No {kind} button found. Visible buttons: {', '.join(buttons) or 'none'}."
        )
    safe = target.replace("\\", "\\\\").replace('"', '\\"')
    script = (
        _recursive_helpers()
        + f'''
tell application "System Events"
  repeat with procName in {{{_watch_list()}}}
    if exists process procName then
      tell process procName
        try
          repeat with w in windows
            set clicked to my clickMatching(w, 0, "{safe}")
            if clicked is not "" then return clicked
          end repeat
        end try
      end tell
    end if
  end repeat
  return ""
end tell
'''
    )
    clicked = _run_osascript(script, timeout=12.0)
    if not clicked:
        raise CallControlError(f"Found {kind} button {target!r} but click failed.")
    return clicked


def answer_call(timeout: float = 15.0) -> PhoneSnapshot:
    before = snapshot()
    if before.active:
        return before
    if not before.incoming:
        raise CallControlError(
            "No incoming call Accept/Answer button is visible. "
            f"Visible buttons: {', '.join(before.buttons) or 'none'}."
        )
    clicked = False
    try:
        _click_classified("answer")
        clicked = True
    except CallControlError:
        point = banner_action_point("answer")
        if point is None:
            raise
        print(f"Clicking top-right banner Accept at {point[0]:.0f},{point[1]:.0f}.")
        _click_point(*point)
        clicked = True
    if not clicked:
        raise CallControlError("Answer click did not run.")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        after = snapshot()
        if after.active:
            return after
        time.sleep(0.25)
    raise CallControlError("Answer click did not produce an active call.")


def hangup_call(timeout: float = 15.0) -> PhoneSnapshot:
    before = snapshot()
    if not before.active and not before.incoming:
        return before
    if before.incoming and not before.active:
        raise CallControlError("Call is still ringing. Refusing to hang up an unanswered call.")
    try:
        _click_classified("hangup")
    except CallControlError:
        point = banner_action_point("hangup")
        if point is None:
            if not phone_running():
                return snapshot()
            raise
        print(f"Clicking call End at {point[0]:.0f},{point[1]:.0f}.")
        _click_point(*point)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        after = snapshot()
        if not after.active:
            return after
        time.sleep(0.25)
    raise CallControlError("Hang-up click did not end the call.")


def warmup_banner_scan() -> None:
    try:
        banner_action_point("answer")
    except (CallControlError, subprocess.TimeoutExpired):
        return


def wait_for_outbound_connected(timeout: float, stop_check) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if stop_check():
            raise CallControlError("Stopped while waiting for the outbound call to connect.")
        try:
            hits, *_rest = _capture_banner_hits()
        except (CallControlError, subprocess.TimeoutExpired, ValueError):
            hits = ()
        if outbound_connected_from_hits(hits):
            print("Outbound call connected. Starting AI audio.")
            return
        time.sleep(0.25)
    raise CallControlError("Timed out waiting for the outbound call to connect.")


def wait_for_incoming(timeout: float, stop_check) -> PhoneSnapshot:
    require_accessibility()
    warmup_banner_scan()
    deadline = time.monotonic() + timeout
    last_buttons: tuple[str, ...] | None = None
    last_banner = False
    while time.monotonic() < deadline:
        if stop_check():
            raise CallControlError("Stopped while waiting for an incoming call.")
        state = snapshot()
        if state.buttons != last_buttons or state.banner != last_banner:
            extra = " banner-accept" if state.banner else ""
            print(f"Call UI buttons: {', '.join(state.buttons) or 'none'}{extra}")
            last_buttons = state.buttons
            last_banner = state.banner
        if state.incoming or state.active:
            return state
        time.sleep(0.3)
    raise CallControlError("Timed out waiting for an incoming Phone call.")
