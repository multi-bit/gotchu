"""Switch macOS default audio devices for a call, then restore the Mac devices."""

from __future__ import annotations

import ctypes
import ctypes.util
from ctypes import POINTER, Structure, byref, c_char_p, c_int32, c_uint32, c_void_p, sizeof

CALL_OUTPUT = "BlackHole 2ch"
CALL_INPUT = "BlackHole 16ch"
RESTORE_OUTPUT = "MacBook Pro Speakers"
RESTORE_INPUT = "MacBook Pro Microphone"


class AudioRouteError(RuntimeError):
    """The Mac audio route could not be changed."""


class AudioObjectPropertyAddress(Structure):
    _fields_ = [("mSelector", c_uint32), ("mScope", c_uint32), ("mElement", c_uint32)]


def _fourcc(code: str) -> int:
    return int.from_bytes(code.encode("ascii"), "big")


_CORE = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreAudio"))
_CF = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))
_CORE.AudioObjectGetPropertyDataSize.argtypes = [
    c_uint32,
    POINTER(AudioObjectPropertyAddress),
    c_uint32,
    c_void_p,
    POINTER(c_uint32),
]
_CORE.AudioObjectGetPropertyData.argtypes = [
    c_uint32,
    POINTER(AudioObjectPropertyAddress),
    c_uint32,
    c_void_p,
    POINTER(c_uint32),
    c_void_p,
]
_CORE.AudioObjectSetPropertyData.argtypes = [
    c_uint32,
    POINTER(AudioObjectPropertyAddress),
    c_uint32,
    c_void_p,
    c_uint32,
    c_void_p,
]
_CF.CFStringGetCString.argtypes = [c_void_p, c_char_p, c_int32, c_uint32]
_CF.CFStringGetCString.restype = ctypes.c_bool
_CF.CFRelease.argtypes = [c_void_p]

_SYSTEM = 1
_DEVICES = _fourcc("dev#")
_NAME = _fourcc("lnam")
_GLOBAL = _fourcc("glob")
_DEFAULT_OUTPUT = _fourcc("dOut")
_DEFAULT_INPUT = _fourcc("dIn ")
_DEFAULT_SYSTEM_OUTPUT = _fourcc("sOut")


def _device_ids() -> list[int]:
    addr = AudioObjectPropertyAddress(_DEVICES, _GLOBAL, 0)
    size = c_uint32(0)
    status = _CORE.AudioObjectGetPropertyDataSize(_SYSTEM, byref(addr), 0, None, byref(size))
    if status != 0:
        raise AudioRouteError("Could not list Mac audio devices.")
    count = size.value // 4
    ids = (c_uint32 * count)()
    status = _CORE.AudioObjectGetPropertyData(_SYSTEM, byref(addr), 0, None, byref(size), ids)
    if status != 0:
        raise AudioRouteError("Could not read Mac audio devices.")
    return list(ids)


def device_name(device_id: int) -> str:
    addr = AudioObjectPropertyAddress(_NAME, _GLOBAL, 0)
    cfstr = c_void_p()
    size = c_uint32(sizeof(cfstr))
    status = _CORE.AudioObjectGetPropertyData(device_id, byref(addr), 0, None, byref(size), byref(cfstr))
    if status != 0 or not cfstr.value:
        return ""
    buf = ctypes.create_string_buffer(256)
    _CF.CFStringGetCString(cfstr, buf, 256, 0x08000100)
    name = buf.value.decode()
    _CF.CFRelease(cfstr)
    return name


def device_names() -> list[str]:
    return [device_name(device_id) for device_id in _device_ids()]


def current_default(selector: int) -> str:
    addr = AudioObjectPropertyAddress(selector, _GLOBAL, 0)
    device = c_uint32(0)
    size = c_uint32(sizeof(device))
    status = _CORE.AudioObjectGetPropertyData(_SYSTEM, byref(addr), 0, None, byref(size), byref(device))
    if status != 0:
        raise AudioRouteError("Could not read the current Mac audio device.")
    return device_name(device.value)


def set_default(selector: int, name: str) -> None:
    matches = [device_id for device_id in _device_ids() if device_name(device_id) == name]
    if len(matches) != 1:
        raise AudioRouteError(f"Audio device not found: {name}")
    addr = AudioObjectPropertyAddress(selector, _GLOBAL, 0)
    device = c_uint32(matches[0])
    status = _CORE.AudioObjectSetPropertyData(_SYSTEM, byref(addr), 0, None, sizeof(device), byref(device))
    if status != 0:
        raise AudioRouteError(f"Could not select audio device: {name}")


def route_for_call() -> dict[str, str]:
    set_default(_DEFAULT_OUTPUT, CALL_OUTPUT)
    set_default(_DEFAULT_SYSTEM_OUTPUT, CALL_OUTPUT)
    set_default(_DEFAULT_INPUT, CALL_INPUT)
    return current_route()


def restore_mac_audio() -> dict[str, str]:
    set_default(_DEFAULT_OUTPUT, RESTORE_OUTPUT)
    set_default(_DEFAULT_SYSTEM_OUTPUT, RESTORE_OUTPUT)
    set_default(_DEFAULT_INPUT, RESTORE_INPUT)
    return current_route()


def current_route() -> dict[str, str]:
    return {
        "output": current_default(_DEFAULT_OUTPUT),
        "input": current_default(_DEFAULT_INPUT),
        "system_output": current_default(_DEFAULT_SYSTEM_OUTPUT),
    }


def blackhole_ready() -> bool:
    names = set(device_names())
    return CALL_OUTPUT in names and CALL_INPUT in names
