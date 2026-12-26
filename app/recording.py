"""Consent-gated mono WAV recording for a live test call.

The saved clip mixes caller capture with the AI playback so both sides of the
conversation are present. Gemini still receives caller audio only.
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from app.formats import DEVICE_RATE, float_to_pcm16


def mix_call_recording(caller: np.ndarray, ai_audio: np.ndarray) -> np.ndarray:
    left = np.asarray(caller, dtype=np.float32).reshape(-1)
    right = np.asarray(ai_audio, dtype=np.float32).reshape(-1)
    if left.size != right.size:
        raise RecordingError("Caller and AI recording blocks must be the same length.")
    return np.clip(left + right, -1.0, 1.0)


class RecordingError(RuntimeError):
    """Recording could not start."""


class CallRecorder:
    def __init__(self, path: Path, sample_rate: int = DEVICE_RATE) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._handle = wave.open(str(path), "wb")
        self._handle.setnchannels(1)
        self._handle.setsampwidth(2)
        self._handle.setframerate(sample_rate)
        self.frames_written = 0

    def write(self, mono: np.ndarray) -> None:
        pcm = float_to_pcm16(mono)
        self._handle.writeframes(pcm)
        self.frames_written += int(np.asarray(mono).size)

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None


def open_recorder(path: str | None, consent: bool) -> CallRecorder | None:
    if not path:
        return None
    if not consent:
        raise RecordingError(
            "Recording stays off unless the caller opted in. "
            "Re-run with --record-wav PATH and --caller-consent."
        )
    recorder = CallRecorder(Path(path))
    print(f"Recording mixed caller and AI audio to {path} (consent flag present).")
    return recorder
