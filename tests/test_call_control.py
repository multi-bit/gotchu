"""Unit tests for call control and recording gates. No phone call is placed."""

from __future__ import annotations

import io
import tempfile
import unittest
import wave
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np

import voice_session
from app.call_control import (
    BannerHit,
    banner_action_from_hits,
    classify_button,
    outbound_connected_from_hits,
    parse_ocr_hits,
)
from app.recording import CallRecorder, RecordingError, mix_call_recording, open_recorder


class ButtonClassifyTests(unittest.TestCase):
    def test_answer_and_hangup_labels(self) -> None:
        self.assertEqual(classify_button("Accept"), "answer")
        self.assertEqual(classify_button("Answer Call"), "answer")
        self.assertEqual(classify_button("End"), "hangup")
        self.assertEqual(classify_button("End Call"), "hangup")
        self.assertIsNone(classify_button("Decline"))
        self.assertIsNone(classify_button("Mute"))
        self.assertIsNone(classify_button("missing value"))
        self.assertIsNone(classify_button("keypad"))
        self.assertIsNone(classify_button("auto-answer --auto-hangup"))
        self.assertEqual(classify_button("Answer Call"), "answer")

    def test_banner_ocr_requires_call_context(self) -> None:
        hits = parse_ocr_hits(
            "size 100x40\n"
            "10,8 40x12 Accept\n"
            "60,8 44x12 Decline\n"
            "10,24 80x12 Incoming call\n"
        )
        action = banner_action_from_hits(hits, "answer")
        self.assertIsNotNone(action)
        self.assertEqual(action.text, "Accept")
        stray = (BannerHit("Accept", 10, 8, 40, 12),)
        self.assertIsNone(banner_action_from_hits(stray, "answer"))
        chat = parse_ocr_hits(
            "10,8 200x12 auto-answer --auto-hangup\n"
            "10,24 80x12 cellular call\n"
        )
        self.assertIsNone(banner_action_from_hits(chat, "answer"))

    def test_banner_hangup_requires_in_call_controls(self) -> None:
        ringing = parse_ocr_hits("10,8 30x12 End\n60,8 44x12 Decline\n")
        self.assertIsNone(banner_action_from_hits(ringing, "hangup"))
        active = parse_ocr_hits("10,8 30x12 End\n50,8 36x12 Mute\n")
        action = banner_action_from_hits(active, "hangup")
        self.assertIsNotNone(action)
        self.assertEqual(action.text, "End")

    def test_outbound_connected_requires_timer(self) -> None:
        ringing = parse_ocr_hits("10,8 120x12 Click to Call\n10,24 80x12 calling")
        self.assertFalse(outbound_connected_from_hits(ringing))
        connecting = parse_ocr_hits(
            "10,8 140x12 Using Your iPhone...\n10,24 80x12 Mon 21 Dec 7:04 PM"
        )
        self.assertFalse(outbound_connected_from_hits(connecting))
        connected = parse_ocr_hits("10,8 140x12 Using Your iPhone - 0:04")
        self.assertTrue(outbound_connected_from_hits(connected))


class RecordingGateTests(unittest.TestCase):
    def test_recording_requires_consent(self) -> None:
        with self.assertRaises(RecordingError):
            open_recorder("/tmp/should-not-record.wav", False)

    def test_mix_includes_caller_and_ai(self) -> None:
        mixed = mix_call_recording(
            np.array([0.2, -0.2, 0.0], dtype=np.float32),
            np.array([0.1, 0.1, -0.3], dtype=np.float32),
        )
        np.testing.assert_allclose(mixed, np.array([0.3, -0.1, -0.3], dtype=np.float32))

    def test_recorder_writes_mono_wav(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "clip.wav"
            recorder = CallRecorder(path)
            recorder.write(np.array([0.0, 0.5, -0.5], dtype=np.float32))
            recorder.close()
            with wave.open(str(path), "rb") as handle:
                self.assertEqual(handle.getnchannels(), 1)
                self.assertEqual(handle.getframerate(), 48000)
                self.assertEqual(handle.getnframes(), 3)


class SessionFlagTests(unittest.TestCase):
    def test_recording_flag_requires_consent(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = voice_session.main(
                ["--standby", "--caller-informed", "--record-wav", "recordings/test.wav"]
            )
        self.assertEqual(code, 1)
        self.assertIn("caller-consent", buf.getvalue())

    def test_auto_answer_requires_standby(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = voice_session.main(
                ["--start-session", "--caller-informed", "--auto-answer"]
            )
        self.assertEqual(code, 1)
        self.assertIn("--standby", buf.getvalue())

    def test_wait_connected_requires_standby(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = voice_session.main(
                ["--start-session", "--caller-informed", "--wait-connected"]
            )
        self.assertEqual(code, 1)
        self.assertIn("--standby", buf.getvalue())

    def test_wait_for_hello_requires_wait_connected(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = voice_session.main(
                ["--standby", "--caller-informed", "--wait-for-hello"]
            )
        self.assertEqual(code, 1)
        self.assertIn("--wait-connected", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
