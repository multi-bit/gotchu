"""PCM conversion and streaming resampling for the live call path."""

from __future__ import annotations

import numpy as np

DEVICE_RATE = 48000
GEMINI_INPUT_RATE = 16000
GEMINI_OUTPUT_RATE = 24000
PLAYBACK_PEAK = 0.35


def float_to_pcm16(samples: np.ndarray) -> bytes:
    clipped = np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0)
    pcm = np.round(clipped * 32767.0).astype("<i2")
    return pcm.tobytes()


def pcm16_to_float(data: bytes) -> np.ndarray:
    if not data:
        return np.zeros(0, dtype=np.float32)
    if len(data) % 2:
        data = data[:-1]
    pcm = np.frombuffer(data, dtype="<i2")
    return (pcm.astype(np.float32) / 32768.0).astype(np.float32)


def mix_to_mono(frames: np.ndarray) -> np.ndarray:
    data = np.asarray(frames, dtype=np.float32)
    if data.ndim == 1:
        return data
    if data.shape[1] == 1:
        return data[:, 0]
    return data.mean(axis=1)


def limit_peak(samples: np.ndarray, peak: float = PLAYBACK_PEAK) -> np.ndarray:
    audio = np.asarray(samples, dtype=np.float32)
    if audio.size == 0:
        return audio
    current = float(np.max(np.abs(audio)))
    if current > peak > 0:
        audio = audio * (peak / current)
    return audio


def parse_pcm_rate(mime_type: str | None, default: int = GEMINI_OUTPUT_RATE) -> int:
    if not mime_type:
        return default
    marker = "rate="
    if marker not in mime_type:
        return default
    raw = mime_type.split(marker, 1)[1].split(";", 1)[0].strip()
    try:
        rate = int(raw)
    except ValueError:
        return default
    return rate if rate > 0 else default


class StreamResampler:
    """Linear streaming resampler that keeps leftover input across chunks."""

    def __init__(self, src_rate: int, dst_rate: int) -> None:
        if src_rate <= 0 or dst_rate <= 0:
            raise ValueError("Sample rates must be positive.")
        self.src_rate = int(src_rate)
        self.dst_rate = int(dst_rate)
        self._pending = np.zeros(0, dtype=np.float32)
        self._src_pos = 0.0

    def process(self, samples: np.ndarray) -> np.ndarray:
        incoming = np.asarray(samples, dtype=np.float32).reshape(-1)
        if self.src_rate == self.dst_rate:
            return incoming
        if incoming.size:
            self._pending = np.concatenate([self._pending, incoming])
        if self._pending.size < 2:
            return np.zeros(0, dtype=np.float32)

        step = self.src_rate / float(self.dst_rate)
        max_pos = self._pending.size - 1
        if self._src_pos > max_pos:
            return np.zeros(0, dtype=np.float32)

        count = int(np.floor((max_pos - self._src_pos) / step)) + 1
        if count <= 0:
            return np.zeros(0, dtype=np.float32)

        positions = self._src_pos + step * np.arange(count, dtype=np.float64)
        positions = positions[positions <= max_pos]
        if positions.size == 0:
            return np.zeros(0, dtype=np.float32)

        left = np.floor(positions).astype(np.int64)
        frac = (positions - left).astype(np.float32)
        right = np.minimum(left + 1, self._pending.size - 1)
        out = (1.0 - frac) * self._pending[left] + frac * self._pending[right]

        consumed = int(np.floor(positions[-1]))
        if consumed > 0:
            self._pending = self._pending[consumed:]
            self._src_pos = float(positions[-1] - consumed + step)
        else:
            self._src_pos = float(positions[-1] + step)
        return out.astype(np.float32)
