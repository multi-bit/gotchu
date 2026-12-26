"""Unit tests for the Phase 2 voice session. These tests never open a phone call."""

from __future__ import annotations

import base64
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import voice_session
from app.formats import (
    StreamResampler,
    float_to_pcm16,
    parse_pcm_rate,
    pcm16_to_float,
)
from app.gemini_live import (
    GeminiLiveError,
    build_audio_message,
    build_setup_message,
    extract_audio_chunks,
    redacted_websocket_url,
    turn_complete,
    websocket_url,
)
from app.knowledge import load_agent_profile
from app.playback import GreetingCache, PlaybackBuffer
from app.settings import load_settings
from app.whatsapp_call import classify_call_text
from app.whatsapp_web import BROWSER_APPS, installed_browsers, phone_controls_blocked, routing_lines


class FormatTests(unittest.TestCase):
    def test_pcm_roundtrip(self) -> None:
        source = np.array([0.0, 0.5, -0.5, 0.25], dtype=np.float32)
        restored = pcm16_to_float(float_to_pcm16(source))
        np.testing.assert_allclose(restored, source, atol=1e-4)

    def test_streaming_resampler_changes_rate(self) -> None:
        tone = np.sin(np.linspace(0, 8 * np.pi, 480, endpoint=False)).astype(np.float32)
        resampler = StreamResampler(48000, 16000)
        out = np.concatenate([resampler.process(tone[:240]), resampler.process(tone[240:])])
        self.assertGreater(out.size, 100)
        self.assertLess(out.size, 200)

    def test_parse_pcm_rate(self) -> None:
        self.assertEqual(parse_pcm_rate("audio/pcm;rate=24000"), 24000)
        self.assertEqual(parse_pcm_rate(None), 24000)


class GeminiProtocolTests(unittest.TestCase):
    def test_setup_uses_live_model_and_audio(self) -> None:
        message = build_setup_message("gemini-live-1", "Be brief.", "Kore", "auto")
        setup = message["setup"]
        self.assertEqual(setup["model"], "models/gemini-live-1")
        self.assertEqual(setup["generationConfig"]["responseModalities"], ["AUDIO"])
        self.assertNotIn("languageCode", setup["generationConfig"]["speechConfig"])

    def test_audio_message_is_base64_pcm(self) -> None:
        payload = build_audio_message(b"\x00\x01\x02\x03")
        audio = payload["realtimeInput"]["audio"]
        self.assertEqual(audio["mimeType"], "audio/pcm;rate=16000")
        self.assertEqual(base64.b64decode(audio["data"]), b"\x00\x01\x02\x03")

    def test_extract_audio_chunks(self) -> None:
        pcm = b"\x10\x00\x20\x00"
        message = {
            "serverContent": {
                "modelTurn": {
                    "parts": [
                        {
                            "inlineData": {
                                "mimeType": "audio/pcm;rate=24000",
                                "data": base64.b64encode(pcm).decode("ascii"),
                            }
                        }
                    ]
                }
            }
        }
        chunks = extract_audio_chunks(message)
        self.assertEqual(chunks, [(pcm, "audio/pcm;rate=24000")])

    def test_missing_key_is_rejected(self) -> None:
        with self.assertRaises(GeminiLiveError):
            websocket_url("  ")

    def test_url_redaction_hides_key(self) -> None:
        self.assertNotIn("secret", redacted_websocket_url())
        self.assertIn("REDACTED", redacted_websocket_url())

    def test_turn_complete_flags(self) -> None:
        self.assertTrue(turn_complete({"serverContent": {"turnComplete": True}}))
        self.assertTrue(turn_complete({"serverContent": {"generationComplete": True}}))
        self.assertFalse(turn_complete({"serverContent": {"modelTurn": {}}}))


class PlaybackTests(unittest.TestCase):
    def test_clear_drops_queued_audio(self) -> None:
        buf = PlaybackBuffer(100)
        buf.push(np.ones(10, dtype=np.float32))
        buf.clear()
        pulled = buf.pull(4)
        np.testing.assert_array_equal(pulled, np.zeros(4, dtype=np.float32))

    def test_overflow_drops_oldest_audio(self) -> None:
        buf = PlaybackBuffer(5)
        buf.push(np.arange(4, dtype=np.float32))
        buf.push(np.arange(4, 8, dtype=np.float32))
        self.assertLessEqual(buf.queued_samples, 5)
        self.assertGreater(buf.dropped_samples, 0)

    def test_keepalive_silence_is_16khz_pcm(self) -> None:
        payload = voice_session.silence_pcm16()
        self.assertEqual(len(payload), voice_session.KEEPALIVE_SAMPLES * 2)
        self.assertEqual(payload, b"\x00" * len(payload))
        message = build_audio_message(payload)
        self.assertEqual(message["realtimeInput"]["audio"]["mimeType"], "audio/pcm;rate=16000")

    def test_hello_waiter_needs_speech_then_pause(self) -> None:
        waiter = voice_session.HelloWaiter()
        silence = np.zeros(480, dtype=np.float32)
        speech = np.full(480, 0.05, dtype=np.float32)
        block = 480 / 48000
        for _ in range(20):
            self.assertFalse(waiter.feed(silence, block))
        for _ in range(30):
            self.assertFalse(waiter.feed(speech, block))
        ready = False
        for _ in range(50):
            ready = waiter.feed(silence, block)
            if ready:
                break
        self.assertTrue(ready)

    def test_greeting_cache_holds_full_clip_until_dump(self) -> None:
        cache = GreetingCache()
        clip = np.linspace(-0.2, 0.2, 48000 * 4, dtype=np.float32)
        cache.add(clip[:48000])
        cache.add(clip[48000:])
        cache.mark_complete()
        self.assertTrue(cache.ready)
        playback = PlaybackBuffer(48000 * 12)
        dumped = cache.dump_into(playback)
        self.assertEqual(dumped, clip.size)
        self.assertEqual(playback.queued_samples, clip.size)
        self.assertEqual(playback.dropped_samples, 0)


class SessionGateTests(unittest.TestCase):
    def test_start_requires_caller_informed(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = voice_session.main(["--start-session"])
        self.assertEqual(code, 1)
        self.assertIn("caller-informed", buf.getvalue())

    def test_standby_requires_caller_informed(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = voice_session.main(["--standby"])
        self.assertEqual(code, 1)
        self.assertIn("caller-informed", buf.getvalue())

    def test_settings_default_to_gemini_live(self) -> None:
        settings = load_settings()
        self.assertEqual(settings.provider, "gemini")
        self.assertEqual(settings.gemini_live_model, "gemini-live-1")
        self.assertFalse(settings.record_call_audio)
        self.assertFalse(settings.save_transcripts)

    def test_whatsapp_web_check_prints_browser_routing(self) -> None:
        capture = SimpleNamespace(
            name="BlackHole 2ch",
            index=2,
            max_input_channels=2,
            default_samplerate=48000.0,
        )
        playback = SimpleNamespace(
            name="BlackHole 16ch",
            index=1,
            max_output_channels=16,
            default_samplerate=48000.0,
        )
        buf = io.StringIO()
        with patch("voice_session.probe.resolve_bridge_devices", return_value=(capture, playback)):
            with redirect_stdout(buf):
                code = voice_session.main(["--check", "--whatsapp-web"])
        text = buf.getvalue()
        self.assertIn(code, (0, 2))
        self.assertIn("WhatsApp Web call path", text)
        self.assertIn("BlackHole 2ch", text)
        self.assertIn("BlackHole 16ch", text)
        self.assertIn("manual, in the WhatsApp Web call window", text)
        self.assertNotIn("phone app", text)

    def test_whatsapp_web_refuses_phone_call_controls(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = voice_session.main(
                ["--standby", "--caller-informed", "--whatsapp-web", "--auto-answer"]
            )
        self.assertEqual(code, 1)
        self.assertIn("WhatsApp Web calls are answered and ended in the browser", buf.getvalue())

    def test_whatsapp_call_text_detects_ringing_and_connected(self) -> None:
        self.assertEqual(classify_call_text("Fit9 Calling..."), "ringing")
        self.assertEqual(classify_call_text("Fit9 Ringing"), "ringing")
        self.assertEqual(classify_call_text("Fit9 0:01"), "connected")
        self.assertEqual(classify_call_text("Voice call In call"), "connected")
        self.assertEqual(classify_call_text("See more chat history on the app"), "idle")

    def test_whatsapp_routing_names_supported_browsers(self) -> None:
        lines = "\n".join(routing_lines())
        self.assertIn("https://web.whatsapp.com", lines)
        self.assertIn("Google Chrome", [name for name, _path in BROWSER_APPS])
        if any(name == "Google Chrome" for name in installed_browsers()):
            self.assertIn("Google Chrome", installed_browsers())
        self.assertIn("Phone auto-answer", phone_controls_blocked(True))
        self.assertEqual(phone_controls_blocked(False), "")

    def test_nextgen_knowledge_uses_configured_hours_plans_and_classes(self) -> None:
        profile = load_agent_profile()
        settings = load_settings()
        self.assertEqual(profile.business_name, "NextGen Fitness Studio")
        self.assertIn("Pune", profile.knowledge_text)
        self.assertIn("5:30 AM to 10:30 PM", profile.knowledge_text)
        self.assertIn("Sunday: morning session only, 5:30 AM to 11:30 AM", profile.knowledge_text)
        self.assertIn("Monthly plan: 1000 rupees per month", profile.knowledge_text)
        self.assertIn("Yearly plan: 7500 rupees per year", profile.knowledge_text)
        self.assertIn("CrossFit", profile.knowledge_text)
        self.assertIn("Yoga", profile.knowledge_text)
        self.assertIn("Any other plan, discount, or joining fee: unknown", profile.knowledge_text)
        self.assertEqual(profile.role, "inbound_sales")
        self.assertIn("NextGen Fitness Studio", settings.instructions)
        self.assertIn("inbound AI sales agent", settings.instructions)
        self.assertIn("convert interested inbound callers", settings.instructions)
        self.assertIn("the yearly plan costs 4500 rupees less", settings.instructions)
        self.assertIn("quote only the plans and prices written in the verified business knowledge", settings.instructions)
        self.assertNotIn("monthly is 1000 rupees, yearly is 7500 rupees", settings.instructions)
        self.assertIn("If they clearly say they are not interested, stop selling", settings.instructions)
        self.assertIn("Do not invent prices", settings.instructions)
        self.assertIn("Are you calling about joining the gym?", settings.greeting)

    def test_instructions_follow_the_knowledge_file_prices(self) -> None:
        from app.knowledge import AgentProfile, build_receptionist_instructions

        profile = AgentProfile(
            business_name="Harbour Yoga",
            knowledge_file=Path("config/business.md"),
            greeting="Hi, I'm the AI assistant for Harbour Yoga.",
            knowledge_text="# Harbour Yoga\n\nDrop-in class: 400 rupees.\n",
            role="inbound_sales",
        )
        instructions = build_receptionist_instructions(profile)
        self.assertIn("Drop-in class: 400 rupees.", instructions)
        self.assertNotIn("1000 rupees", instructions)
        self.assertNotIn("7500 rupees", instructions)
        self.assertNotIn("NextGen Fitness Studio", instructions)


if __name__ == "__main__":
    unittest.main()
