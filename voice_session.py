#!/usr/bin/env python3
"""Phase 2 voice session. Manual by default. Test-only auto-answer is opt-in."""

from __future__ import annotations

import argparse
import asyncio
import json
import queue
import signal
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import sounddevice as sd
import websockets

import audio_bridge as probe
from app.formats import (
    DEVICE_RATE,
    GEMINI_INPUT_RATE,
    GEMINI_OUTPUT_RATE,
    StreamResampler,
    float_to_pcm16,
    limit_peak,
    mix_to_mono,
    parse_pcm_rate,
    pcm16_to_float,
)
from app.gemini_live import (
    GeminiLiveError,
    build_audio_message,
    build_setup_message,
    build_text_message,
    extract_audio_chunks,
    parse_server_message,
    redacted_websocket_url,
    transcript_text,
    turn_complete,
    websocket_url,
)
from app.call_control import (
    CallControlError,
    answer_call,
    hangup_call,
    snapshot,
    wait_for_incoming,
    wait_for_outbound_connected,
    warmup_banner_scan,
)
from app.playback import GreetingCache, PlaybackBuffer
from app.recording import RecordingError, mix_call_recording, open_recorder
from app.settings import Settings, load_settings
from app.whatsapp_call import WhatsAppWatchError, call_state as whatsapp_call_state
from app.whatsapp_web import phone_controls_blocked, routing_lines

BLOCKSIZE = 480
CAPTURE_QUEUE_SIZE = 50
PLAYBACK_MAX_SECONDS = 12.0
GREETING_IDLE_SECONDS = 0.7
GREETING_TIMEOUT_SECONDS = 12.0
STANDBY_WAIT_SECONDS = 300
HELLO_SPEECH_DBFS = -40.0
HELLO_SPEECH_SECONDS = 0.25
HELLO_SILENCE_SECONDS = 0.45
HELLO_TIMEOUT_SECONDS = 8.0
KEEPALIVE_INTERVAL_SECONDS = 1.0
KEEPALIVE_SAMPLES = 1600  # 100 ms of 16 kHz PCM16 silence
def greeting_prompt(settings: Settings) -> str:
    return (
        "A consenting caller is now on the line. "
        f"Greet them as the AI assistant for {settings.business_name} "
        f"in one short sentence. Suggested greeting: {settings.greeting}"
    )


class SessionError(RuntimeError):
    """Fatal live-session error."""


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Phase 2 live AI voice session")
    parser.add_argument("--check", action="store_true", help="Check config and devices only")
    parser.add_argument(
        "--standby",
        action="store_true",
        help="Pre-connect Gemini and prepare the greeting before the call is answered",
    )
    parser.add_argument(
        "--start-session",
        action="store_true",
        help="Start cloud audio only after the caller has been informed",
    )
    parser.add_argument(
        "--caller-informed",
        action="store_true",
        help="Required before any cloud session. Confirms the caller was told this is an AI test.",
    )
    parser.add_argument(
        "--go-file",
        default="",
        help="Optional file that starts live playback after the greeting is ready",
    )
    parser.add_argument("--seconds", type=int, default=0, help="Override MAX_CALL_SECONDS")
    parser.add_argument(
        "--auto-answer",
        action="store_true",
        help="Test only: answer a visible incoming Phone call after the greeting is ready",
    )
    parser.add_argument(
        "--wait-connected",
        action="store_true",
        help="Test only: start AI audio as soon as an outbound Mac call connects",
    )
    parser.add_argument(
        "--wait-for-hello",
        action="store_true",
        help="Test only: wait for the other person to speak before playing the greeting",
    )
    parser.add_argument(
        "--auto-hangup",
        action="store_true",
        help="Test only: hang up the Phone call when the session ends",
    )
    parser.add_argument(
        "--record-wav",
        default="",
        help="Write mixed caller and AI audio after consent",
    )
    parser.add_argument(
        "--caller-consent",
        action="store_true",
        help="Required with --record-wav. Confirms the caller opted in to recording.",
    )
    parser.add_argument(
        "--inspect-call-control",
        action="store_true",
        help="Print Phone Accessibility status. Does not answer or hang up.",
    )
    parser.add_argument(
        "--whatsapp-web",
        action="store_true",
        help="Use a WhatsApp Web call instead of the Mac Phone app. Answer and hang up in the browser.",
    )
    return parser.parse_args(argv)


def print_disclosure() -> None:
    print("AI test disclosure:")
    print("  This call is processed by an AI model in the cloud.")
    print("  Gemini free-tier audio may be used by Google to improve products.")
    print("  Recording stays off unless RECORD_CALL_AUDIO=true and the caller opted in.")
    print("  Transcripts stay off unless SAVE_TRANSCRIPTS=true.")
    print("  Auto-answer and hang-up stay off unless those test flags are set.")


def check_ready(settings: Settings, *, whatsapp_web: bool = False) -> int:
    print("Phase 2 readiness check. No call will be placed. No cloud audio will start.")
    if whatsapp_web:
        for line in routing_lines():
            print(line)
    print(f"  provider     : {settings.provider}")
    print(f"  model        : {settings.gemini_live_model}")
    print(f"  business     : {settings.business_name}")
    print(f"  knowledge    : {settings.knowledge_file}")
    print(f"  api key      : {'present' if settings.has_api_key else 'missing'}")
    print(f"  input device : {settings.input_device}")
    print(f"  output device: {settings.output_device}")
    print(f"  max seconds  : {settings.max_call_seconds}")
    if settings.provider != "gemini":
        print("FAIL: this first free test path supports AI_PROVIDER=gemini only.")
        return 1
    try:
        capture, playback = probe.resolve_bridge_devices(
            input_name=settings.input_device,
            output_name=settings.output_device,
        )
    except probe.ProbeError as exc:
        print(f"FAIL: {exc}")
        return 1
    print(
        f"  capture      : {capture.name} idx={capture.index} "
        f"ch={capture.max_input_channels} rate={capture.default_samplerate:.0f}"
    )
    print(
        f"  playback     : {playback.name} idx={playback.index} "
        f"ch={playback.max_output_channels} rate={playback.default_samplerate:.0f}"
    )
    if not settings.has_api_key:
        print("WAITING: add GEMINI_API_KEY to .env before a live AI session.")
        return 2
    if whatsapp_web:
        print("Ready for a manual WhatsApp Web session after the caller is informed.")
        return 0
    state = snapshot()
    print(f"  accessibility: {'on' if state.accessibility else 'off'}")
    print(f"  phone app    : {'running' if state.phone_running else 'not running'}")
    print("Ready for a manual session after the caller is informed.")
    return 0


def inspect_call_control() -> int:
    warmup_banner_scan()
    state = snapshot()
    print("Phone call-control inspection. No call will be answered or ended.")
    print(f"  accessibility: {'on' if state.accessibility else 'off'}")
    print(f"  phone app    : {'running' if state.phone_running else 'not running'}")
    print(f"  buttons      : {', '.join(state.buttons) or 'none'}")
    print("  watched      : nested Phone buttons, notification banners, top-right screen")
    print(f"  banner       : {state.banner}")
    print(f"  incoming     : {state.incoming}")
    print(f"  active       : {state.active}")
    if not state.accessibility:
        print(
            "WAITING: enable Terminal, Python, or Gotchu in System Settings → Privacy & Security → "
            "Device Control and Data Access before auto-answer or hang-up."
        )
        return 2
    return 0


def decode_model_audio(
    pcm: bytes,
    mime: str | None,
    output_resampler: StreamResampler,
) -> np.ndarray:
    rate = parse_pcm_rate(mime, GEMINI_OUTPUT_RATE)
    audio = pcm16_to_float(pcm)
    if rate != GEMINI_OUTPUT_RATE:
        audio = StreamResampler(rate, GEMINI_OUTPUT_RATE).process(audio)
    return limit_peak(output_resampler.process(audio))


class HelloWaiter:
    """Detects a short hello, then a pause, before the greeting should play."""

    def __init__(self) -> None:
        self.heard_speech = False
        self.speech_seconds = 0.0
        self.silence_seconds = 0.0

    def feed(self, mono: np.ndarray, block_seconds: float) -> bool:
        peak = float(np.max(np.abs(mono))) if mono.size else 0.0
        speaking = probe.db_fs(peak) >= HELLO_SPEECH_DBFS
        if speaking:
            self.speech_seconds += block_seconds
            self.silence_seconds = 0.0
            if self.speech_seconds >= HELLO_SPEECH_SECONDS:
                self.heard_speech = True
            return False
        self.speech_seconds = 0.0
        if not self.heard_speech:
            return False
        self.silence_seconds += block_seconds
        return self.silence_seconds >= HELLO_SILENCE_SECONDS


async def wait_until_hello(
    capture_q: queue.Queue[np.ndarray],
    stop: asyncio.Event,
) -> None:
    print("Waiting for the other person to say hello.")
    waiter = HelloWaiter()
    started = time.monotonic()
    block_seconds = BLOCKSIZE / DEVICE_RATE
    while not stop.is_set():
        if time.monotonic() - started >= HELLO_TIMEOUT_SECONDS:
            print("No hello heard in time. Playing greeting.")
            return
        try:
            mono = await asyncio.to_thread(capture_q.get, True, 0.05)
        except queue.Empty:
            continue
        if waiter.feed(mono, block_seconds):
            print("Heard the other person. Playing greeting.")
            return
    raise SessionError("Stopped while waiting for hello.")


def silence_pcm16(samples: int = KEEPALIVE_SAMPLES) -> bytes:
    return b"\x00\x00" * samples


async def wait_for_go(
    go_file: str,
    stop: asyncio.Event,
    *,
    whatsapp_web: bool = False,
    keepalive=None,
) -> None:
    path = Path(go_file) if go_file else None
    if whatsapp_web:
        print("Greeting ready. Answer the WhatsApp Web call in the browser, then press Enter.")
    else:
        print("Greeting ready. Answer the call on the Mac, then press Enter.")
    if path is not None:
        print(f"Or create the go file: {path}")
        if path.exists():
            path.unlink()
    deadline = time.monotonic() + STANDBY_WAIT_SECONDS
    enter_task: asyncio.Future[str] | None = None
    if sys.stdin.isatty():
        enter_task = asyncio.get_running_loop().run_in_executor(None, sys.stdin.readline)
    while not stop.is_set():
        if keepalive is not None:
            await keepalive()
        if path is not None and path.exists():
            print("Go signal received. Starting live playback.")
            return
        if enter_task is not None and enter_task.done():
            print("Enter received. Starting live playback.")
            return
        if time.monotonic() >= deadline:
            raise SessionError("Standby timed out before the call was answered.")
        await asyncio.sleep(0.1)
    raise SessionError("Standby stopped before the call was answered.")


async def wait_for_whatsapp_connected(
    go_file: str,
    stop: asyncio.Event,
    keepalive=None,
) -> None:
    path = Path(go_file) if go_file else None
    print("Watching for the WhatsApp call to connect.")
    if path is not None:
        print(f"Or create the go file: {path}")
        if path.exists():
            path.unlink()
    deadline = time.monotonic() + STANDBY_WAIT_SECONDS
    saw_ringing = False
    while not stop.is_set():
        if keepalive is not None:
            await keepalive()
        if path is not None and path.exists():
            print("Go signal received. Starting live playback.")
            return
        try:
            state = await asyncio.to_thread(whatsapp_call_state)
        except WhatsAppWatchError as exc:
            print(f"WhatsApp call watch failed: {exc}")
            state = "idle"
        if state == "ringing" and not saw_ringing:
            print("WhatsApp call is ringing.")
            saw_ringing = True
        elif state == "connected":
            print("WhatsApp call connected. Starting live playback.")
            return
        if time.monotonic() >= deadline:
            raise SessionError("Standby timed out before the WhatsApp call connected.")
        await asyncio.sleep(0.12)
    raise SessionError("Standby stopped before the WhatsApp call connected.")


async def run_session(
    settings: Settings,
    seconds: int,
    *,
    standby: bool = False,
    go_file: str = "",
    auto_answer: bool = False,
    wait_connected: bool = False,
    wait_for_hello: bool = False,
    auto_hangup: bool = False,
    record_wav: str = "",
    caller_consent: bool = False,
    whatsapp_web: bool = False,
) -> int:
    capture, playback = probe.resolve_bridge_devices(
        input_name=settings.input_device,
        output_name=settings.output_device,
    )
    in_channels = min(2, capture.max_input_channels)
    out_channels = playback.max_output_channels
    capture_q: queue.Queue[np.ndarray] = queue.Queue(maxsize=CAPTURE_QUEUE_SIZE)
    playback_buf = PlaybackBuffer(int(DEVICE_RATE * PLAYBACK_MAX_SECONDS))
    greeting = GreetingCache()
    recorder = open_recorder(record_wav or None, caller_consent)
    stop = asyncio.Event()
    live = asyncio.Event()
    stats = {
        "capture_drops": 0,
        "sent_chunks": 0,
        "recv_audio_chunks": 0,
        "interruptions": 0,
        "first_audio_latency_ms": None,
        "greeting_ready_ms": None,
        "greeting_play_ms": None,
        "record_drops": 0,
    }
    speech_ended_at: float | None = None
    greeting_requested_at: float | None = None
    last_greeting_audio_at: float | None = None

    def request_stop(*_args: Any) -> None:
        stop.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, request_stop)
        except NotImplementedError:
            signal.signal(sig, lambda *_: request_stop())

    def duplex_callback(indata, outdata, frames, time_info, status):  # noqa: ANN001
        mono = mix_to_mono(indata.copy())
        played = playback_buf.pull(frames)
        if recorder is not None:
            try:
                recorder.write(mix_call_recording(mono, played))
            except Exception:
                stats["record_drops"] += 1
        try:
            capture_q.put_nowait(mono)
        except queue.Full:
            stats["capture_drops"] += 1
        outdata.fill(0)
        active = min(2, outdata.shape[1])
        outdata[:, :active] = played.reshape(-1, 1)

    print_disclosure()
    print(f"Connecting to {redacted_websocket_url()}")
    print(
        f"Capture {capture.name} -> Gemini {GEMINI_INPUT_RATE} Hz; "
        f"Gemini {GEMINI_OUTPUT_RATE} Hz -> {playback.name} channels 1-2."
    )
    if standby:
        print("Standby: preparing the greeting before the call is answered.")
    else:
        print("Speak on the live call. Ctrl+C stops the session. Hang up manually.")

    input_resampler = StreamResampler(DEVICE_RATE, GEMINI_INPUT_RATE)
    output_resampler = StreamResampler(GEMINI_OUTPUT_RATE, DEVICE_RATE)

    try:
        async with websockets.connect(
            websocket_url(settings.gemini_api_key),
            max_size=8 * 1024 * 1024,
            ping_interval=20,
            ping_timeout=20,
        ) as ws:
            await ws.send(
                json.dumps(
                    build_setup_message(
                        settings.gemini_live_model,
                        settings.instructions,
                        settings.voice_name,
                        settings.language,
                    )
                )
            )
            raw = await asyncio.wait_for(ws.recv(), timeout=15)
            setup = parse_server_message(raw)
            if "setupComplete" not in setup:
                raise SessionError(f"Gemini setup failed: {setup}")
            print("Gemini Live session ready.")
            greeting_requested_at = time.monotonic()
            await ws.send(json.dumps(build_text_message(greeting_prompt(settings))))

            def maybe_finish_greeting() -> None:
                nonlocal last_greeting_audio_at
                if greeting.complete or greeting.samples == 0 or last_greeting_audio_at is None:
                    return
                if time.monotonic() - last_greeting_audio_at >= GREETING_IDLE_SECONDS:
                    greeting.mark_complete()
                    if stats["greeting_ready_ms"] is None and greeting_requested_at is not None:
                        stats["greeting_ready_ms"] = int(
                            (time.monotonic() - greeting_requested_at) * 1000
                        )
                        print(f"Greeting cached in {stats['greeting_ready_ms']} ms.")

            async def sender() -> None:
                try:
                    while not stop.is_set():
                        if not live.is_set():
                            await asyncio.sleep(0.05)
                            continue
                        try:
                            mono = await asyncio.to_thread(capture_q.get, True, 0.05)
                        except queue.Empty:
                            continue
                        resampled = input_resampler.process(mono)
                        if resampled.size == 0:
                            continue
                        await ws.send(
                            json.dumps(build_audio_message(float_to_pcm16(resampled)))
                        )
                        stats["sent_chunks"] += 1
                        if stats["sent_chunks"] == 1:
                            print("Caller audio is reaching Gemini.")
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    print(f"Live audio send failed: {type(exc).__name__}")
                    stop.set()

            async def receiver() -> None:
                nonlocal speech_ended_at, last_greeting_audio_at
                try:
                    async for raw_message in ws:
                        if stop.is_set():
                            break
                        message = parse_server_message(raw_message)
                        if "goAway" in message:
                            print("Gemini asked the session to close.")
                            stop.set()
                            break
                        server = message.get("serverContent") or {}
                        if server.get("interrupted"):
                            playback_buf.clear()
                            stats["interruptions"] += 1
                            print("Caller interrupted. Cleared queued AI audio.")
                        user_text = transcript_text(message, "inputTranscription")
                        if user_text:
                            speech_ended_at = time.monotonic()
                            if settings.save_transcripts:
                                print(f"Caller: {user_text}")
                        ai_text = transcript_text(message, "outputTranscription")
                        if ai_text and settings.save_transcripts:
                            print(f"AI: {ai_text}")
                        chunks = extract_audio_chunks(message)
                        for pcm, mime in chunks:
                            device_audio = decode_model_audio(pcm, mime, output_resampler)
                            stats["recv_audio_chunks"] += 1
                            if not live.is_set():
                                if not greeting.complete:
                                    greeting.add(device_audio)
                                    last_greeting_audio_at = time.monotonic()
                            else:
                                playback_buf.push(device_audio)
                            if (
                                stats["first_audio_latency_ms"] is None
                                and speech_ended_at is not None
                            ):
                                stats["first_audio_latency_ms"] = int(
                                    (time.monotonic() - speech_ended_at) * 1000
                                )
                        if not live.is_set() and not greeting.complete and turn_complete(message):
                            greeting.mark_complete()
                            if stats["greeting_ready_ms"] is None and greeting_requested_at is not None:
                                stats["greeting_ready_ms"] = int(
                                    (time.monotonic() - greeting_requested_at) * 1000
                                )
                                print(f"Greeting cached in {stats['greeting_ready_ms']} ms.")
                        maybe_finish_greeting()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    if not stop.is_set():
                        print(f"Gemini receive failed: {type(exc).__name__}")
                        stop.set()
                    return
                if not stop.is_set():
                    print("Gemini session closed.")
                    stop.set()

            async def greeting_watch() -> None:
                started = time.monotonic()
                while not stop.is_set() and not greeting.complete:
                    maybe_finish_greeting()
                    if time.monotonic() - started >= GREETING_TIMEOUT_SECONDS:
                        if greeting.samples > 0:
                            greeting.mark_complete()
                            print("Greeting cache timed out after partial audio; using what arrived.")
                        else:
                            print("Greeting was not ready in time. It will play after answer.")
                        break
                    await asyncio.sleep(0.05)

            last_keepalive = 0.0
            keepalive_pcm = silence_pcm16()

            async def keepalive() -> None:
                nonlocal last_keepalive
                now = time.monotonic()
                if now - last_keepalive < KEEPALIVE_INTERVAL_SECONDS:
                    return
                await ws.send(json.dumps(build_audio_message(keepalive_pcm)))
                last_keepalive = now

            sender_task = asyncio.create_task(sender())
            receiver_task = asyncio.create_task(receiver())
            watch_task = asyncio.create_task(greeting_watch())

            if standby:
                while not stop.is_set() and not greeting.complete:
                    if watch_task.done():
                        break
                    await asyncio.sleep(0.05)
                if stop.is_set():
                    raise SessionError("Standby stopped before the call was answered.")
                if auto_answer:
                    print("Waiting for an incoming Phone call to answer.")
                    state = wait_for_incoming(STANDBY_WAIT_SECONDS, stop.is_set)
                    if state.incoming:
                        where = "top-right banner" if state.banner else "Phone"
                        print(f"Incoming call visible on {where}. Answering.")
                        answered = answer_call()
                        if not answered.active:
                            raise SessionError(
                                "The call was not confirmed active after answer. Not starting AI audio."
                            )
                    elif state.active:
                        print("Call already active. Leaving answer state unchanged.")
                    else:
                        raise SessionError("Incoming call was not confirmed. Not starting AI audio.")
                elif wait_connected:
                    print("Waiting for the outbound call to connect.")
                    wait_for_outbound_connected(STANDBY_WAIT_SECONDS, stop.is_set)
                else:
                    print("Keeping the Gemini session alive while waiting.")
                    if not whatsapp_web:
                        await wait_for_go(
                            go_file,
                            stop,
                            whatsapp_web=whatsapp_web,
                            keepalive=keepalive,
                        )
            else:
                live.set()

            live_started = time.monotonic()
            deadline = live_started + seconds

            def play_greeting() -> None:
                playback_buf.clear()
                if greeting.samples:
                    dumped = greeting.dump_into(playback_buf)
                    stats["greeting_play_ms"] = int((time.monotonic() - live_started) * 1000)
                    print(
                        f"Playing cached greeting ({dumped} samples) "
                        f"{stats['greeting_play_ms']} ms after go."
                    )
                live.set()
                if whatsapp_web:
                    print("Speak on the WhatsApp call. Ctrl+C stops the session. Hang up in the browser.")
                elif auto_hangup:
                    print("Speak on the live call. Ctrl+C stops the session and hangs up.")
                else:
                    print("Speak on the live call. Ctrl+C stops the session. Hang up manually.")

            async def drain_until_live() -> None:
                while not stop.is_set() and not live.is_set():
                    try:
                        capture_q.get_nowait()
                    except queue.Empty:
                        await asyncio.sleep(0.01)

            with sd.Stream(
                device=(capture.index, playback.index),
                channels=(in_channels, out_channels),
                samplerate=DEVICE_RATE,
                blocksize=BLOCKSIZE,
                dtype="float32",
                callback=duplex_callback,
            ):
                if standby and whatsapp_web and not live.is_set():
                    drain_task = asyncio.create_task(drain_until_live())
                    try:
                        print("Audio path ready. Waiting for the WhatsApp call to connect.")
                        live_started = time.monotonic()
                        deadline = live_started + seconds
                        await wait_for_whatsapp_connected(
                            go_file,
                            stop,
                            keepalive=keepalive,
                        )
                        live_started = time.monotonic()
                        deadline = live_started + seconds
                    finally:
                        drain_task.cancel()
                        await asyncio.gather(drain_task, return_exceptions=True)
                if wait_for_hello:
                    await wait_until_hello(capture_q, stop)
                play_greeting()
                saw_active_ui = bool(auto_answer or wait_connected)
                saw_whatsapp_call = False
                idle_checks = 0
                next_call_check = time.monotonic() + 0.4
                while not stop.is_set() and time.monotonic() < deadline:
                    if (auto_answer or wait_connected) and time.monotonic() >= next_call_check:
                        state = await asyncio.to_thread(snapshot)
                        if state.active:
                            saw_active_ui = True
                            idle_checks = 0
                        elif saw_active_ui and not state.incoming:
                            idle_checks += 1
                            if idle_checks >= 2:
                                print("Call ended. Stopping the AI session.")
                                break
                        next_call_check = time.monotonic() + 2.0
                    elif whatsapp_web and time.monotonic() >= next_call_check:
                        try:
                            wa_state = await asyncio.to_thread(whatsapp_call_state)
                        except WhatsAppWatchError:
                            wa_state = "idle"
                        if wa_state in {"ringing", "connected"}:
                            saw_whatsapp_call = True
                            idle_checks = 0
                        elif saw_whatsapp_call:
                            idle_checks += 1
                            if idle_checks >= 2:
                                print("WhatsApp call ended. Stopping the AI session.")
                                break
                        next_call_check = time.monotonic() + 0.8
                    await asyncio.sleep(0.1)
            stop.set()
            sender_task.cancel()
            receiver_task.cancel()
            watch_task.cancel()
            await asyncio.gather(
                sender_task, receiver_task, watch_task, return_exceptions=True
            )
            try:
                await ws.send(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))
            except Exception:
                pass
    except GeminiLiveError:
        raise
    except SessionError:
        raise
    except Exception as exc:
        raise SessionError(f"Live session failed: {exc}") from exc
    finally:
        playback_buf.clear()
        while not capture_q.empty():
            try:
                capture_q.get_nowait()
            except queue.Empty:
                break
        if recorder is not None:
            recorder.close()
            print(f"Saved recording: {recorder.path} ({recorder.frames_written} frames)")
        if auto_hangup:
            try:
                hangup_call()
                print("Auto hang-up sent to Phone.")
            except CallControlError as exc:
                print(f"Auto hang-up failed. Hang up manually. {exc}")

    print("Session stopped.")
    print(f"  sent chunks        : {stats['sent_chunks']}")
    print(f"  received audio     : {stats['recv_audio_chunks']}")
    print(f"  capture drops      : {stats['capture_drops']}")
    print(f"  playback drops     : {playback_buf.dropped_samples}")
    print(f"  playback underflows: {playback_buf.underflows}")
    print(f"  interruptions      : {stats['interruptions']}")
    if record_wav:
        print(f"  record drops       : {stats['record_drops']}")
    if stats["greeting_ready_ms"] is not None:
        print(f"  greeting ready     : {stats['greeting_ready_ms']} ms")
    if stats["greeting_play_ms"] is not None:
        print(f"  greeting play      : {stats['greeting_play_ms']} ms after go")
    if stats["first_audio_latency_ms"] is not None:
        print(f"  first audio latency: {stats['first_audio_latency_ms']} ms")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        settings = load_settings()
    except ValueError as exc:
        print(f"Invalid settings: {exc}")
        return 1

    if args.inspect_call_control:
        return inspect_call_control()

    starting = args.start_session or args.standby
    if args.check or not starting:
        return check_ready(settings, whatsapp_web=args.whatsapp_web)

    if not args.caller_informed:
        print("Refusing to start. Re-run with --caller-informed after telling the caller this is an AI test.")
        return 1
    if args.record_wav and not args.caller_consent:
        print("Recording stays off unless --record-wav and --caller-consent are both set.")
        return 1
    if args.auto_answer and not args.standby:
        print("Auto-answer needs --standby so the greeting is ready before the call is answered.")
        return 1
    if args.wait_connected and not args.standby:
        print("Outbound connect detection needs --standby so the greeting is ready first.")
        return 1
    if args.wait_connected and args.auto_answer:
        print("Use either --auto-answer or --wait-connected, not both.")
        return 1
    if args.whatsapp_web and (args.auto_answer or args.auto_hangup or args.wait_connected):
        print(phone_controls_blocked(True))
        return 1
    if args.wait_for_hello and not args.wait_connected and not args.whatsapp_web:
        print("--wait-for-hello needs --wait-connected.")
        return 1
    if args.wait_for_hello and args.whatsapp_web and not args.standby:
        print("WhatsApp hello-wait needs --standby so the greeting is ready first.")
        return 1
    if (args.auto_answer or args.auto_hangup) and not snapshot().accessibility:
        print(
            "Auto-answer/hang-up needs Device Control and Data Access. Enable Terminal, Python, or Gotchu in "
            "System Settings → Privacy & Security → Device Control and Data Access."
        )
        return 1
    if settings.record_call_audio and not args.record_wav:
        print("RECORD_CALL_AUDIO is true, but recording still needs --record-wav and --caller-consent.")
    if not settings.has_api_key:
        print("GEMINI_API_KEY is missing. Add it to .env. The key is never printed.")
        return 1
    if settings.provider != "gemini":
        print("This first free test path supports AI_PROVIDER=gemini only.")
        return 1

    seconds = args.seconds or settings.max_call_seconds
    try:
        return asyncio.run(
            run_session(
                settings,
                seconds,
                standby=args.standby,
                go_file=args.go_file,
                auto_answer=args.auto_answer,
                wait_connected=args.wait_connected,
                wait_for_hello=args.wait_for_hello,
                auto_hangup=args.auto_hangup,
                record_wav=args.record_wav,
                caller_consent=args.caller_consent,
                whatsapp_web=args.whatsapp_web,
            )
        )
    except (
        SessionError,
        GeminiLiveError,
        probe.ProbeError,
        CallControlError,
        RecordingError,
        WhatsAppWatchError,
    ) as exc:
        print(f"Stopped: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
