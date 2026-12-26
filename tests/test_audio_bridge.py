"""Unit tests for the Phase 1 audio probe. These tests never open a phone call."""

from __future__ import annotations

import math
import unittest

import numpy as np

import audio_bridge as probe


def _device(name: str, index: int, inputs: int, outputs: int, rate: float = 48000.0) -> dict:
    return {
        "name": name,
        "index": index,
        "max_input_channels": inputs,
        "max_output_channels": outputs,
        "default_samplerate": rate,
    }


CATALOG = [
    _device("iPhone Microphone", 0, 1, 0),
    _device("BlackHole 16ch", 1, 16, 16),
    _device("BlackHole 2ch", 2, 2, 2),
    _device("MacBook Pro Microphone", 3, 1, 0),
    _device("MacBook Pro Speakers", 4, 0, 2),
]


class DeviceSelectionTests(unittest.TestCase):
    def test_resolves_separate_blackhole_devices(self) -> None:
        capture, playback = probe.resolve_bridge_devices(CATALOG)
        self.assertEqual(capture.name, "BlackHole 2ch")
        self.assertEqual(playback.name, "BlackHole 16ch")
        self.assertNotEqual(capture.index, playback.index)

    def test_missing_device_is_rejected(self) -> None:
        catalog = [item for item in CATALOG if item["name"] != "BlackHole 2ch"]
        with self.assertRaises(probe.ProbeError) as ctx:
            probe.resolve_bridge_devices(catalog)
        self.assertIn("was not found", str(ctx.exception))
        self.assertIn("will not fall back", str(ctx.exception))

    def test_ambiguous_device_is_rejected(self) -> None:
        catalog = CATALOG + [_device("BlackHole 2ch", 9, 2, 2)]
        with self.assertRaises(probe.ProbeError) as ctx:
            probe.find_unique_device(catalog, "BlackHole 2ch", need_input=True)
        self.assertIn("ambiguous", str(ctx.exception))

    def test_does_not_select_macbook_microphone_as_input(self) -> None:
        capture, _playback = probe.resolve_bridge_devices(CATALOG)
        self.assertNotIn("MacBook", capture.name)
        self.assertNotIn("iPhone", capture.name)


class MeteringTests(unittest.TestCase):
    def test_db_fs_full_scale(self) -> None:
        self.assertAlmostEqual(probe.db_fs(1.0), 0.0, places=5)

    def test_db_fs_silence_floor(self) -> None:
        self.assertLess(probe.db_fs(0.0), -200.0)

    def test_mix_to_mono_averages_channels(self) -> None:
        frames = np.array([[0.5, -0.5], [0.25, 0.75]], dtype=np.float32)
        mono = probe.mix_to_mono(frames)
        np.testing.assert_allclose(mono, np.array([0.0, 0.5], dtype=np.float32))

    def test_rms_peak_of_constant_block(self) -> None:
        mono = np.full(100, 0.5, dtype=np.float32)
        rms, peak = probe.rms_peak(mono)
        self.assertAlmostEqual(rms, 0.5, places=5)
        self.assertAlmostEqual(peak, 0.5, places=5)
        self.assertAlmostEqual(probe.db_fs(rms), 20.0 * math.log10(0.5), places=4)


class RoutingAndSafetyTests(unittest.TestCase):
    def test_expected_defaults_produce_no_warnings(self) -> None:
        warnings = probe.print_route_warnings(
            {"input": "BlackHole 16ch", "output": "BlackHole 2ch"}
        )
        self.assertEqual(warnings, [])

    def test_loopback_default_input_is_flagged(self) -> None:
        warnings = probe.print_route_warnings(
            {"input": "BlackHole 2ch", "output": "BlackHole 2ch"}
        )
        joined = " ".join(warnings)
        self.assertIn("FEEDBACK RISK", joined)

    def test_parse_system_defaults(self) -> None:
        snapshot = """
        BlackHole 16ch:
          Default Input Device: Yes
        BlackHole 2ch:
          Default Output Device: Yes
        MacBook Pro Speakers:
          Default System Output Device: Yes
        """
        defaults = probe.parse_system_defaults(snapshot)
        self.assertEqual(defaults["input"], "BlackHole 16ch")
        self.assertEqual(defaults["output"], "BlackHole 2ch")
        self.assertEqual(defaults["system_output"], "MacBook Pro Speakers")

    def test_recording_requires_consent_flag(self) -> None:
        with self.assertRaises(probe.ProbeError) as ctx:
            probe.maybe_open_recorder("/tmp/should-not-exist.wav", False, 48000)
        self.assertIn("consent", str(ctx.exception).lower())

    def test_resample_changes_length(self) -> None:
        samples = np.linspace(-0.2, 0.2, 480, dtype=np.float32)
        out = probe.resample_linear(samples, 48000, 24000)
        self.assertEqual(out.size, 240)

    def test_mismatched_sample_rates_are_rejected(self) -> None:
        capture = probe.DeviceRef(2, "BlackHole 2ch", 2, 2, 48000.0)
        playback = probe.DeviceRef(1, "BlackHole 16ch", 16, 16, 44100.0)
        with self.assertRaises(probe.ProbeError):
            probe.choose_samplerate(capture, playback)


if __name__ == "__main__":
    unittest.main()
