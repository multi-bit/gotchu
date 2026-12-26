"""Switch macOS default audio devices for a call, then restore the previous Mac devices."""

from __future__ import annotations

import ctypes
import ctypes.util
import json
from ctypes import POINTER, Structure, byref, c_char_p, c_int32, c_uint32, c_void_p, sizeof
from pathlib import Path

from app.store import data_dir

CALL_OUTPUT = "BlackHole 2ch"
CALL_INPUT = "BlackHole 16ch"
RESTORE_FILE = "audio-restore.json"


class AudioRouteError(RuntimeError):
    """The Mac audio route could not be changed."""


class AudioObjectPropertyAddress(Structure):
    _fields_ = [("mSelector", c_uint32), ("mScope", c_uint32), ("mElement", c_uint32)]


def _fourcc(code: str) -> int:
    return int.from_bytes(code.encode("ascii"), "big")


_CORE = None
_CF = None


def _macos_audio():
    """Load CoreAudio only when a live Mac route is read or changed."""
    global _CORE, _CF
    if _CORE is not None and _CF is not None:
        return _CORE, _CF
    core_path = ctypes.util.find_library("CoreAudio")
    cf_path = ctypes.util.find_library("CoreFoundation")
    if not core_path or not cf_path:
        raise AudioRouteError("Mac audio routing needs CoreAudio.")
    core = ctypes.cdll.LoadLibrary(core_path)
    cf = ctypes.cdll.LoadLibrary(cf_path)
    core.AudioObjectGetPropertyDataSize.argtypes = [
        c_uint32,
        POINTER(AudioObjectPropertyAddress),
        c_uint32,
        c_void_p,
        POINTER(c_uint32),
    ]
    core.AudioObjectGetPropertyData.argtypes = [
        c_uint32,
        POINTER(AudioObjectPropertyAddress),
        c_uint32,
        c_void_p,
        POINTER(c_uint32),
        c_void_p,
    ]
    core.AudioObjectSetPropertyData.argtypes = [
        c_uint32,
        POINTER(AudioObjectPropertyAddress),
        c_uint32,
        c_void_p,
        c_uint32,
        c_void_p,
    ]
    cf.CFStringGetCString.argtypes = [c_void_p, c_char_p, c_int32, c_uint32]
    cf.CFStringGetCString.restype = ctypes.c_bool
    cf.CFRelease.argtypes = [c_void_p]
    _CORE = core
    _CF = cf
    return _CORE, _CF


_SYSTEM = 1
_DEVICES = _fourcc("dev#")
_NAME = _fourcc("lnam")
_GLOBAL = _fourcc("glob")
_DEFAULT_OUTPUT = _fourcc("dOut")
_DEFAULT_INPUT = _fourcc("dIn ")
_DEFAULT_SYSTEM_OUTPUT = _fourcc("sOut")


def is_call_device(name: str) -> bool:
    return "blackhole" in name.lower()


def restore_point_path() -> Path:
    return data_dir() / RESTORE_FILE


def _device_ids() -> list[int]:
    core, _cf = _macos_audio()
    addr = AudioObjectPropertyAddress(_DEVICES, _GLOBAL, 0)
    size = c_uint32(0)
    status = core.AudioObjectGetPropertyDataSize(_SYSTEM, byref(addr), 0, None, byref(size))
    if status != 0:
        raise AudioRouteError("Could not list Mac audio devices.")
    count = size.value // 4
    ids = (c_uint32 * count)()
    status = core.AudioObjectGetPropertyData(_SYSTEM, byref(addr), 0, None, byref(size), ids)
    if status != 0:
        raise AudioRouteError("Could not read Mac audio devices.")
    return list(ids)


def device_name(device_id: int) -> str:
    core, cf = _macos_audio()
    addr = AudioObjectPropertyAddress(_NAME, _GLOBAL, 0)
    cfstr = c_void_p()
    size = c_uint32(sizeof(cfstr))
    status = core.AudioObjectGetPropertyData(device_id, byref(addr), 0, None, byref(size), byref(cfstr))
    if status != 0 or not cfstr.value:
        return ""
    buf = ctypes.create_string_buffer(256)
    cf.CFStringGetCString(cfstr, buf, 256, 0x08000100)
    name = buf.value.decode()
    cf.CFRelease(cfstr)
    return name


def device_names() -> list[str]:
    return [device_name(device_id) for device_id in _device_ids()]


def current_default(selector: int) -> str:
    core, _cf = _macos_audio()
    addr = AudioObjectPropertyAddress(selector, _GLOBAL, 0)
    device = c_uint32(0)
    size = c_uint32(sizeof(device))
    status = core.AudioObjectGetPropertyData(_SYSTEM, byref(addr), 0, None, byref(size), byref(device))
    if status != 0:
        raise AudioRouteError("Could not read the current Mac audio device.")
    return device_name(device.value)


def set_default(selector: int, name: str) -> None:
    matches = [device_id for device_id in _device_ids() if device_name(device_id) == name]
    if len(matches) != 1:
        raise AudioRouteError(f"Audio device not found: {name}")
    core, _cf = _macos_audio()
    addr = AudioObjectPropertyAddress(selector, _GLOBAL, 0)
    device = c_uint32(matches[0])
    status = core.AudioObjectSetPropertyData(_SYSTEM, byref(addr), 0, None, sizeof(device), byref(device))
    if status != 0:
        raise AudioRouteError(f"Could not select audio device: {name}")


def current_route() -> dict[str, str]:
    return {
        "output": current_default(_DEFAULT_OUTPUT),
        "input": current_default(_DEFAULT_INPUT),
        "system_output": current_default(_DEFAULT_SYSTEM_OUTPUT),
    }


def pick_named_device(names: list[str], wanted: str) -> str | None:
    if wanted and wanted in names and not is_call_device(wanted):
        return wanted
    return None


def pick_fallback_output(names: list[str]) -> str:
    speakers = [
        name
        for name in names
        if "speaker" in name.lower() and not is_call_device(name)
    ]
    if len(speakers) == 1:
        return speakers[0]
    preferred = [
        name
        for name in speakers
        if any(token in name.lower() for token in ("macbook", "imac", "mac mini", "mac studio", "mac pro"))
    ]
    if len(preferred) == 1:
        return preferred[0]
    hardware = [
        name
        for name in names
        if name
        and not is_call_device(name)
        and "microphone" not in name.lower()
        and "iphone" not in name.lower()
    ]
    if hardware:
        return hardware[0]
    raise AudioRouteError("No Mac speaker device was found to restore.")


def pick_fallback_input(names: list[str]) -> str:
    microphones = [
        name
        for name in names
        if "microphone" in name.lower()
        and "iphone" not in name.lower()
        and not is_call_device(name)
    ]
    if len(microphones) == 1:
        return microphones[0]
    preferred = [
        name
        for name in microphones
        if any(token in name.lower() for token in ("macbook", "imac", "mac mini", "mac studio", "mac pro"))
    ]
    if len(preferred) == 1:
        return preferred[0]
    if microphones:
        return microphones[0]
    raise AudioRouteError("No Mac microphone device was found to restore.")


def choose_restore_route(saved: dict[str, str] | None, names: list[str]) -> dict[str, str]:
    saved = saved or {}
    output = pick_named_device(names, saved.get("output", "")) or pick_fallback_output(names)
    system_output = pick_named_device(names, saved.get("system_output", "")) or output
    microphone = pick_named_device(names, saved.get("input", "")) or pick_fallback_input(names)
    return {
        "output": output,
        "input": microphone,
        "system_output": system_output,
    }


def load_restore_point() -> dict[str, str] | None:
    path = restore_point_path()
    if not path.is_file():
        return None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(loaded, dict):
        return None
    return {
        "output": str(loaded.get("output") or ""),
        "input": str(loaded.get("input") or ""),
        "system_output": str(loaded.get("system_output") or ""),
    }


def save_restore_point(route: dict[str, str] | None = None) -> dict[str, str]:
    current = route or current_route()
    if all(is_call_device(current.get(key, "")) for key in ("output", "input", "system_output")):
        existing = load_restore_point()
        if existing:
            return existing
        return current
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = restore_point_path()
    path.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
    return current


def route_for_call() -> dict[str, str]:
    save_restore_point()
    set_default(_DEFAULT_OUTPUT, CALL_OUTPUT)
    set_default(_DEFAULT_SYSTEM_OUTPUT, CALL_OUTPUT)
    set_default(_DEFAULT_INPUT, CALL_INPUT)
    return current_route()


def restore_mac_audio() -> dict[str, str]:
    chosen = choose_restore_route(load_restore_point(), device_names())
    set_default(_DEFAULT_OUTPUT, chosen["output"])
    set_default(_DEFAULT_SYSTEM_OUTPUT, chosen["system_output"])
    set_default(_DEFAULT_INPUT, chosen["input"])
    return current_route()


def blackhole_ready() -> bool:
    names = set(device_names())
    return CALL_OUTPUT in names and CALL_INPUT in names
