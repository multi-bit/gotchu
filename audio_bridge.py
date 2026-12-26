#!/usr/bin/env python3
"""Local two-way audio probe for the AI telecaller Phase 1 hardware test.

This utility never uses an API key, never opens a network connection, and does
not record audio unless the operator explicitly opts in after caller consent.

Expected routing for a relayed cellular call:

    Caller -> iPhone -> macOS Phone app -> BlackHole 2ch  -> Python capture
    Python playback -> BlackHole 16ch -> macOS Phone app -> iPhone -> Caller

System Settings should keep Phone-app defaults at:
    Output = BlackHole 2ch
    Input  = BlackHole 16ch

Python must open those devices explicitly. This script refuses to fall back to
the MacBook microphone or speakers for the call path.
"""

from __future__ import annotations

import argparse
import math
import os
import queue
import signal
import subprocess
import sys
import tempfile
import threading
import time
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
import sounddevice as sd

INPUT_DEVICE_NAME = "BlackHole 2ch"
OUTPUT_DEVICE_NAME = "BlackHole 16ch"
FORBIDDEN_FALLBACK_TOKENS = (
    "microphone",
    "speakers",
    "iphone",
    "airpods",
    "headset",
)
DEFAULT_PHRASE = (
    "Hello. This is a local audio test from the Mac. "
    "If you can hear this clearly, please reply after this message."
)
SILENCE_DBFS = -60.0
CLIP_DBFS = -1.0
BLOCKSIZE = 480  # 10 ms at 48 kHz
METER_INTERVAL_S = 0.15


class ProbeError(RuntimeError):
    """Fatal probe configuration or runtime error."""


@dataclass(frozen=True)
class DeviceRef:
    index: int
    name: str
    max_input_channels: int
    max_output_channels: int
    default_samplerate: float


@dataclass
class StreamStats:
    overflows: int = 0
    underflows: int = 0
    other_status: int = 0
    frames_captured: int = 0
    frames_played: int = 0
    peak_abs: float = 0.0
    last_rms: float = 0.0
    last_peak: float = 0.0
    channel_peaks: list[float] = field(default_factory=list)
    heard_signal: bool = False
    clipped: bool = False


def db_fs(value: float, floor: float = 1e-12) -> float:
    return 20.0 * math.log10(max(float(value), floor))


def mix_to_mono(frames: np.ndarray) -> np.ndarray:
    data = np.asarray(frames, dtype=np.float32)
    if data.ndim == 1:
        return data
    if data.shape[1] == 1:
        return data[:, 0]
    return data.mean(axis=1)


def rms_peak(mono: np.ndarray) -> tuple[float, float]:
    if mono.size == 0:
        return 0.0, 0.0
    abs_samples = np.abs(mono)
    peak = float(abs_samples.max())
    rms = float(np.sqrt(np.mean(np.square(mono, dtype=np.float64))))
    return rms, peak


def meter_bar(db_value: float, width: int = 24) -> str:
    # Map -60 dBFS .. 0 dBFS onto the bar.
    clamped = min(0.0, max(-60.0, db_value))
    filled = int(round((clamped + 60.0) / 60.0 * width))
    return "#" * filled + "-" * (width - filled)


def list_devices() -> list[dict]:
    return list(sd.query_devices())


def _device_from_query(index: int, info: dict) -> DeviceRef:
    return DeviceRef(
        index=index,
        name=str(info["name"]),
        max_input_channels=int(info["max_input_channels"]),
        max_output_channels=int(info["max_output_channels"]),
        default_samplerate=float(info["default_samplerate"]),
    )


def find_unique_device(
    devices: Sequence[dict],
    name: str,
    *,
    need_input: bool = False,
    need_output: bool = False,
) -> DeviceRef:
    exact = [
        (index, info)
        for index, info in enumerate(devices)
        if str(info["name"]) == name
    ]
    matches = exact or [
        (index, info)
        for index, info in enumerate(devices)
        if name.lower() in str(info["name"]).lower()
    ]
    if not matches:
        raise ProbeError(
            f"Required audio device {name!r} was not found. "
            "Install BlackHole 2ch and BlackHole 16ch, then reboot if needed. "
            "This probe will not fall back to the Mac microphone or speakers."
        )
    if len(matches) > 1:
        labels = ", ".join(f"{idx}:{info['name']}" for idx, info in matches)
        raise ProbeError(
            f"Device name {name!r} is ambiguous ({labels}). "
            "Disconnect extra virtual devices or pass a unique name."
        )
    index, info = matches[0]
    device = _device_from_query(index, info)
    if need_input and device.max_input_channels < 1:
        raise ProbeError(f"{device.name} has no input channels.")
    if need_output and device.max_output_channels < 1:
        raise ProbeError(f"{device.name} has no output channels.")
    lowered = device.name.lower()
    requested = name.lower()
    if "blackhole" in requested and "blackhole" not in lowered:
        raise ProbeError(
            f"Refusing to use {device.name!r} as a stand-in for {name!r}."
        )
    for token in FORBIDDEN_FALLBACK_TOKENS:
        if token in lowered and token not in requested and "blackhole" not in lowered:
            raise ProbeError(
                f"Refusing to use {device.name!r} as a stand-in for {name!r}."
            )
    return device


def resolve_bridge_devices(
    devices: Sequence[dict] | None = None,
    input_name: str = INPUT_DEVICE_NAME,
    output_name: str = OUTPUT_DEVICE_NAME,
) -> tuple[DeviceRef, DeviceRef]:
    catalog = list(devices) if devices is not None else list_devices()
    capture = find_unique_device(catalog, input_name, need_input=True)
    playback = find_unique_device(catalog, output_name, need_output=True)
    if capture.index == playback.index:
        raise ProbeError(
            "Capture and playback resolved to the same device. "
            "The two-way path requires separate BlackHole devices."
        )
    return capture, playback


def system_audio_snapshot() -> str:
    try:
        result = subprocess.run(
            ["system_profiler", "SPAudioDataType"],
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"(system_profiler unavailable: {exc})"
    return result.stdout.strip() or result.stderr.strip()


def parse_system_defaults(snapshot: str) -> dict[str, str]:
    current_name = ""
    defaults: dict[str, str] = {}
    for raw_line in snapshot.splitlines():
        line = raw_line.strip()
        if line.endswith(":") and not line.startswith("Default") and line != "Devices:":
            current_name = line[:-1]
            continue
        if line == "Default Input Device: Yes" and current_name:
            defaults["input"] = current_name
        elif line == "Default Output Device: Yes" and current_name:
            defaults["output"] = current_name
        elif line == "Default System Output Device: Yes" and current_name:
            defaults["system_output"] = current_name
    return defaults


def print_route_warnings(defaults: dict[str, str]) -> list[str]:
    warnings: list[str] = []
    output_name = defaults.get("output", "")
    input_name = defaults.get("input", "")
    if output_name != INPUT_DEVICE_NAME:
        warnings.append(
            "macOS default OUTPUT is "
            f"{output_name or 'unknown'!r}, not {INPUT_DEVICE_NAME!r}. "
            "The Phone app may play caller audio to the speakers instead of the probe."
        )
    if input_name != OUTPUT_DEVICE_NAME:
        warnings.append(
            "macOS default INPUT is "
            f"{input_name or 'unknown'!r}, not {OUTPUT_DEVICE_NAME!r}. "
            "The Phone app may send the Mac microphone, or may loop caller audio, "
            "instead of taking Python playback."
        )
    if input_name == INPUT_DEVICE_NAME:
        warnings.append(
            "FEEDBACK RISK: default input is BlackHole 2ch, which is also the "
            "caller-capture device. Set System Settings > Sound > Input to BlackHole 16ch."
        )
    return warnings


def print_devices_report() -> int:
    devices = list_devices()
    host = sd.query_hostapis()[0]
    defaults_sd = {
        "input_index": host.get("default_input_device"),
        "output_index": host.get("default_output_device"),
    }
    snapshot = system_audio_snapshot()
    sys_defaults = parse_system_defaults(snapshot)

    print("AI Telecaller Phase 1 probe")
    print("Hardware two-way audio is NOT confirmed until a live cellular call succeeds.")
    print()
    print("PortAudio devices:")
    print(
        f"{'idx':>3}  {'in':>3} {'out':>3}  {'rate':>8}  name"
    )
    for index, info in enumerate(devices):
        marker = []
        if index == defaults_sd["input_index"]:
            marker.append("default-in")
        if index == defaults_sd["output_index"]:
            marker.append("default-out")
        suffix = f"  [{', '.join(marker)}]" if marker else ""
        print(
            f"{index:3d}  {int(info['max_input_channels']):3d} "
            f"{int(info['max_output_channels']):3d}  "
            f"{float(info['default_samplerate']):8.0f}  {info['name']}{suffix}"
        )

    print()
    print("macOS sound defaults (from system_profiler):")
    print(f"  Input         : {sys_defaults.get('input', 'unknown')}")
    print(f"  Output        : {sys_defaults.get('output', 'unknown')}")
    print(f"  System output : {sys_defaults.get('system_output', 'unknown')}")
    print("  Expected for Phone-app relay:")
    print(f"    Output = {INPUT_DEVICE_NAME}   (caller audio leaves the Phone app here)")
    print(f"    Input  = {OUTPUT_DEVICE_NAME}  (Phone app microphone / uplink)")

    print()
    try:
        capture, playback = resolve_bridge_devices(devices)
    except ProbeError as exc:
        print(f"BRIDGE DEVICE CHECK FAILED: {exc}")
        return 2

    print("Python bridge selection (explicit, no fallback):")
    print(
        f"  Capture  {capture.name}  index={capture.index}  "
        f"in_ch={capture.max_input_channels}  rate={capture.default_samplerate:.0f}"
    )
    print(
        f"  Playback {playback.name}  index={playback.index}  "
        f"out_ch={playback.max_output_channels}  rate={playback.default_samplerate:.0f}"
    )
    print()
    print("Call-path reminder:")
    print(f"  Listen/capture uses INPUT of {capture.name}.")
    print(f"  Speak/playback uses OUTPUT of {playback.name}.")
    print("  Caller audio is never copied back to the caller.")

    warnings = print_route_warnings(sys_defaults)
    if warnings:
        print()
        print("ROUTING WARNINGS:")
        for warning in warnings:
            print(f"  - {warning}")
        return 1
    print()
    print("Device check passed. Continue with listen / speak / duplex on a live call.")
    return 0


def choose_samplerate(capture: DeviceRef, playback: DeviceRef | None = None) -> int:
    rates = [int(round(capture.default_samplerate))]
    if playback is not None:
        rates.append(int(round(playback.default_samplerate)))
    if len(set(rates)) != 1:
        raise ProbeError(
            "BlackHole devices report different default sample rates: "
            f"capture={rates[0]} playback={rates[-1]}. "
            "Set both BlackHole devices to 48000 Hz in Audio MIDI Setup."
        )
    return rates[0]


def synthesize_phrase(text: str, wav_path: Path, sample_rate: int, voice: str) -> None:
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "say",
        "-o",
        str(wav_path),
        "--file-format=WAVE",
        f"--data-format=LEI16@{sample_rate}",
        "--channels=1",
        text,
    ]
    if voice:
        command[1:1] = ["-v", voice]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise ProbeError("macOS 'say' was not found; speech synthesis is required.") from exc
    except subprocess.CalledProcessError:
        fallback = [
            "say",
            "-o",
            str(wav_path),
            "--file-format=WAVE",
            f"--data-format=LEI16@{sample_rate}",
            "--channels=1",
            text,
        ]
        result = subprocess.run(fallback, check=False, capture_output=True, text=True)
        if result.returncode != 0:
            raise ProbeError(
                "macOS speech synthesis failed. "
                f"stderr={result.stderr.strip() or result.stdout.strip()}"
            )


def load_wav_mono(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        sample_rate = handle.getframerate()
        sample_width = handle.getsampwidth()
        frames = handle.readframes(handle.getnframes())
    if sample_width != 2:
        raise ProbeError(f"Expected 16-bit WAV, got sample width {sample_width}.")
    pcm = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1)
    return pcm, sample_rate


def resample_linear(samples: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    if src_rate == dst_rate or samples.size == 0:
        return samples.astype(np.float32, copy=False)
    duration = samples.size / float(src_rate)
    dst_count = max(1, int(round(duration * dst_rate)))
    src_x = np.linspace(0.0, 1.0, num=samples.size, endpoint=False)
    dst_x = np.linspace(0.0, 1.0, num=dst_count, endpoint=False)
    return np.interp(dst_x, src_x, samples).astype(np.float32)


def prepare_phrase_audio(
    text: str,
    sample_rate: int,
    voice: str,
    workdir: Path,
) -> np.ndarray:
    wav_path = workdir / "phase1_phrase.wav"
    synthesize_phrase(text, wav_path, sample_rate, voice)
    audio, src_rate = load_wav_mono(wav_path)
    audio = resample_linear(audio, src_rate, sample_rate)
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    target_peak = 0.35
    if peak > target_peak:
        audio = audio * (target_peak / peak)
    return audio


def make_tone(sample_rate: int, seconds: float = 0.6, freq: float = 880.0) -> np.ndarray:
    count = int(sample_rate * seconds)
    t = np.arange(count, dtype=np.float32) / float(sample_rate)
    envelope = np.ones_like(t)
    fade = min(int(0.02 * sample_rate), count // 4 or 1)
    envelope[:fade] = np.linspace(0.0, 1.0, fade, dtype=np.float32)
    envelope[-fade:] = np.linspace(1.0, 0.0, fade, dtype=np.float32)
    return (0.2 * envelope * np.sin(2.0 * np.pi * freq * t)).astype(np.float32)


class StopFlag:
    def __init__(self) -> None:
        self._event = threading.Event()

    def stop(self, *_args: object) -> None:
        self._event.set()

    @property
    def stopped(self) -> bool:
        return self._event.is_set()

    def wait(self, timeout: float) -> bool:
        return self._event.wait(timeout)


def install_stop_handlers(flag: StopFlag) -> None:
    signal.signal(signal.SIGINT, flag.stop)
    signal.signal(signal.SIGTERM, flag.stop)


def update_capture_stats(stats: StreamStats, indata: np.ndarray, status: sd.CallbackFlags) -> None:
    if status:
        if status.input_overflow:
            stats.overflows += 1
        else:
            stats.other_status += 1
    mono = mix_to_mono(indata)
    rms, peak = rms_peak(mono)
    stats.frames_captured += int(mono.size)
    stats.last_rms = rms
    stats.last_peak = peak
    stats.peak_abs = max(stats.peak_abs, peak)
    if indata.ndim == 2:
        stats.channel_peaks = [
            float(np.max(np.abs(indata[:, ch]))) for ch in range(indata.shape[1])
        ]
    if db_fs(peak) >= SILENCE_DBFS:
        stats.heard_signal = True
    if db_fs(peak) >= CLIP_DBFS:
        stats.clipped = True


def format_meter(elapsed: float, stats: StreamStats, extra: str = "") -> str:
    rms_db = db_fs(stats.last_rms)
    peak_db = db_fs(stats.last_peak)
    line = (
        f"\rt={elapsed:5.1f}s  IN {rms_db:6.1f} dBFS rms  "
        f"{peak_db:6.1f} peak  [{meter_bar(rms_db)}]  "
        f"ovf={stats.overflows} unf={stats.underflows}"
    )
    if extra:
        line += f"  {extra}"
    return line[:140].ljust(140)


def print_capture_summary(stats: StreamStats, sample_rate: int, label: str) -> None:
    duration = stats.frames_captured / float(sample_rate) if sample_rate else 0.0
    print()
    print(f"{label} summary:")
    print(f"  captured     : {duration:.2f}s ({stats.frames_captured} frames @ {sample_rate} Hz)")
    print(f"  peak         : {db_fs(stats.peak_abs):.1f} dBFS")
    print(f"  overflows    : {stats.overflows}")
    print(f"  underflows   : {stats.underflows}")
    print(f"  other status : {stats.other_status}")
    if stats.channel_peaks:
        peaks = ", ".join(
            f"ch{i + 1}={db_fs(peak):.1f} dBFS" for i, peak in enumerate(stats.channel_peaks)
        )
        print(f"  last block channel peaks: {peaks}")
    if not stats.heard_signal:
        print("  RESULT: no input above silence threshold.")
        print("  NEXT DIAGNOSTIC:")
        print(f"    1. Confirm a cellular call is answered in the macOS Phone app.")
        print(f"    2. System Settings > Sound > Output must be {INPUT_DEVICE_NAME}.")
        print("    3. Ask the remote caller to speak; silence should stay near/below -60 dBFS.")
        print("    4. If the Phone app ignores virtual devices, note the actual route.")
        print("    5. Grant microphone permission to Terminal/Python only if macOS prompts.")
        print("    6. A moving meter on the MacBook microphone would be a wrong-device failure.")
    elif stats.clipped:
        print("  RESULT: input reached clipping. Lower call/output volume and retest.")
    else:
        print("  RESULT: input energy was detected. This is not proof it was caller speech.")
        print("  Ask the remote caller whether they spoke, then correlate with the meter.")


def maybe_open_recorder(
    path: str | None,
    consent: bool,
    sample_rate: int,
) -> wave.Wave_write | None:
    if not path:
        return None
    if not consent:
        raise ProbeError(
            "WAV recording is disabled by default. Re-run with --record-wav PATH "
            "and --caller-consent only after the caller has opted in."
        )
    handle = wave.open(path, "wb")
    handle.setnchannels(1)
    handle.setsampwidth(2)
    handle.setframerate(sample_rate)
    print(f"Recording mono WAV to {path} (consent flag present).")
    return handle


def write_recorder_frames(handle: wave.Wave_write | None, mono: np.ndarray) -> None:
    if handle is None:
        return
    clipped = np.clip(mono, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype("<i2")
    handle.writeframes(pcm.tobytes())


def listen(args: argparse.Namespace) -> int:
    capture, _playback = resolve_bridge_devices(
        input_name=args.input_device,
        output_name=args.output_device,
    )
    sample_rate = choose_samplerate(capture)
    channels = capture.max_input_channels
    stats = StreamStats()
    stop = StopFlag()
    install_stop_handlers(stop)
    recorder = maybe_open_recorder(args.record_wav, args.caller_consent, sample_rate)
    frames_q: queue.Queue[np.ndarray] = queue.Queue(maxsize=50)

    def callback(indata, frames, time_info, status):  # noqa: ANN001
        update_capture_stats(stats, indata.copy(), status)
        try:
            frames_q.put_nowait(mix_to_mono(indata.copy()))
        except queue.Full:
            stats.overflows += 1

    print(f"Listening on {capture.name} index={capture.index} "
          f"channels={channels} rate={sample_rate} Hz for {args.seconds:.0f}s")
    print("Ask the remote caller to speak. Ctrl+C stops cleanly.")
    started = time.monotonic()
    try:
        with sd.InputStream(
            device=capture.index,
            channels=channels,
            samplerate=sample_rate,
            blocksize=BLOCKSIZE,
            dtype="float32",
            callback=callback,
        ):
            next_meter = started
            while not stop.stopped:
                elapsed = time.monotonic() - started
                if args.seconds > 0 and elapsed >= args.seconds:
                    break
                try:
                    mono = frames_q.get(timeout=0.05)
                    write_recorder_frames(recorder, mono)
                except queue.Empty:
                    pass
                if time.monotonic() >= next_meter:
                    sys.stdout.write(format_meter(elapsed, stats))
                    sys.stdout.flush()
                    next_meter += METER_INTERVAL_S
    except sd.PortAudioError as exc:
        raise ProbeError(
            f"Could not open input device {capture.name}: {exc}. "
            "Check microphone permission and that BlackHole is loaded."
        ) from exc
    finally:
        if recorder is not None:
            recorder.close()
        print()
    print_capture_summary(stats, sample_rate, "Listen")
    return 0 if stats.heard_signal else 1


class PhrasePlayer:
    def __init__(self, audio: np.ndarray, channels: int) -> None:
        self.audio = audio.astype(np.float32, copy=False)
        self.channels = channels
        self.position = 0
        self.started = False
        self.finished = False
        self.frames_played = 0
        self.lock = threading.Lock()

    def start(self) -> None:
        with self.lock:
            self.started = True

    def callback_fill(self, outdata: np.ndarray, status: sd.CallbackFlags, stats: StreamStats) -> None:
        if status:
            if status.output_underflow:
                stats.underflows += 1
            else:
                stats.other_status += 1
        frames = outdata.shape[0]
        outdata.fill(0)
        with self.lock:
            if not self.started or self.finished:
                return
            remaining = self.audio.size - self.position
            take = min(frames, remaining)
            if take > 0:
                chunk = self.audio[self.position : self.position + take]
                # Phone/FaceTime voice processing is more reliable with a
                # stereo uplink than with 16 identical BlackHole channels.
                active = min(2, outdata.shape[1])
                outdata[:take, :active] = chunk.reshape(-1, 1)
                self.position += take
                self.frames_played += take
                stats.frames_played = self.frames_played
            if self.position >= self.audio.size:
                self.finished = True

    @property
    def queued_seconds(self) -> float:
        return self.audio.size  # caller divides by sample rate

    def progress_label(self, sample_rate: int) -> str:
        with self.lock:
            if not self.started:
                return "PLAY=waiting"
            played = self.frames_played / float(sample_rate)
            total = self.audio.size / float(sample_rate)
            state = "done" if self.finished else "playing"
            return f"PLAY={state} {played:.1f}/{total:.1f}s"


def speak(args: argparse.Namespace) -> int:
    _capture, playback = resolve_bridge_devices(
        input_name=args.input_device,
        output_name=args.output_device,
    )
    sample_rate = choose_samplerate(_capture, playback)
    channels = playback.max_output_channels
    stats = StreamStats()
    stop = StopFlag()
    install_stop_handlers(stop)

    with tempfile.TemporaryDirectory(prefix="ai-telecaller-") as tmp:
        if getattr(args, "tone", False):
            audio = make_tone(sample_rate, seconds=2.0, freq=880.0)
            label = "diagnostic tone"
        else:
            audio = prepare_phrase_audio(args.phrase, sample_rate, args.voice, Path(tmp))
            label = "local test phrase"
        player = PhrasePlayer(audio, channels)
        duration = audio.size / float(sample_rate)
        print(
            f"Playing {label} to {playback.name} index={playback.index} "
            f"channels={channels} rate={sample_rate} Hz ({duration:.1f}s)."
        )
        print("The Mac speakers may stay silent. That is expected while BlackHole is selected.")
        print("Queued audio is not proof the remote caller heard it.")
        if args.monitor:
            print("Local monitor requested: also playing the phrase on the Mac speakers.")

        def callback(outdata, frames, time_info, status):  # noqa: ANN001
            player.callback_fill(outdata, status, stats)
            if stop.stopped:
                raise sd.CallbackStop

        player.start()
        started = time.monotonic()
        try:
            with sd.OutputStream(
                device=playback.index,
                channels=channels,
                samplerate=sample_rate,
                blocksize=BLOCKSIZE,
                dtype="float32",
                callback=callback,
            ):
                if args.monitor:
                    monitor = _start_monitor(audio, sample_rate)
                else:
                    monitor = None
                try:
                    while not stop.stopped and not player.finished:
                        elapsed = time.monotonic() - started
                        sys.stdout.write(
                            f"\rt={elapsed:5.1f}s  {player.progress_label(sample_rate)}  "
                            f"played_frames={stats.frames_played}  unf={stats.underflows}".ljust(120)
                        )
                        sys.stdout.flush()
                        time.sleep(METER_INTERVAL_S)
                    # Keep the stream open briefly so the last block can drain.
                    time.sleep(0.15)
                finally:
                    if monitor is not None:
                        monitor.stop()
                        monitor.close()
        except sd.PortAudioError as exc:
            raise ProbeError(
                f"Could not open output device {playback.name}: {exc}."
            ) from exc

    print()
    print("Speak summary:")
    print(f"  queued frames : {audio.size}")
    print(f"  played frames : {stats.frames_played}")
    print(f"  underflows    : {stats.underflows}")
    if stats.frames_played < audio.size:
        print("  RESULT: playback stopped before the phrase finished.")
        return 1
    print("  RESULT: the phrase was written to BlackHole 16ch.")
    print("  Ask the remote caller whether they heard it clearly, with no echo.")
    print("  Do not treat this as confirmed until the caller says they heard it.")
    return 0


def find_monitor_speakers(devices: Sequence[dict]) -> DeviceRef:
    catalog = list(devices)
    names = [str(info["name"]) for info in catalog]
    speakers = [
        name
        for name in names
        if "speaker" in name.lower() and "blackhole" not in name.lower()
    ]
    if len(speakers) == 1:
        return find_unique_device(catalog, speakers[0], need_output=True)
    preferred = [
        name
        for name in speakers
        if any(token in name.lower() for token in ("macbook", "imac", "mac mini", "mac studio", "mac pro"))
    ]
    if len(preferred) == 1:
        return find_unique_device(catalog, preferred[0], need_output=True)
    if speakers:
        raise ProbeError(
            "More than one speaker device is available for --monitor: "
            + ", ".join(speakers)
        )
    raise ProbeError("No Mac speaker device was found for --monitor.")


def _start_monitor(audio: np.ndarray, sample_rate: int) -> sd.OutputStream:
    devices = list_devices()
    speakers = find_monitor_speakers(devices)
    position = {"i": 0}

    def callback(outdata, frames, time_info, status):  # noqa: ANN001
        outdata.fill(0)
        start = position["i"]
        take = min(frames, audio.size - start)
        if take > 0:
            chunk = audio[start : start + take]
            outdata[:take, :] = chunk.reshape(-1, 1)
            position["i"] += take
        if position["i"] >= audio.size:
            raise sd.CallbackStop

    stream = sd.OutputStream(
        device=speakers.index,
        channels=min(2, speakers.max_output_channels),
        samplerate=sample_rate,
        blocksize=BLOCKSIZE,
        dtype="float32",
        callback=callback,
    )
    stream.start()
    return stream


def duplex(args: argparse.Namespace) -> int:
    capture, playback = resolve_bridge_devices(
        input_name=args.input_device,
        output_name=args.output_device,
    )
    sample_rate = choose_samplerate(capture, playback)
    in_channels = capture.max_input_channels
    out_channels = playback.max_output_channels
    stats = StreamStats()
    stop = StopFlag()
    install_stop_handlers(stop)
    recorder = maybe_open_recorder(args.record_wav, args.caller_consent, sample_rate)
    frames_q: queue.Queue[np.ndarray] = queue.Queue(maxsize=50)

    with tempfile.TemporaryDirectory(prefix="ai-telecaller-") as tmp:
        audio = prepare_phrase_audio(args.phrase, sample_rate, args.voice, Path(tmp))
        player = PhrasePlayer(audio, out_channels)
        phrase_started_at: dict[str, float | None] = {"t": None}
        leak_hits = {"n": 0}
        play_windows = {"n": 0}

        def duplex_callback(indata, outdata, frames, time_info, status):  # noqa: ANN001
            copied = indata.copy()
            update_capture_stats(stats, copied, status)
            try:
                frames_q.put_nowait(mix_to_mono(copied))
            except queue.Full:
                stats.overflows += 1
            player.callback_fill(outdata, status, stats)

        print("Duplex probe: capture and playback stay isolated.")
        print(
            f"  IN  {capture.name} idx={capture.index} ch={in_channels} @ {sample_rate} Hz"
        )
        print(
            f"  OUT {playback.name} idx={playback.index} ch={out_channels} @ {sample_rate} Hz"
        )
        print(
            f"A local test phrase will play after {args.delay:.1f}s. "
            "Ask the caller to keep talking during and after the phrase."
        )
        print("Ctrl+C stops cleanly. Recording stays off unless consent flags are set.")

        started = time.monotonic()
        try:
            with sd.Stream(
                device=(capture.index, playback.index),
                channels=(in_channels, out_channels),
                samplerate=sample_rate,
                blocksize=BLOCKSIZE,
                dtype="float32",
                callback=duplex_callback,
            ):
                next_meter = started
                phrase_armed = False
                while not stop.stopped:
                    now = time.monotonic()
                    elapsed = now - started
                    if args.seconds > 0 and elapsed >= args.seconds:
                        break
                    if not phrase_armed and elapsed >= args.delay:
                        player.start()
                        phrase_armed = True
                        phrase_started_at["t"] = now
                        print()
                        print("Playing test phrase into BlackHole 16ch now.")
                    try:
                        mono = frames_q.get(timeout=0.05)
                        write_recorder_frames(recorder, mono)
                    except queue.Empty:
                        pass
                    if now >= next_meter:
                        extra = player.progress_label(sample_rate)
                        sys.stdout.write(format_meter(elapsed, stats, extra))
                        sys.stdout.flush()
                        next_meter += METER_INTERVAL_S
                        if player.started and not player.finished:
                            play_windows["n"] += 1
                            # If capture jumps while we inject audio, flag possible leak.
                            if db_fs(stats.last_rms) > -35.0:
                                leak_hits["n"] += 1
        except sd.PortAudioError as exc:
            raise ProbeError(f"Could not open duplex devices: {exc}") from exc
        finally:
            if recorder is not None:
                recorder.close()
            print()

    print_capture_summary(stats, sample_rate, "Duplex capture")
    print("Duplex playback summary:")
    print(f"  queued frames : {audio.size}")
    print(f"  played frames : {stats.frames_played}")
    print(f"  underflows    : {stats.underflows}")
    if play_windows["n"] and leak_hits["n"] / play_windows["n"] > 0.6:
        print(
            "  LEAK WARNING: capture stayed loud while the test phrase was playing. "
            "That can mean the Phone app is looping output to input, or the caller "
            "was talking at the same time. Ask the caller whether they heard an echo "
            "of their own voice."
        )
    print()
    print("Hardware confirmation still required from you:")
    print("  1. Did caller speech move the meter, and did silence lower it?")
    print("  2. Did the remote caller clearly hear the Python phrase?")
    print("  3. Could the caller speak while the phrase was playing?")
    print("  4. After the phrase, was the caller reply captured without the phrase")
    print("     being mistaken for caller audio?")
    print("  5. Any echo, clipping, or repeated feedback?")
    return 0 if stats.heard_signal and stats.frames_played >= audio.size else 1


def _capture_rms_while(
    device: DeviceRef,
    sample_rate: int,
    seconds: float,
    playback_device: DeviceRef | None = None,
    playback_audio: np.ndarray | None = None,
) -> tuple[float, float, int, int]:
    """Capture for a short window, optionally playing audio at the same time.

    macOS Core Audio cannot reliably open independent input and output streams
    on the same BlackHole device (`-10863`). Same-device loopback therefore uses
    one duplex Stream. Cross-device capture/playback can use separate streams.
    """
    stats = StreamStats()
    callbacks = {"n": 0}
    channels_in = device.max_input_channels
    player = None
    if playback_device is not None and playback_audio is not None:
        player = PhrasePlayer(playback_audio, playback_device.max_output_channels)
        player.start()

    def in_callback(indata, frames, time_info, status):  # noqa: ANN001
        callbacks["n"] += 1
        update_capture_stats(stats, indata.copy(), status)

    same_device = (
        playback_device is not None and playback_device.index == device.index
    )
    if same_device:
        def duplex_callback(indata, outdata, frames, time_info, status):  # noqa: ANN001
            callbacks["n"] += 1
            update_capture_stats(stats, indata.copy(), status)
            assert player is not None
            player.callback_fill(outdata, status, stats)

        with sd.Stream(
            device=(device.index, device.index),
            channels=(channels_in, playback_device.max_output_channels),
            samplerate=sample_rate,
            blocksize=BLOCKSIZE,
            dtype="float32",
            callback=duplex_callback,
        ):
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                time.sleep(0.05)
    else:
        out_stream = None
        try:
            with sd.InputStream(
                device=device.index,
                channels=channels_in,
                samplerate=sample_rate,
                blocksize=BLOCKSIZE,
                dtype="float32",
                callback=in_callback,
            ):
                if player is not None and playback_device is not None:
                    def out_callback(outdata, frames, time_info, status):  # noqa: ANN001
                        player.callback_fill(outdata, status, stats)

                    out_stream = sd.OutputStream(
                        device=playback_device.index,
                        channels=playback_device.max_output_channels,
                        samplerate=sample_rate,
                        blocksize=BLOCKSIZE,
                        dtype="float32",
                        callback=out_callback,
                    )
                    out_stream.start()
                deadline = time.monotonic() + seconds
                while time.monotonic() < deadline:
                    time.sleep(0.05)
        finally:
            if out_stream is not None:
                out_stream.stop()
                out_stream.close()
    return stats.last_rms, stats.peak_abs, stats.overflows + stats.underflows, callbacks["n"]


def self_check(_args: argparse.Namespace) -> int:
    capture, playback = resolve_bridge_devices()
    sample_rate = choose_samplerate(capture, playback)
    print("Local BlackHole self-check. This does NOT prove the Phone app route.")
    print("Keep the Phone app idle for this check so call audio does not mix in.")
    tone = make_tone(sample_rate)
    failures = 0

    print("\n1) Isolation: play into BlackHole 16ch, listen on BlackHole 2ch")
    _rms, peak, _xrun, callbacks = _capture_rms_while(
        capture,
        sample_rate,
        seconds=1.0,
        playback_device=playback,
        playback_audio=tone,
    )
    peak_db = db_fs(peak)
    print(
        f"   BlackHole 2ch peak during 16ch playback: {peak_db:.1f} dBFS "
        f"({callbacks} capture callbacks)"
    )
    if callbacks < 1:
        print("   FAIL: capture produced no callbacks, so isolation cannot be judged.")
        failures += 1
    elif peak_db > -40.0:
        print("   FAIL: capture device heard the playback device. Paths are not isolated.")
        failures += 1
    else:
        print("   PASS: injected playback did not appear on the caller-capture device.")

    print("\n2) Loopback: play into BlackHole 2ch, listen on BlackHole 2ch")
    _rms, peak, _xrun, callbacks = _capture_rms_while(
        capture,
        sample_rate,
        seconds=1.0,
        playback_device=capture,
        playback_audio=tone,
    )
    peak_db = db_fs(peak)
    print(
        f"   BlackHole 2ch peak during 2ch playback: {peak_db:.1f} dBFS "
        f"({callbacks} capture callbacks)"
    )
    if callbacks < 1 or peak_db < -40.0:
        print("   FAIL: BlackHole 2ch loopback produced no measurable signal.")
        failures += 1
    else:
        print("   PASS: BlackHole 2ch can carry a local signal into Python capture.")

    print("\n3) Loopback: play into BlackHole 16ch, listen on BlackHole 16ch")
    listen_16 = DeviceRef(
        index=playback.index,
        name=playback.name,
        max_input_channels=playback.max_input_channels,
        max_output_channels=playback.max_output_channels,
        default_samplerate=playback.default_samplerate,
    )
    _rms, peak, _xrun, callbacks = _capture_rms_while(
        listen_16,
        sample_rate,
        seconds=1.0,
        playback_device=playback,
        playback_audio=tone,
    )
    peak_db = db_fs(peak)
    print(
        f"   BlackHole 16ch peak during 16ch playback: {peak_db:.1f} dBFS "
        f"({callbacks} capture callbacks)"
    )
    if callbacks < 1 or peak_db < -40.0:
        print("   FAIL: BlackHole 16ch loopback produced no measurable signal.")
        failures += 1
    else:
        print("   PASS: Python can write a local signal into BlackHole 16ch.")

    print()
    if failures:
        print(f"Self-check finished with {failures} failure(s).")
        print("Fix virtual-device installation before attempting a cellular call.")
        return 1
    print("Self-check passed locally. Continue with a consenting cellular call test.")
    print("The remote caller still has to confirm they heard the phrase.")
    return 0


def _add_device_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--input-device",
        default=INPUT_DEVICE_NAME,
        help="Capture device name (default: BlackHole 2ch)",
    )
    parser.add_argument(
        "--output-device",
        default=OUTPUT_DEVICE_NAME,
        help="Playback device name (default: BlackHole 16ch)",
    )


def _add_speech_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--voice", default="Aman", help="macOS say voice (default: Aman)")
    parser.add_argument("--phrase", default=DEFAULT_PHRASE, help="Local test phrase")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Phase 1 local audio probe for the AI telecaller. No network, no API key."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    devices_parser = sub.add_parser("devices", help="List devices and verify BlackHole routing")
    _add_device_args(devices_parser)

    listen_parser = sub.add_parser("listen", help="Capture caller audio and show meters")
    _add_device_args(listen_parser)
    listen_parser.add_argument("--seconds", type=float, default=20.0)
    listen_parser.add_argument("--record-wav", default=None)
    listen_parser.add_argument(
        "--caller-consent",
        action="store_true",
        help="Required together with --record-wav after the caller opts in",
    )

    speak_parser = sub.add_parser("speak", help="Play a local test phrase to the call uplink")
    _add_device_args(speak_parser)
    _add_speech_args(speak_parser)
    speak_parser.add_argument(
        "--monitor",
        action="store_true",
        help="Also play the phrase on the MacBook speakers for the local operator",
    )
    speak_parser.add_argument(
        "--tone",
        action="store_true",
        help="Play a 2-second 880 Hz diagnostic tone instead of the spoken phrase",
    )

    duplex_parser = sub.add_parser(
        "duplex",
        help="Capture and playback at the same time, then inject a test phrase",
    )
    _add_device_args(duplex_parser)
    _add_speech_args(duplex_parser)
    duplex_parser.add_argument("--seconds", type=float, default=45.0)
    duplex_parser.add_argument("--delay", type=float, default=5.0)
    duplex_parser.add_argument("--record-wav", default=None)
    duplex_parser.add_argument("--caller-consent", action="store_true")

    self_check_parser = sub.add_parser(
        "self-check",
        help="Local BlackHole isolation/loopback check; not a cellular-call test",
    )
    _add_device_args(self_check_parser)
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        if args.command == "devices":
            return print_devices_report()
        if args.command == "listen":
            return listen(args)
        if args.command == "speak":
            return speak(args)
        if args.command == "duplex":
            return duplex(args)
        if args.command == "self-check":
            return self_check(args)
        parser.error(f"Unknown command {args.command}")
        return 2
    except ProbeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print("Restore normal audio in System Settings > Sound if you changed devices.", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nStopped.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
