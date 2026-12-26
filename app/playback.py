"""Bounded playback buffer for live AI audio."""

from __future__ import annotations

import threading

import numpy as np


class PlaybackBuffer:
    def __init__(self, max_samples: int) -> None:
        if max_samples < 1:
            raise ValueError("max_samples must be positive.")
        self.max_samples = int(max_samples)
        self._lock = threading.Lock()
        self._chunks: list[np.ndarray] = []
        self._samples = 0
        self.dropped_samples = 0
        self.played_samples = 0
        self.underflows = 0

    def clear(self) -> None:
        with self._lock:
            self._chunks.clear()
            self._samples = 0

    def push(self, samples: np.ndarray) -> None:
        audio = np.asarray(samples, dtype=np.float32).reshape(-1)
        if audio.size == 0:
            return
        with self._lock:
            self._chunks.append(audio)
            self._samples += int(audio.size)
            while self._samples > self.max_samples and self._chunks:
                dropped = self._chunks.pop(0)
                self._samples -= int(dropped.size)
                self.dropped_samples += int(dropped.size)

    def pull(self, frames: int) -> np.ndarray:
        out = np.zeros(frames, dtype=np.float32)
        filled = 0
        with self._lock:
            while filled < frames and self._chunks:
                chunk = self._chunks[0]
                take = min(frames - filled, int(chunk.size))
                out[filled : filled + take] = chunk[:take]
                if take == chunk.size:
                    self._chunks.pop(0)
                else:
                    self._chunks[0] = chunk[take:]
                self._samples -= take
                filled += take
            self.played_samples += filled
            if filled < frames:
                self.underflows += 1
        return out

    @property
    def queued_samples(self) -> int:
        with self._lock:
            return self._samples


class GreetingCache:
    """Holds a pre-generated greeting until the call is answered."""

    def __init__(self) -> None:
        self._chunks: list[np.ndarray] = []
        self.complete = False
        self.samples = 0

    def add(self, samples: np.ndarray) -> None:
        audio = np.asarray(samples, dtype=np.float32).reshape(-1)
        if audio.size == 0:
            return
        self._chunks.append(audio)
        self.samples += int(audio.size)

    def mark_complete(self) -> None:
        self.complete = True

    def dump_into(self, playback: PlaybackBuffer) -> int:
        dumped = 0
        for chunk in self._chunks:
            playback.push(chunk)
            dumped += int(chunk.size)
        self._chunks.clear()
        return dumped

    @property
    def ready(self) -> bool:
        return self.complete and self.samples > 0
